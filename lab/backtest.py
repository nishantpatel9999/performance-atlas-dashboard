"""
The desk's backtest engine for books of perpetual futures, at any bar size: day, hour, minute.
Weights in, P&L per bar out. Written once, tested once; every strategy calls it.

Timing convention (the same at every bar size):
    - Bars are indexed by their open time. A row of `weights` dated t is traded at the close of bar t
      (for daily bars, 00:00 UTC of the next day). The new position earns the price return of the bars after.
    - Funding (or any carry paid in prints): a print belongs to whoever holds the position at its time. A print at
      exactly the close of bar t is paid by the position held during bar t (the old one). A bar with no print pays
      nothing: most hours and minutes have no funding.
    - Between two rebalances the number of contracts is fixed, so the weight drifts with the price.

Prices: the mark price (signals, P&L, liquidation), with the last price as a fallback where the mark is missing,
counted. Costs: cost_bp per unit of notional traded, each way.

Liquidation (isolated margin): with `leverage`, each position gets margin = notional / leverage at each rebalance,
where it is reset. A long is liquidated when a bar's mark low reaches ref x (1 - 1/leverage + maintenance), a short
when a bar's mark high reaches ref x (1 + 1/leverage - maintenance), ref being the price at the last rebalance. The
position is closed at that price, the maintenance margin and the cost of the forced trade are lost on top, and the
name stays flat until the next rebalance.

Delisting: a held name with no price after its last bar is closed at its last mark close, with the cost of the exit.

Bars: the daily panel of lab.data ("crypto_daily": date, mark_*, last-price columns) is read as it is. Intraday
panels ("crypto_1h", "crypto_1m") have a "time" column and the same price columns.
"""
from dataclasses import dataclass, field

import numpy as np
import pandas as pd


@dataclass
class Result:
    daily: pd.DataFrame            # per bar: price, funding, cost, liquidation, total, by leg, traded (name kept for daily use)
    positions: pd.DataFrame        # weight held at the start of each bar (sampled once a day for intraday bars)
    trades: pd.DataFrame           # per rebalance: traded, gross, net, names long, names short
    liquidations: pd.DataFrame     # time, symbol, side, weight, ref, trigger
    by_name: pd.DataFrame          # per symbol: price, funding, cost, liquidation P&L over the run
    notes: dict = field(default_factory=dict)


def _bars(bars):
    """Standard columns: time, symbol, close, high, low (mark), and close_last for the fallback."""
    tcol = "date" if "date" in bars.columns else "time"
    b = pd.DataFrame({"time": pd.DatetimeIndex(bars[tcol]), "symbol": bars["symbol"].to_numpy()})
    for c in ["close", "high", "low"]:
        mark, last = f"mark_{c}", c
        b[c] = bars[mark].to_numpy() if mark in bars else bars[last].to_numpy()
        b[c + "_last"] = bars[last].to_numpy() if (mark in bars and last in bars) else np.nan
    return b, tcol == "date"


def _infer_freq(times, is_daily):
    if is_daily:
        return "D"
    step = pd.Series(np.sort(np.unique(times))).diff().dropna().min()
    return "min" if step < pd.Timedelta(hours=1) else "h"


def _liquidation_rate(events, cutoff, position):
    """Funding uses opening notional. A liquidation wins a tie with a print."""
    if not events:
        return 0.0
    if cutoff is not None:
        return sum(rate for time, rate in events if time < cutoff)
    # OHLC alone cannot locate the liquidation. Choose the worst feasible
    # cumulative funding payment, including liquidation before the first print.
    prefixes = np.r_[0.0, np.cumsum([rate for _, rate in events])]
    return float(prefixes.max() if position > 0 else prefixes.min())


