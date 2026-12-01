"""Walk forward a pooled, opening-only USD research account, one holding quarter at a time.

Supply selectionInput (a dated lab.portfolio_selection problem), knownAsOf (the date
the complete initial evidence was available), holdingDates (the settlement calendar),
holdingSessions (selector session rows plus knownAsOf), quarterCloses (asOf, source,
and scheduled final settlement dates in dates), and rebalanceCosts (asOf,
source, perContractCents by member). Costs are additional transition fees per changed
strategy unit. The initial book is flat. Unit net P&L already includes ordinary costs.
All cash amounts are integer cents. Marks must be available at the dated close.

The original fit window governs the first selection. Later fits use the same number
of trailing settlements. The replay expands through the preceding close. Rank books
at the same current equity. Require the book to remain feasible after its own fee.
Check marked risk at every settlement and cumulative doubled costs only on a
recorded quarter close. An interim doubled-cost result is informational. Apply
the opening margin cap to inception cash and to quarter-opening equity. Membership,
mandate, candidates, cost schedule and recorded year ends are frozen at inception.
The last supplied quarter may be partial. Results cover only supplied settlements.
"""
import argparse
from collections import Counter
from datetime import date
from itertools import groupby
import json
from pathlib import Path

from . import portfolio_selection as selector
from .capital import ceildiv, day, field, firm_policy, integer, label
from .sizing_search import only_keys


def quarter_number(stamp):
    close = date.fromisoformat(stamp)
    return close.year * 4 + (close.month - 1) // 3


def complete_marks(spec):
    marks = selector.observations(spec)
    for stamp, lines in marks.items():
        for name in spec["members"]:
            if not isinstance(lines.get(name), tuple):
                raise ValueError(f"Incomplete unit evidence for {name} on {stamp}")
    return marks


def close_schedule(problem, calendar, cutoff):
    schedule = field(problem, "quarterCloses")
    only_keys(schedule, ("dates", "asOf", "source"))
    label(schedule, "source")
    if day(schedule, "asOf") > cutoff:
        raise ValueError("The settlement close schedule must be known by the initial decision")
    dates = selector.calendar(schedule, "dates")
    closes = {quarter_number(stamp): stamp for stamp in dates}
    if len(closes) != len(dates):
        raise ValueError("Supply one scheduled final settlement per holding quarter")
    # A prefix may end before a scheduled close. Once the calendar crosses that
    # close, the corresponding mark must be present.
    for stamp in calendar:
        close = closes.get(quarter_number(stamp))
        if close is None or stamp > close:
            raise ValueError(f"Missing or inconsistent scheduled quarter close for {stamp}")
    observed = set(calendar)
    if any(calendar[0] <= close <= calendar[-1] and close not in observed for close in dates):
        raise ValueError("Missing scheduled quarter-close settlement")
    return closes


def prepare(problem):
    only_keys(problem, ("selectionInput", "knownAsOf", "holdingDates", "holdingSessions", "rebalanceCosts", "quarterCloses"))
    base = field(problem, "selectionInput")
    limits, weights = selector.validate(base)
    cutoff = day(base, "asOf")
    known = day(problem, "knownAsOf")
    if not base["replayDates"][-1] <= known <= cutoff:
        raise ValueError("Initial evidence must be known after the final replay mark and by the decision")
    selector.check_funnel(base["funnel"], set(base["members"]), selection_cutoff=known)
    calendar = selector.calendar(problem, "holdingDates")
    if not cutoff < calendar[0] or calendar[0] < base["holdoutStart"]:
        raise ValueError("The holding calendar must start in the declared holdout")
    closes = close_schedule(problem, calendar, cutoff)
    previous = quarter_number(cutoff)
    for quarter, _ in groupby(calendar, quarter_number):
        if quarter != previous + 1:
            raise ValueError("Each holding quarter must immediately follow its decision quarter")
        previous = quarter
    costs = field(problem, "rebalanceCosts")
    only_keys(costs, ("asOf", "source", "perContractCents"))
    label(costs, "source")
    if day(costs, "asOf") > cutoff:
        raise ValueError("Rebalance costs must be known by the first decision")
    fees = field(costs, "perContractCents")
    only_keys(fees, base["members"])
    for name in base["members"]:
        integer(fees, name, 0)
    rows = field(problem, "holdingSessions")
    if not isinstance(rows, list) or [day(r, "date") for r in rows] != calendar:
        raise ValueError("holdingSessions must match holdingDates exactly")
    sessions = []
    for row in rows:
        only_keys(row, ("date", "knownAsOf", "members"))
        if day(row, "knownAsOf") != row["date"]:
            raise ValueError("Each holding mark must be known at its dated settlement")
        sessions.append(dict(date=row["date"], members=field(row, "members")))
    historical = complete_marks(base)
    holding = complete_marks(dict(members=base["members"], sessions=sessions, replayDates=calendar))
    return base, limits, weights, fees, historical, holding, closes


