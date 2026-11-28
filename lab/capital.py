"""Dated settlement-to-settlement futures replay. All money is integer USD cents."""
import argparse
import json
import sys
from collections import Counter
from datetime import date, datetime
from fractions import Fraction
from pathlib import Path


FIRM_POLICY_ID = "atlas-firm-limits-v1"
FIRM_MAX_DRAWDOWN_BPS = 2000
FIRM_MAX_UTILIZATION_BPS = 7500
FIRM_MAX_GROSS_DEPOSITS_CENTS = 30_000_000


def firm_policy():
    """Absolute portfolio limits. Gross deposits include opening equity."""
    return {"id": FIRM_POLICY_ID, "maxDrawdownBps": FIRM_MAX_DRAWDOWN_BPS,
            "utilizationCapBps": FIRM_MAX_UTILIZATION_BPS,
            "maxGrossDepositsCents": FIRM_MAX_GROSS_DEPOSITS_CENTS}


def fixed_pool_policy(spec):
    """Keep actual funding intact; tighten policy ceilings without mutating caller inputs."""
    if not isinstance(spec, dict):
        raise ValueError("Expected a sizing problem object")
    effective = dict(spec)
    requested = {}
    for key, ceiling in firm_policy().items():
        if key == "id":
            continue
        requested[key] = spec.get(key)
        value = integer(spec, key, int(key == "utilizationCapBps")) if key in spec else ceiling
        effective[key] = min(value, ceiling)
    return effective, requested


class Missing(ValueError):
    """A required observation is absent, stale or unavailable."""


def field(record, key):
    if not isinstance(record, dict):
        raise ValueError("Expected an object")
    if record.get(key) is None:
        raise Missing(key)
    return record[key]


def integer(record, key, minimum=None):
    value = field(record, key)
    if type(value) is not int or minimum is not None and value < minimum:
        raise ValueError(f"{key} must be an integer >= {minimum}")
    return value


def label(record, key):
    value = field(record, key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} requires a nonempty label")
    return value


def day(record, key):
    value = label(record, key)
    if date.fromisoformat(value).isoformat() != value:
        raise ValueError(f"{key} requires YYYY-MM-DD")
    return value


def floor_evidence(obs, session):
    """Inputs must have been available at the rebalance."""
    if day(obs, "riskAsOf") > session or not day(obs, "marginFrom") <= session <= day(obs, "marginTo"):
        raise Missing("risk or margin evidence unavailable on decision date")
    margin = integer(obs, "margin", 1)
    drawdown = integer(obs, "drawdown", 0)
    sigma = integer(obs, "sigma", 0)
    historical = integer(obs, "historicalPeakMargin", 0) if "historicalPeakMargin" in obs else 0
    floors = {"combinedStress": max(2 * margin, historical) + 2 * drawdown,
              "collateral": 3 * margin, "volatility": 64 * sigma}
    step = max(floors.values())
    return {"step": step, "floors": floors, "binding": [k for k, v in floors.items() if v == step],
            "inputs": {k: obs[k] for k in ("margin", "drawdown", "sigma", "riskAsOf",
                       "marginFrom", "marginTo")}, "historicalPeakMargin": historical,
            "marginSource": label(obs, "marginSource"), "riskSource": label(obs, "riskSource")}