def backtest(weights, bars, funding=None, cost_bp=10.0, band=0.0, band_to="edge", leverage=None, maintenance=0.005,
             liquidation_cost_bp=None, end=None, freq=None, *, execution="legacy",
             capital_usd=None, participation=None, liquidation_times=None,
             funding_coverage=None, side_cost_bp=None, hedge_cost_bp=None):
    """
    weights   DataFrame: index = trade bars (their open time; dates for daily bars), columns = symbols, values =
              target position in units of capital (0.05 = 5% of capital long). Only rebalance bars. NaN means 0.
    bars      price panel already cut by lab.data.load: crypto_daily, or an intraday panel with a "time" column.
    funding   prints (symbol, time, rate), already cut by lab.data.load; None for no carry.
    cost_bp   cost per unit of notional traded, one way, in basis points.
    band      no-trade band, as a share of the target: a name trades only if |target - held| > band x |target|,
              then to the edge of the band (band_to="edge") or to the target (band_to="target").
    leverage  isolated-margin leverage per position: a number, "gross" (the gross book of each rebalance), or a
              Series indexed by rebalance bar. None: no liquidation check.
    liquidation_cost_bp  cost on the liquidated notional, on top of the maintenance margin; default cost_bp.
    end       last bar of the backtest (default: last bar of `bars`).
    freq      bar grid, normally "D", "h" or "min". Labels denote bar open.
    execution "legacy" reproduces historical callers. "next_close" acts on a completed
              signal at the following observed market close. "preclose" requires a
              target known before the scheduled close. Orders expire at that close.
    capital_usd, participation  cap fills at the supplied share of actual bar volume_usd.
              Scenario weights are fractions of initial capital. Missing volume allows zero fill.
    liquidation_times  optional {(bar label, symbol): actual liquidation timestamp}.
              Missing order uses the least favorable feasible prefix of funding prints.
    funding_coverage  optional verified boolean panel by bar and symbol. A held
              position without verified coverage stops the run. Without this panel,
              no-print held bars are counted as unverified, even when P&L uses zero.
    side_cost_bp, hedge_cost_bp optional (long, short) and per-symbol overrides.
    """
    if execution not in {"legacy", "next_close", "preclose"}:
        raise ValueError("execution must be legacy, next_close, or preclose")
    executable = execution != "legacy"
    if (capital_usd is None) != (participation is None):
        raise ValueError("Supply capital_usd and participation together")
    if capital_usd is not None:
        if not np.isfinite(capital_usd) or capital_usd <= 0 or not 0 < participation <= 1:
            raise ValueError("Require positive capital and participation in (0, 1]")
        if "volume_usd" not in bars:
            raise ValueError("Capacity stress requires bar volume_usd")
    if not executable and any(x is not None for x in
                              (capital_usd, liquidation_times, funding_coverage, side_cost_bp, hedge_cost_bp)):
        raise ValueError("Execution evidence and stress options require preclose or next_close")
    if side_cost_bp is not None and len(side_cost_bp) != 2:
        raise ValueError("Supply long and short costs in basis points")
    for bp in [cost_bp, *(side_cost_bp or ()), *(hedge_cost_bp or {}).values()]:
        if not np.isfinite(bp) or bp < 0:
            raise ValueError("Costs must be finite and nonnegative")
    b, is_daily = _bars(bars)
    if executable:
        opening = bars.get("mark_open", bars.get("open"))
        if opening is not None and "open" in bars:
            opening = opening.fillna(bars["open"])
        b["opening"] = opening.to_numpy() if opening is not None else np.nan
    if capital_usd is not None:
        b["volume_usd"] = bars["volume_usd"].to_numpy()
    if executable and (b.duplicated(["time", "symbol"]).any() or weights.index.has_duplicates
                       or weights.columns.has_duplicates):
        raise ValueError("Duplicate bar, signal, or symbol")
    freq = freq or _infer_freq(b["time"], is_daily)
    weights = weights.sort_index().fillna(0.0)
    labels = pd.DatetimeIndex(weights.index)
    weights.index = labels.floor(freq)
    if executable and (not labels.equals(weights.index) or not len(weights)
                       or not np.isfinite(weights.to_numpy()).all()):
        raise ValueError("Executable targets require finite weights and aligned bar labels")
    sessions = pd.DatetimeIndex(b["time"].unique()).sort_values()
    symbols = [c for c in weights.columns if (weights[c] != 0).any()]
    weights = weights[symbols]
    b = b[b["symbol"].isin(symbols)]
    start = weights.index.min()
    signal_for_fill = dict(zip(weights.index, weights.index))
    if execution == "next_close":
        # A completed bar becomes known at its close. Use the next observed
        # market bar, including Friday to Monday on an exchange calendar.
        indices = sessions.searchsorted(weights.index, side="right")
        within = indices < len(sessions)
        signals = weights.index[within]
        weights = weights.loc[within].set_axis(sessions[indices[within]])
        if weights.index.has_duplicates:
            raise ValueError("Several signals map to one close; resolve them before simulation")
        signal_for_fill = dict(zip(weights.index, signals))

    end = pd.Timestamp(end) if end is not None else (sessions.max() if executable else b["time"].max())
    times = pd.date_range(start, end, freq=freq)

    def panel(col):
        return b.pivot_table(index="time", columns="symbol", values=col, aggfunc="last").reindex(index=times, columns=symbols)

    px, hi, lo = panel("close"), panel("high"), panel("low")
    fb = int((px.isna() & panel("close_last").notna()).to_numpy().sum())
    px, hi, lo = px.fillna(panel("close_last")), hi.fillna(panel("high_last")), lo.fillna(panel("low_last"))
    if executable:
        for prices in (px, hi, lo):
            if ((prices <= 0) | np.isinf(prices)).any().any():
                raise ValueError("Observed prices must be finite and positive")
    last_valid = px.apply(lambda s: s.last_valid_index())                  # NaT for a name with no price at all in the window
    last_pos = np.array([times.get_loc(i) if pd.notna(i) else -1 for i in last_valid])
    no_price = [s for s, i in last_valid.items() if pd.isna(i)]            # weighted but never priced: never traded
    ret = (px / px.ffill().shift(1) - 1).fillna(0.0).to_numpy()

    events = {}
    funding_seen = set()
    if funding is not None and len(funding):
        f = funding[funding["symbol"].isin(symbols)]
        acct = (f["time"] - pd.Timedelta(microseconds=1)).dt.floor(freq)        # a print at a bar's close belongs to that bar
        if executable:
            if f["time"].isna().any() or not np.isfinite(f["rate"]).all():
                raise ValueError("Missing timestamp or rate in funding prints")
            grouped = f.assign(bar=acct).groupby(["bar", "symbol"])
            funding_seen = set(grouped.groups)
            if leverage is not None:
                for key, group in grouped:
                    events[key] = list(group.groupby("time", sort=True)["rate"].sum().items())
        fund = f.assign(bar=acct).groupby(["bar", "symbol"])["rate"].sum().unstack().reindex(index=times, columns=symbols)
        fund = fund.fillna(0.0).to_numpy()
    else:
        fund = np.zeros((len(times), len(symbols)))

    limits = None
    if capital_usd is not None:
        volume = panel("volume_usd")
        if ((volume < 0) | np.isinf(volume)).any().any():
            raise ValueError("Invalid USD volume")
        limits = volume.fillna(0.0).to_numpy() * participation / capital_usd
    opening_marks = panel("opening").to_numpy() if executable and leverage is not None else None
    previous_mark = px.ffill().shift(1).to_numpy() if executable and leverage is not None else None
    cutoffs = {}
    for (bar, symbol), stamp in (liquidation_times or {}).items():
        bar, stamp = pd.Timestamp(bar), pd.Timestamp(stamp)
        if not bar <= stamp <= bar + pd.tseries.frequencies.to_offset(freq):
            raise ValueError("Liquidation timestamp outside bar")
        cutoffs[bar, symbol] = stamp
    coverage = None
    if funding_coverage is not None:
        coverage = funding_coverage.reindex(index=times, columns=symbols).astype("boolean")
    unknown_order = held_without_print = missed_orders = capped_orders = stale_marks = 0
    P, H, L = px.to_numpy(), hi.to_numpy(), lo.to_numpy()
    reb = {t: weights.loc[t].to_numpy() for t in weights.index if t in times}
    liq_cost = (cost_bp if liquidation_cost_bp is None else liquidation_cost_bp) / 1e4
    n, k = len(times), len(symbols)
    cur, ref, lev = np.zeros(k), np.full(k, np.nan), np.full(k, np.nan)
    daily_rows = times.normalize() != np.roll(times.normalize(), 1) if freq != "D" else np.ones(n, bool)
    held_sample = []
    out = np.zeros((n, 9))
    per_name = np.zeros((k, 4))          # price, funding, cost, liquidation
    trades, liqs = [], []
    dead_exit = 0

    for i, t in enumerate(times):
        h = cur.copy()
        if daily_rows[i]:
            held_sample.append((t, h.copy()))
        gone = (h != 0) & np.isnan(P[i]) & (last_pos < i) & (last_pos >= 0)
        if not executable and gone.any():
            c = np.abs(h) * gone * cost_bp / 1e4
            out[i, 2] -= c.sum(); per_name[:, 2] -= c
            out[i, 8] += np.abs(h[gone]).sum()
            dead_exit += int(gone.sum())
            h[gone] = 0.0; cur[gone] = 0.0
        r = ret[i].copy()
        liq = np.zeros(k)
        hit = np.zeros(k, dtype=bool)
        if executable:
            stale_marks += int(((h != 0) & np.isnan(P[i])).sum())
            if coverage is not None and ((h != 0) & ~coverage.iloc[i].fillna(False).to_numpy(bool)).any():
                raise ValueError(f"Incomplete funding coverage for a held position at {t}")
            if funding is not None and coverage is None:
                held_without_print += sum((t, symbols[j]) not in funding_seen for j in np.flatnonzero(h))
        if leverage is not None:
            mv = 1 / lev - maintenance
            hit = ((h > 0) & (L[i] <= ref * (1 - mv))) | ((h < 0) & (H[i] >= ref * (1 + mv)))
            for j in np.where(hit)[0]:
                trig = ref[j] * (1 - mv[j]) if h[j] > 0 else ref[j] * (1 + mv[j])
                prev = P[i - 1, j] if i > 0 and not np.isnan(P[i - 1, j]) else ref[j]
                if executable:
                    prev = previous_mark[i, j]
                    first = opening_marks[i, j]
                    if np.isfinite(first) and first > 0:
                        trig = min(trig, first) if h[j] > 0 else max(trig, first)
                    elif h[j] > 0 and H[i, j] < trig:
                        trig = L[i, j]  # whole bar below stop; adverse observed bound
                    elif h[j] < 0 and L[i, j] > trig:
                        trig = H[i, j]
                r[j] = trig / prev - 1
                liq[j] = -abs(h[j]) * (trig / prev) * (maintenance + liq_cost)
                liqs.append((t, symbols[j], "long" if h[j] > 0 else "short", h[j], ref[j], trig))
        pr = h * r
        fu = -h * fund[i]                         # a long pays positive funding, a short collects it
        if executable:
            for j in np.flatnonzero(hit):
                key = (t, symbols[j])
                prints = events.get(key, ())
                cutoff = cutoffs.get(key)
                unknown_order += int(bool(prints) and cutoff is None)
                fu[j] = -h[j] * _liquidation_rate(prints, cutoff, h[j])
        out[i, 0], out[i, 1], out[i, 3] = pr.sum(), fu.sum(), liq.sum()
        out[i, 4], out[i, 5] = pr[h > 0].sum(), pr[h < 0].sum()
        out[i, 6], out[i, 7] = fu[h > 0].sum(), fu[h < 0].sum()
        per_name[:, 0] += pr; per_name[:, 1] += fu; per_name[:, 3] += liq
        cur = h * (1 + r)
        cur[hit if executable else liq != 0] = 0.0
        if t in reb:
            tgt = reb[t].copy()
            tgt[np.isnan(P[i])] = 0.0
            if band > 0:
                lo_b, hi_b = tgt - band * np.abs(tgt), tgt + band * np.abs(tgt)
                inside = (cur >= lo_b) & (cur <= hi_b) & (tgt != 0)
                moved = np.clip(cur, lo_b, hi_b) if band_to == "edge" else tgt
                tgt = np.where(inside, cur, moved)
                tgt[reb[t] == 0] = 0.0
            quoted = np.isfinite(P[i])
            if executable:
                missed_orders += int((~quoted & (reb[t] != cur)).sum())
                tgt = np.where(quoted, tgt, cur)
            if limits is not None:
                difference = tgt - cur
                capped_orders += int((np.abs(difference) > limits[i]).sum())
                tgt = cur + np.clip(difference, -limits[i], limits[i])
            trade = np.abs(tgt - cur)
            if side_cost_bp is None and hedge_cost_bp is None:
                out[i, 2] -= trade.sum() * cost_bp / 1e4
                per_name[:, 2] -= trade * cost_bp / 1e4
            else:
                # Charge closing and opening legs separately on a reversal.
                before, after = cur, tgt
                long_bp, short_bp = side_cost_bp or (cost_bp, cost_bp)
                fees = (np.abs(after.clip(min=0) - before.clip(min=0)) * long_bp
                        + np.abs(after.clip(max=0) - before.clip(max=0)) * short_bp) / 1e4
                for j, symbol in enumerate(symbols):
                    if symbol in (hedge_cost_bp or {}):
                        fees[j] = trade[j] * hedge_cost_bp[symbol] / 1e4
                out[i, 2] -= fees.sum()
                per_name[:, 2] -= fees
            out[i, 8] += trade.sum()
            cur = tgt
            reset = quoted if executable else np.ones(k, dtype=bool)
            ref = np.where(reset, np.where(tgt != 0, P[i], np.nan), ref)
            if leverage is not None:
                if isinstance(leverage, pd.Series):
                    L_now = float(leverage.loc[signal_for_fill[t]])
                elif isinstance(leverage, str) and leverage == "gross":
                    L_now = float(np.abs(tgt).sum())
                else:
                    L_now = float(leverage)
                lev = np.where(reset, np.where(tgt != 0, max(L_now, 1e-9), np.nan), lev)
            trades.append((t, trade.sum(), np.abs(tgt).sum(), tgt.sum(), int((tgt > 0).sum()), int((tgt < 0).sum())))

    d = pd.DataFrame(out[:, :8], index=times, columns=["price", "funding", "cost", "liquidation", "price_long",
                                                         "price_short", "funding_long", "funding_short"])
    d.insert(4, "total", d[["price", "funding", "cost", "liquidation"]].sum(axis=1))
    d["traded"] = out[:, 8]
    hs = pd.DataFrame([x[1] for x in held_sample], index=[x[0] for x in held_sample], columns=symbols)
    return Result(
        daily=d,
        positions=hs,
        trades=pd.DataFrame(trades, columns=["date", "traded", "gross", "net", "names_long", "names_short"]).set_index("date"),
        liquidations=pd.DataFrame(liqs, columns=["date", "symbol", "side", "weight", "ref", "trigger"]),
        by_name=pd.DataFrame(per_name, index=symbols, columns=["price", "funding", "cost", "liquidation"]),
        notes={"execution": execution, "capital_usd": capital_usd, "max_participation": participation,
               "missed_unquoted_orders": missed_orders, "capacity_limited_orders": capped_orders,
               "stale_held_symbol_bars": stale_marks, "ambiguous_liquidation_funding_bars": unknown_order,
               "held_bars_without_funding_evidence": held_without_print,
               "funding_basis": ("no carry supplied" if funding is None else
                                 "coverage supplied" if coverage is not None else "observed prints only"),
               "freq": freq, "weighted_without_price": no_price, "price_fallback_bars": fb, "price_fallback_days": fb, "delisting_exits": dead_exit, "cost_bp": cost_bp,
               "band": band, "band_to": band_to, "leverage": leverage if not isinstance(leverage, pd.Series) else "series",
               "maintenance": maintenance, "liquidation_cost_bp": cost_bp if liquidation_cost_bp is None else liquidation_cost_bp},
    )