def stress_floor(margin, loss):
    # Same pooled reserve as equal_target.measure_book.
    return ceildiv(100 * (2 * margin + 2 * loss), 95)


def select_book(spec, marks, limits, weights, fees, previous, account):
    """Run the selector's fixed-book audits and preference ranking on the known prefix."""
    candidates, coverage = selector.candidate_set(spec)
    rows, rejected, cache = [], {}, {}
    equity = account["endingEquityCents"]
    # audit() assumes all starting cash is deposited. Actual gross funding is checked
    # independently at inception. Neutralize only that redundant fixed-book comparison.
    audit_limits = dict(limits, maxGrossDepositsCents=max(equity, limits["maxGrossDepositsCents"]))
    for candidate in selector.ordered_candidates(candidates, spec["members"]):
        lots = candidate["contracts"]
        fee = sum(fees[k] * abs(lots.get(k, 0) - previous.get(k, 0)) for k in lots.keys() | previous.keys())
        capital = equity - fee
        key = candidate["id"]
        if capital <= 0 or capital < limits["commonCashReserve"]:
            rejected[key] = ["transition_cash"]
            continue
        row, _ = selector.audit(candidate, spec, marks, audit_limits, cache)
        reasons = list(row["reasons"])
        if fee and not reasons:
            funded, _ = selector.audit(candidate, dict(spec, openingPool=capital), marks, audit_limits, cache)
            reasons.extend(funded["reasons"])
        loss = account["highWaterEquityCents"] - capital
        if loss * 10000 > account["highWaterEquityCents"] * limits["maxDrawdownBps"]:
            reasons.append("transition_drawdown")
        if stress_floor(account["peakMarginCents"], max(loss, account["maxDrawdownCents"])) > account["openingPool"]:
            reasons.append("transition_pool_reserve")
        for window in ("fit", "replay"):
            if row[window] is None:
                continue
            metrics = row[window]["metrics"]
            if metrics["peakMargin"] * 10000 > account["openingPool"] * limits["maxOpeningMarginBps"]:
                reasons.append(window + ".inception_opening_margin")
            if metrics["doubledCostPnl"] <= 2 * fee:
                reasons.append(window + ".doubled_transition_cost")
        if reasons:
            rejected[key] = reasons
        else:
            row["rebalanceCostCents"] = fee
            rows.append(row)
    ranking = selector.rank(rows, weights, spec["mandate"].get("growthMetric", "cagr"))
    return ranking[0] if ranking else None, coverage, rejected