def sized(budget, step, previous):
    return max(max(0, budget) // step, min(previous, max(0, 10 * budget) // (9 * step)))


def ceildiv(n, d):
    return -(-n // d)


def external_flows(session, active):
    flows = session.get("flows", {})
    if not isinstance(flows, dict) or set(flows) - (active | {"reserve"}):
        raise ValueError("Unknown or ineligible funding destination")
    return {k: integer(flows, k) for k in flows}


def session_result(spec, session, state, members):
    stamp = day(session, "date")
    obs = field(session, "observations")
    active = {k for k, v in members.items() if v["admission"] <= stamp}
    if not isinstance(obs, dict) or set(obs) != active:
        raise Missing(f"expected observations for {sorted(active)}")
    flows = external_flows(session, active)
    transfers = session.get("transfers", {})
    if not isinstance(transfers, dict) or set(transfers) - active:
        raise ValueError("Unknown reserve transfer destination")
    transfers = {k: integer(transfers, k, 0) for k in transfers}
    reserve = state["reserve"] + flows.get("reserve", 0) - sum(transfers.values())
    if reserve < 0:
        raise ValueError("Reserve withdrawal exceeds cash")
    balances, targets, proofs, old_qty = {}, {}, {}, state["qty"]
    for k in sorted(active):
        o = obs[k]
        if not isinstance(o, dict):
            raise Missing(f"{k} observations")
        try:
            proofs[k] = floor_evidence(o, stamp)
            gross = old_qty.get(k, 0) * integer(o, "longPnl")
            balances[k] = state["cash"].get(k, 0) + gross + flows.get(k, 0) + transfers.get(k, 0)
            direction = integer(o, "direction")
            if direction not in (-1, 0, 1) or type(field(o, "canFill")) is not bool:
                raise ValueError("direction or canFill invalid")
            integer(o, "costPerSide", 0)
        except Missing as exc:
            raise Missing(f"{k}: {exc}") from exc
        previous = abs(old_qty.get(k, 0))
        capacity = sized(balances[k], proofs[k]["step"], previous)
        if k not in state["cash"]:
            capacity = min(1, capacity)
        targets[k] = direction * capacity

    equity = reserve + sum(balances.values())
    flow = sum(flows.values())
    # Shift the previous high with external flows before measuring trading losses.
    high = max(state["high"] + flow, equity)
    dd = high - equity
    design = spec["designReserve"]
    level = 2 if dd >= 2 * design else int(dd >= design)
    recovery = state["level"] > 0 and level == 0 and high > 0 and 10 * dd <= high
    if level == 0 and not recovery:
        level = state["level"]
    if state["level"] == 2 and not recovery:
        level = 2
    for k, target in targets.items():
        previous = abs(old_qty.get(k, 0))
        cap = abs(target)
        if level == 2:
            # Hold up to one existing contract. Block fresh or reversed entries.
            cap = min(cap, int(target * old_qty.get(k, 0) > 0))
        elif level == 1:
            cap = min(cap // 2, previous if state["level"] else previous // 2)
        elif recovery or state["recovering"]:
            cap = min(cap, previous + 1)
        targets[k] = (1 if target >= 0 else -1) * cap

    # A missed fill leaves the existing signed exposure in the account.
    requested = targets.copy()
    qty = {k: t if obs[k]["canFill"] else old_qty.get(k, 0) for k, t in targets.items()}
    def requirement(k):
        return abs(qty[k]) * obs[k]["margin"]
    def fee(k):
        return abs(qty[k] - old_qty.get(k, 0)) * obs[k]["costPerSide"]

    # Margin tests include execution costs. Siloes cannot spend another member's cash.
    # Reduce in batches, largest requirement first. A fee above margin can make
    # liquidation ineffective, so finish with an explicit shortfall in that case.
    def trim(keys, available, limit_pct):
        total = sum(requirement(k) for k in keys)
        fees = sum(fee(k) for k in keys)
        for k in sorted(keys, key=lambda i: (-requirement(i), i)):
            if not obs[k]["canFill"] or not qty[k]:
                continue
            deficit = 100 * total - limit_pct * (available - fees)
            if deficit <= 0:
                break
            before = fee(k)
            unit = obs[k]["margin"]
            improvement = max(1, 100 * unit - limit_pct * obs[k]["costPerSide"])
            cut = min(abs(qty[k]), ceildiv(deficit, improvement))
            qty[k] -= (1 if qty[k] > 0 else -1) * cut
            fees += fee(k) - before
            total -= cut * unit
    limit = 40 if state["breaches"] >= 5 else 100
    if spec["funding"] == "siloed":
        for k in qty:
            trim([k], balances[k], limit)
    trim(list(qty), equity, limit)

    lines, sectors, overlap = {}, Counter(), {}
    clusters = Counter()
    for k in sorted(active):
        o = obs[k]
        member = members[k]
        cost = fee(k)
        position = qty[k]
        gross = old_qty.get(k, 0) * o["longPnl"]
        balances[k] -= cost
        margin = requirement(k)
        sectors[member["sector"]] += margin
        clusters[member.get("riskCluster", member["sector"])] += margin
        if position:
            overlap.setdefault(member["symbol"], []).append(k)
        lines[k] = {"symbol": member["symbol"], "sector": member["sector"], "size": proofs[k],
                    "openingQty": old_qty.get(k, 0), "requestedQty": requested[k], "closeQty": position,
                    "canFill": o["canFill"], "fundingFlow": flows.get(k, 0), "transferFromReserve": transfers.get(k, 0), "grossPnl": gross,
                    "cost": cost, "netPnl": gross - cost, "equity": balances[k], "margin": margin,
                    "siloShortfall": max(0, margin - balances[k]) if spec["funding"] == "siloed" else None}
    margin = sum(sectors.values())
    gross_margin = margin
    basis = "schedule_estimate"
    evidence = None
    if "brokerClose" in session:
        evidence = field(session, "brokerClose")
        timestamp = datetime.fromisoformat(label(evidence, "time"))
        if timestamp.utcoffset() is None:
            raise ValueError("broker close time requires an explicit UTC offset")
        label(evidence, "source")
        matching = field(evidence, "quantities")
        if not isinstance(matching, dict) or set(matching) != set(qty) or any(
                integer(matching, k) != qty[k] for k in qty):
            raise Missing("broker close quantities differ from replayed account")
        adjustments = field(evidence, "adjustments")
        if not isinstance(adjustments, dict):
            raise ValueError("broker adjustments require labeled signed cents")
        margin = integer(evidence, "margin", 0)
        if gross_margin + sum(integer(adjustments, k) for k in adjustments) != margin:
            raise Missing("broker adjustments do not reconcile to account requirement")
        basis = "broker_requirement"
    close = reserve + sum(balances.values())
    # Settlement cash includes variation P&L. Posting collateral does not spend it.
    high = max(state["high"] + flow, close)
    dd = high - close
    utilization = margin / close if close > 0 else None
    breach = 100 * margin > 40 * close
    fees = sum(v["cost"] for v in lines.values())
    net = sum(v["netPnl"] for v in lines.values())
    if state["equity"] + flow + net != close:
        raise ArithmeticError("Settlement did not reconcile")
    uncapped = {k: sized(balances[k]+lines[k]["cost"], proofs[k]["step"], abs(old_qty.get(k,0)))
                for k in qty}
    recovering = (recovery or state["recovering"]) and level == 0 and any(
        obs[k]["direction"] and abs(qty[k]) < uncapped[k] for k in qty)
    row = {"date": stamp, "equity": close, "reserveCash": reserve, "fundingFlow": flow,
           "netPnl": net, "cost": fees, "drawdown": dd, "margin": margin, "stressMargin": margin * 2,
           "grossScheduleMargin": gross_margin, "brokerClose": evidence,
           "marginBasis": basis, "freeCollateral": close - margin, "utilization": utilization,
           "marginBreachSessions": state["breaches"] + 1 if breach else 0, "marginReduction": limit == 40,
           "drawdownLevel": level, "recovering": recovery or recovering, "sectorMargin": dict(sectors),
           "concentratedSectors": sorted(k for k, v in sectors.items() if 2*v > gross_margin),
           "clusterMargin": dict(clusters), "concentratedClusters": sorted(k for k,v in clusters.items() if 2*v > gross_margin),
           "instrumentOverlap": {k: v for k, v in overlap.items() if len(v) > 1},
           "members": lines}
    state.update(qty=qty, cash=balances, reserve=reserve, high=high, equity=close, level=level,
                 recovering=recovering, breaches=row["marginBreachSessions"])
    return row


def _settlements(spec):
    """Return a verified prefix and an explicit gap if an observation is absent."""
    if field(spec, "funding") not in ("siloed", "pooled"):
        raise ValueError("funding must be pooled or siloed")
    reserve = integer(spec, "openingReserve", 0)
    integer(spec, "designReserve", 1)
    policy_day = day(spec, "policyAsOf")
    members = field(spec, "members")
    if not isinstance(members, dict) or not members or "reserve" in members:
        raise ValueError("Invalid member map")
    for key, m in members.items():
        if not isinstance(key, str) or not key:
            raise ValueError("Invalid member ID")
        for attr in ("sector", "symbol", "admissionReason"):
            label(m, attr)
        day(m, "admission")
        if "riskCluster" in m:
            label(m, "riskCluster")
        if label(m, "assetClass") != "futures":
            raise ValueError("Contract replay supports futures in USD only")
    sessions = field(spec, "sessions")
    expected = field(spec, "sessionDates")
    if not isinstance(expected, list) or not expected or expected != sorted(set(expected)):
        raise ValueError("sessionDates requires unique increasing expected sessions")
    if policy_day > expected[0]:
        raise ValueError("Risk policy must be known before first rebalance")
    if not isinstance(sessions, list):
        raise ValueError("sessions requires an array")
    dates = [day(s, "date") for s in sessions]
    if dates != sorted(set(dates)) or set(dates) - set(expected):
        raise ValueError("Unexpected, unordered or duplicate sessions")
    records = dict(zip(dates, sessions))
    state = dict(qty={}, cash={}, equity=reserve, high=reserve, reserve=reserve, level=0,
                 recovering=False, breaches=0)
    result = {"schema": "atlas-capital-v1", "currency": "USD", "unit": "cent", "funding": spec["funding"],
              "status": "complete", "policyAsOf": policy_day, "designReserve": spec["designReserve"],
              "openingReserve": reserve, "sessionDates": expected, "admissions": members, "rows": [], "summary": None}
    for stamp in expected:
        day({"date": stamp}, "date")
        try:
            if stamp not in records:
                raise Missing("session")
            row = session_result(spec, records[stamp], state, members)
        except Missing as exc:
            result.update(status="incomplete", gap={"date": stamp, "reason": str(exc)})
            return result
        result["rows"].append(row)
    peak = max(result["rows"], key=lambda r: r["margin"])
    dd = max(r["drawdown"] for r in result["rows"])
    result["summary"] = {"peakClosingMargin": peak["margin"], "peakDate": peak["date"],
                         "maxDrawdown": dd, "poolRequired": max(ceildiv(100*(2*peak["margin"]+2*dd),95),
                                                               ceildiv(100*peak["margin"],40)),
                         "peakAdjustments": (peak["brokerClose"] or {}).get("adjustments", {}),
                         "peakContributors": {k: v["margin"] for k,v in peak["members"].items() if v["margin"]}}
    return result


def audit_deposits(spec, result, breaches, gaps):
    deposits = result["openingReserve"]
    deposit_cap = spec["maxGrossDepositsCents"]

    def check_deposits(stamp, stage):
        if deposits > deposit_cap and "gross_deposits" not in breaches:
            breaches["gross_deposits"] = {"date": stamp, "stage": stage,
                                          "grossExternalDeposits": deposits}

    check_deposits(None, "opening")
    # Deposits recorded after an unrelated pricing gap can still prove a breach.
    # Missing cash-flow dates leave the observed total as a lower bound.
    records = {s["date"]: s for s in spec["sessions"]}
    deposit_complete = True
    for stamp in result["sessionDates"]:
        session = records.get(stamp)
        if session is None:
            deposit_complete = False
            gaps.append({"date": stamp, "check": "gross_deposits", "reason": "missing session"})
            continue
        active = {k for k, m in result["admissions"].items() if m["admission"] <= stamp}
        try:
            flows = external_flows(session, active)
        except ValueError as exc:
            # The settlement replay already rejects malformed flows on completed
            # rows. A later unverified cash record cannot certify a deposit total.
            deposit_complete = False
            gaps.append({"date": stamp, "check": "gross_deposits", "reason": str(exc)})
            continue
        deposits += sum(value for value in flows.values() if value > 0)
        check_deposits(stamp, "external_flow")

    return deposits, deposit_complete


def audit_drawdown(result, limit, breaches, gaps):
    previous = result["openingReserve"]
    index = high = Fraction(1)
    max_dd = dd_date = None
    checked = 0
    for row in result["rows"]:
        stamp = row["date"]
        gross = row["netPnl"] + row["cost"]
        before_flow = previous + gross
        after_flow = before_flow + row["fundingFlow"]
        if index is not None:
            # Previous holdings earn gross variation before the dated funding.
            # Fills and costs use cash after that funding and internal transfers.
            for base, change in ((previous, gross), (after_flow, -row["cost"])):
                if not change:
                    continue
                if base <= 0:
                    gaps.append({"date": stamp, "check": "drawdown",
                                 "reason": "P&L or cost has no positive capital base"})
                    index = None
                    break
                index *= Fraction(base + change, base)
                if index <= 0:
                    # A trading loss has exhausted the linked wealth index.
                    # A later cash injection cannot undo that loss.
                    break
            if index is not None:
                checked += 1
                high = max(high, index)
                depth = (high - index) / high
                if max_dd is None or depth > max_dd:
                    max_dd, dd_date = depth, stamp
                if depth * 10000 > limit and "drawdown" not in breaches:
                    breaches["drawdown"] = {"date": stamp, "drawdownFraction": float(depth)}
                if index <= 0:
                    index = None
                    gaps.append({"date": stamp, "check": "drawdown",
                                 "reason": "cannot continue linked returns after trading capital exhaustion"})
        previous = row["equity"]

    return max_dd, dd_date, checked


def audit_utilization(result, limit, breaches, gaps):
    peak_use = use_date = None
    bases = Counter()
    for row in result["rows"]:
        stamp, close, margin = row["date"], row["equity"], row["margin"]
        broker = row["brokerClose"]
        if broker and datetime.fromisoformat(broker["time"]).date().isoformat() != stamp:
            gaps.append({"date": stamp, "check": "utilization",
                         "reason": "broker timestamp does not match the supplied settlement date"})
            continue
        if close > 0:
            bases[row["marginBasis"]] += 1
            use = Fraction(margin, close)
            if peak_use is None or use > peak_use:
                peak_use, use_date = use, stamp
        else:
            gaps.append({"date": stamp, "check": "utilization",
                         "reason": "nonpositive closing equity; margin fraction undefined"})
        if margin > 0 and 10000 * margin > limit * close:
            breaches.setdefault("utilization", {"date": stamp, "margin": margin, "equity": close,
                                                "marginBasis": row["marginBasis"]})

    return peak_use, use_date, bases


def settlement_policy(spec, result, requested):
    """Audit cash flows and matched settlements without changing the replay path."""
    limits = {key: spec[key] for key in requested}
    breaches, gaps = {}, []
    deposits, deposit_complete = audit_deposits(spec, result, breaches, gaps)
    if result["status"] != "complete":
        gaps.append({**result["gap"], "check": "settlement_path"})
    max_dd, dd_date, linked = audit_drawdown(result, limits["maxDrawdownBps"], breaches, gaps)
    peak_use, use_date, bases = audit_utilization(result, limits["utilizationCapBps"], breaches, gaps)
    status = "breached" if breaches else "unverified" if gaps else "within_observed_limits"
    return {"status": status, "scope": "Supplied external cash entries and settlement marks only",
            "firmPolicy": firm_policy(), "requestedLimits": requested, "limits": limits,
            "blockReasons": list(breaches), "breaches": breaches, "gaps": gaps,
            "grossExternalDeposits": deposits, "depositCoverageComplete": deposit_complete,
            "expectedCloses": len(result["sessionDates"]), "settlementRows": len(result["rows"]),
            "checkedCloses": sum(bases.values()), "linkedDrawdownCloses": linked,
            "marginBasisCounts": dict(bases), "peakUtilization": None if peak_use is None else float(peak_use),
            "peakUtilizationDate": use_date, "maxDrawdownFraction": None if max_dd is None else float(max_dd),
            "maxDrawdownDate": dd_date}


def replay(spec):
    """Return the original settlement records and a separate, scoped policy decision."""
    effective, requested = fixed_pool_policy(spec)
    result = _settlements(effective)
    result["policy"] = settlement_policy(effective, result, requested)
    return result


def activity(bundle):
    """Atlas activity sidecar for completed settlements, with the expected calendar."""
    rows = []
    for row in bundle["rows"]:
        legs = [{"strategyId": k, "symbol": v["symbol"], "heldDuring": True,
                 "closeQty": v["closeQty"], "marginUsd": v["margin"] / 100,
                 "marginBasis": "schedule_estimate"}
                for k,v in row["members"].items() if v["openingQty"] or v["closeQty"]]
        rows.append({"date": row["date"], "active": len(legs),
                     "overnight": sum(leg["closeQty"] != 0 for leg in legs),
                     "marginUsd": row["margin"] / 100, "marginBasis": row["marginBasis"],
                     **({"closeTime": row["brokerClose"]["time"]} if row["brokerClose"] else {}),
                     "overnightScenarioUsd": row["stressMargin"] / 100, "activePositions": legs})
    return {"source": "Futures settlements. Dated schedule estimates or reconciled broker requirements, as labeled.",
            "rows": rows, "sessionDates": bundle["sessionDates"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--activity", action="store_true", help="Emit Atlas activity sidecar in USD")
    args = parser.parse_args()
    try:
        output = replay(json.loads(args.input.read_text(encoding="utf-8")))
    except (ValueError, OSError) as exc:
        parser.exit(2, f"{exc}\n")
    print(json.dumps(activity(output) if args.activity else output, allow_nan=False))
    policy = output["policy"]
    if args.activity and policy["status"] != "within_observed_limits":
        print(f"Settlement policy {policy['status']}. See full replay for reasons and gaps.", file=sys.stderr)
    return 0 if output["status"] == "complete" and policy["status"] == "within_observed_limits" else 1


if __name__ == "__main__":
    raise SystemExit(main())
