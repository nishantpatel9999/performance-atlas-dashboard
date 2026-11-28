"""Portfolio decisions and arithmetic for fixed-opening-capital daily contributions."""
from datetime import date
import math
import re

import numpy as np
import pandas as pd


def drawdowns(pnl):
    """Signed loss from running peak, in fractions of peak and opening capital."""
    equity = 1 + pnl.cumsum()
    peak = equity.cummax().clip(lower=1)
    return equity / peak - 1, equity - peak


def family_weights(names, families):
    groups = pd.Series({name: families[name] for name in names}, dtype=object)
    return groups.map(lambda group: 1 / (groups.nunique() * (groups == group).sum())).astype(float)


def budget(weights):
    w = pd.Series(weights, dtype=float)
    if not w.index.is_unique or not np.isfinite(w).all() or (w < 0).any() or w.sum() > 1 + 1e-10:
        raise ValueError("risk budgets must be distinct, finite, nonnegative and sum to at most one")
    return w


def admit(incumbents, candidate, fraction):
    """Move a fraction of incumbent risk to a candidate, retaining relative budgets."""
    incumbents = budget(incumbents)
    if candidate in incumbents or not 0 <= fraction <= 1:
        raise ValueError("invalid candidate or proposed budget")
    result = incumbents * (1 - fraction)
    result.loc[candidate] = fraction
    return budget(result)


def replay(scaled, weights, *, window=60, minimum=20, cap=2.5, ratio=2/3):
    """Use correlation through the previous close. No diversification uplift during warm-up."""
    w = budget(weights)
    frame = scaled.loc[:, w.index]
    if not frame.index.is_unique or not frame.index.is_monotonic_increasing or not np.isfinite(frame).all().all():
        raise ValueError("scaled member observations must be finite, unique and chronological")
    positive = w[w > 0]
    multiplier = pd.Series(1., index=frame.index)
    if len(positive) > 1:
        # Correlations describe diversification within allocated risk. Residual cash stays idle.
        v = positive / positive.sum()
        variance = pd.Series(float(v @ v), index=frame.index)
        for i, a in enumerate(v.index):
            for b in v.index[i+1:]:
                corr = frame[a].rolling(window, min_periods=minimum).corr(frame[b]).shift(1)
                variance += 2 * v[a] * v[b] * corr
        multiplier = (1 / np.sqrt(variance.clip(lower=1/cap**2))).fillna(1)
    exposures = pd.DataFrame(np.outer(multiplier * ratio, w), index=frame.index, columns=w.index)
    return frame * exposures, exposures, multiplier


def legacy_row(cells, headers):
    fields = dict(zip(headers, cells))
    def percentage(key):
        text = fields.get(key, "")
        match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)%\s*(?:\([^)]*\))?", text)
        if match:
            return float(match[1]) / 100
        if text and text not in ("—", "-", "n/a"):
            raise ValueError(f"invalid {key} for {cells[0]}: {text}")
        return None
    return dict(name=cells[0], family=fields.get("family", ""), status=fields.get("status", ""),
                funded=percentage("risk weight now"), paper=percentage("target"), entered=fields.get("entered"))


def select_record(book, identity, as_of=None):
    """A dated decision is effective after its close. Legacy rows are present-day snapshots."""
    if identity not in ("funded", "paper", "proposed"):
        raise ValueError("choose funded, paper or proposed for a recorded portfolio")
    cutoff = date.fromisoformat(as_of) if as_of else date.today()
    history = book.get("decisions", [])
    entries = []
    for record in history:
        if record["identity"] != identity:
            continue
        effective = date.fromisoformat(record["effectiveDate"])
        if effective <= cutoff:
            entries.append((effective, record))
    if entries:
        dates = [d for d, _ in entries]
        if len(set(dates)) != len(dates):
            raise ValueError("duplicate effective dates for portfolio identity")
        _, record = max(entries, key=lambda pair: pair[0])
        if identity != "proposed" and not str(record.get("approvedBy") or "").strip():
            raise ValueError("a funded or paper decision requires approvedBy")
        w = budget(record["riskWeights"])
        if set(w.index) - {row["name"] for row in book["rows"]}:
            raise ValueError("decision contains an unknown book member")
        return w, record
    if history or as_of or identity == "proposed":
        raise ValueError(f"no {identity} decision effective by {cutoff}")
    if any(r[identity] is None for r in book["rows"]):
        raise ValueError(f"legacy book lacks {identity} weights; provide a dated decision")
    w = budget({r["name"]: r[identity] for r in book["rows"]})
    return w, {"identity": identity, "effectiveDate": None, "source": "Legacy current snapshot",
               "riskWeights": w.to_dict(), "cash": None}


def forward_evidence(index, pnl, record):
    """Evaluate the frozen snapshot strictly after its decision date."""
    date_text = record.get("effectiveDate")
    if not date_text:
        return {"observations": 0, "reason": "No dated frozen decision"}
    mask = np.array([d.date().isoformat() > date_text for d in index])
    if not mask.any():
        return {"observations": 0, "reason": "No observations after the decision"}
    selected = pnl.loc[mask]
    return {"observations": len(selected), "start": str(selected.index[0].date()),
            "end": str(selected.index[-1].date()), "netPnlFractionOfOpeningCapital": float(selected.sum())}


def daily_policy_gate(drawdown, verdict):
    """A daily return replay lacks the account funding and intraday requirement ledgers."""
    if __package__:
        from .capital import firm_policy
    else:
        from capital import firm_policy
    limit = firm_policy()["maxDrawdownBps"] / 10000
    if drawdown is not None and -drawdown > limit:
        return "failed", "blocked (portfolio policy failed)"
    if verdict not in ("no", "stays out"):
        verdict = "paper"
    return "unverified", f"{verdict} (portfolio policy unverified)"


def guard_book_report(report):
    """Apply the daily replay gate to new decisions and to legacy saved report inputs."""
    if "rule" in report:
        rule = report["rule"]
        status, decision = daily_policy_gate(report["perf"]["entry"]["s"]["mdd"],
                                             rule.get("baselineDecision", rule["decision"]))
        rule.setdefault("baselineDecision", rule["decision"])
        rule.update(policyStatus=status, decision=decision, money_ok=False)
    if "proposal" in report:
        prop = report["proposal"]
        if len(prop["members"]) < 2:
            return
        status, decision = daily_policy_gate(prop["mdd"], "paper")
        prop.setdefault("baselineDecision", prop["decision"])
        prop.update(policyStatus=status, decision=decision, status="blocked" if status == "failed" else "paper")
        for name in prop["members"]:
            report["strats"][name].update(money_ok=False, proposed=decision)