def settle(account, decision, stamp, marks, members, limits, fee):
    lots = decision["contracts"]
    pnl = -fee
    costs = fee
    families = Counter()
    for name, quantity in lots.items():
        net, unit_cost, unit_margin = marks[name]
        pnl += quantity * net
        costs += quantity * unit_cost
        families[selector.family_id(members[name])] += quantity * unit_margin
    margin = sum(families.values())
    after_fee = account["endingEquityCents"] - fee
    equity = account["endingEquityCents"] + pnl
    high = account["highWaterEquityCents"]
    loss = max(0, high - equity)
    # The fee is paid before the first new holding earns its settlement P&L.
    max_loss = max(account["maxDrawdownCents"], high - after_fee, loss)
    high = max(high, equity)
    peak_margin = max(account["peakMarginCents"], margin)
    floor = stress_floor(peak_margin, max_loss)
    account.update(endingEquityCents=equity, earnedEquityCents=equity - account["grossDepositsCents"],
                   highWaterEquityCents=high, maxDrawdownCents=max_loss, peakMarginCents=peak_margin,
                   recordedCostsCents=account["recordedCostsCents"] + costs)
    doubled = account["earnedEquityCents"] - account["recordedCostsCents"]
    row = dict(date=stamp, quarter=decision["quarter"], equityCents=equity, netPnlCents=pnl,
               marginCents=margin, costsCents=costs, rebalanceCostCents=fee,
               drawdownCents=loss, drawdownFraction=loss / high, stressPoolFloorCents=floor,
               doubledCostPnlCents=doubled, isQuarterClose=stamp == decision["quarterCloseDate"],
               marginToInceptionEquity=margin / account["openingPool"],
               marginToQuarterOpeningEquity=margin / decision["openingEquityCents"])
    account["history"].append(row)
    checks = {
        "positive_equity": equity > 0,
        "drawdown": loss * 10000 <= high * limits["maxDrawdownBps"],
        "utilization": margin * 10000 <= equity * limits["utilizationCapBps"],
        "inception_opening_margin": margin * 10000 <= account["openingPool"] * limits["maxOpeningMarginBps"],
        "quarter_opening_margin": margin * 10000 <= decision["openingEquityCents"] * limits["maxOpeningMarginBps"],
        "pool_reserve": floor <= account["openingPool"],
        "common_cash_reserve": equity - margin >= limits["commonCashReserve"],
    }
    if "maxFamilyMarginShareBps" in limits:
        checks["family_margin_share"] = max(families.values()) * 10000 <= margin * limits["maxFamilyMarginShareBps"]
    account["breaches"].extend(dict(date=stamp, check=k) for k, passed in checks.items() if not passed)
    return doubled


def evaluate(problem):
    base, limits, weights, fees, marks, holding, closes = prepare(problem)
    deposit = base["openingPool"]
    account = dict(schema="atlas-quarterly-rebalance-v1", status="blocked", decision="research_only",
                   evidenceKind=base["evidenceKind"], unit="cent", currency="USD", firmPolicy=firm_policy(),
                   limits=limits, openingPool=deposit, grossDepositsCents=deposit, endingEquityCents=deposit,
                   earnedEquityCents=0, highWaterEquityCents=deposit, maxDrawdownCents=0,
                   peakMarginCents=0, recordedCostsCents=0, quarters=[], history=[], breaches=[])
    cutoff = base["asOf"]
    if deposit > limits["maxGrossDepositsCents"]:
        account["breaches"].append(dict(date=cutoff, check="gross_deposits"))
        return account
    previous = {}
    replay = list(base["replayDates"])
    fit = base["fitDates"]
    for number, dates in groupby(problem["holdingDates"], quarter_number):
        window = list(dates)
        quarter = f"{number // 4:04d}-Q{number % 4 + 1}"
        capital = account["endingEquityCents"]
        spec = dict(base, openingPool=capital, asOf=cutoff, fitDates=fit, replayDates=replay)
        winner, coverage, rejected = select_book(spec, marks, limits, weights, fees, previous, account)
        decision = dict(quarter=quarter, asOf=cutoff, quarterCloseDate=closes[number],
                        openingEquityCents=capital, selected=None, contracts={},
                        targetWeights={}, rebalanceCostCents=0, fitDates=[fit[0], fit[-1]],
                        replayDates=[replay[0], replay[-1]], coverage=coverage, rejected=rejected)
        account["quarters"].append(decision)
        if winner is None:
            account["breaches"].append(dict(date=cutoff, check="no_feasible_selection"))
            return account
        lots = winner["contracts"]
        decision.update(selected=winner["id"], contracts=lots, rebalanceCostCents=winner["rebalanceCostCents"],
                        targetWeights={k: q * base["members"][k]["equityPerContract"] / capital
                                       for k, q in lots.items()})
        for stamp in window:
            fee = decision["rebalanceCostCents"] if stamp == window[0] else 0
            doubled = settle(account, decision, stamp, holding[stamp], base["members"], limits, fee)
            if stamp == decision["quarterCloseDate"] and doubled <= 0:
                account["breaches"].append(dict(date=stamp, check="doubled_cost_pnl"))
            if account["breaches"]:
                return account
        previous = lots
        cutoff = window[-1]
        replay.extend(window)
        marks.update((stamp, holding[stamp]) for stamp in window)
        fit = replay[-len(fit):]
    account["status"] = "complete"
    return account


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = evaluate(json.loads(args.input.read_text(encoding="utf-8")))
        args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    except (ValueError, OSError, TypeError) as exc:
        parser.exit(2, f"{exc}\n")
    return int(result["status"] != "complete")


if __name__ == "__main__":
    raise SystemExit(main())
