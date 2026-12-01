"""Construct a historical portfolio series directly from the selected contract vector."""
from datetime import date, timedelta


def _frozen_settings(problem):
    """Compare effective decisions. Settlement observations and their sources can change."""
    spec = problem.spec
    members = {}
    for key, member in spec["members"].items():
        frozen = dict(member, stepIncrement=member.get("stepIncrement", 1))
        if "allowedContracts" in frozen:
            frozen["allowedContracts"] = sorted(frozen["allowedContracts"])
        members[key] = frozen
    keys = ("openingPool", "currency", "unit", "funding", "cashFlows", "stepDate", "equalityBasis",
            "riskBasis", "objective", "marginBasis", "evidenceKind", "maxDrawdownBps", "maxRiskBps",
            "utilizationCapBps", "maxGrossDepositsCents")
    return {**{k: spec[k] for k in keys}, "commonCashReserve": problem.reserve,
            "maxWeightDriftBps": problem.drift_limit, "marginScenarios": problem.scenarios,
            "members": members}


def searched_series(row, spec, holdout=None):
    from lab import sizing_search
    from .inputs import _fields, parse_time

    fields = {"id", "name", "periodsPerYear"}
    _fields(row, fields, fields | {"openingDate"}, "sizing search series")
    result = sizing_search.evaluate(spec)
    choice = result.get("selected")
    if choice is None:
        reason = result.get("reason") or result.get("reasons") or "No admissible vector was selected."
        counts = (result.get("search") or {}).get("rejectionCounts", {})
        if counts:
            reason += " Rejections: " + ", ".join(f"{key} ({n})" for key, n in sorted(counts.items()))
        raise ValueError(f"{row['id']} sizing search: {result['status']}. {reason} See the sizing-search receipt.")
    contracts = choice["contracts"]
    replay_input = spec if holdout is None else holdout
    later = None
    if holdout is not None:
        calibration = sizing_search.Problem(spec)
        forward = sizing_search.Problem(holdout)
        if _frozen_settings(calibration) != _frozen_settings(forward):
            raise ValueError("Holdout must preserve the effective account policy, member assumptions and stepDate")
        if not holdout.get("sessionDates") or holdout["sessionDates"][0] <= spec["asOf"]:
            raise ValueError("Holdout settlements must start after the sizing decision date")
        history = []
        later, _ = forward.score(forward.vector(contracts), history=history)
    else:
        history = sizing_search.replay_history(spec, contracts)
    first = date.fromisoformat(history[0]["date"])
    opening_label = row.get("openingDate", replay_input.get("openingDate"))
    opening = date.fromisoformat(opening_label) if opening_label else first - timedelta(days=1)
    if "openingDate" in replay_input and opening.isoformat() != replay_input["openingDate"]:
        raise ValueError("openingDate must agree with the sizing input")
    if opening >= first:
        raise ValueError("openingDate must precede the first settlement")
    if later is not None and opening.isoformat() < spec["asOf"]:
        raise ValueError("Holdout opening balance predates the sizing decision")
    failed_at = next((i for i, mark in enumerate(history) if mark["equity"] <= 0), None)
    if failed_at is not None:
        if later is None or later["status"] != "blocked":
            raise ValueError("A selected portfolio exhausted its equity")
        # Atlas stops charts at the first exhausted mark. Close the evidence window there too.
        history = history[:failed_at + 1]
        high = spec["openingPool"]
        depth = 0.0
        for mark in history:
            high = max(high, mark["equity"])
            depth = max(depth, (high-mark["equity"])/high)
        later = dict(later, maxDrawdownFraction=depth, meanUtilization=None, peakUtilization=None)
    dates = [mark["date"] for mark in history]
    times = [parse_time(d) for d in dates]
    pool = spec["openingPool"] / 100
    assigned = choice.get("allowanceByMember") or choice.get("assignedEquityByMember") or {}
    members = [{"strategyId": key, "configuredContracts": q,
                **({"sizingBudget": assigned[key] / 100} if key in assigned else {})}
               for key, q in contracts.items()]
    snapshots = [{"date": opening.isoformat(), "accountEquity": pool, "cumulativeDeposits": pool, "members": members}]
    observations = []
    for mark, session, time in zip(history, replay_input["sessions"][:len(history)], times, strict=True):
        if session["date"] != mark["date"]:
            raise ValueError("Sizing replay and position calendars differ")
        by_strategy = {k: abs(session["members"][k]["position"] * q) for k, q in contracts.items()}
        observations.append({"time": time, "date": mark["date"], "grossContracts": sum(by_strategy.values()),
                             "byStrategy": by_strategy})
        snapshots.append({"date": mark["date"], "accountEquity": mark["equity"] / 100,
                          "cumulativeDeposits": pool, "members": members})
    receipt = {k: result[k] for k in ("status", "equalityBasis", "riskBasis", "objective", "asOf")}
    receipt["firmPolicy"] = result["firmPolicy"]
    receipt["grossExternalDepositsUsd"] = result["grossExternalDeposits"] / 100
    receipt["evidenceKind"] = spec["evidenceKind"]
    receipt["openingEquityUsd"] = pool
    receipt["search"] = {k: result["search"][k] for k in ("total", "evaluated", "feasible", "exhaustive")}
    receipt["selected"] = {k: choice[k] for k in ("meanUtilization", "peakUtilization", "maxDrawdownFraction",
                                                  "contracts", "basisShares")}
    receipt["selected"]["riskFraction"] = choice["risk"] / spec["openingPool"]
    receipt["selected"]["residualEquityUsd"] = choice["residualEquity"] / 100 if choice.get("residualEquity") is not None else None
    receipt["window"] = list(result["window"])
    receipt["selected"]["equityUtilization"] = choice.get("equityUtilization")
    for key in ("allowanceByMember", "deployedEquityByMember", "idleEquityByMember"):
        receipt["selected"][key] = {i: v / 100 for i, v in (choice.get(key) or {}).items()}
    receipt["commonReserveUsd"] = (choice.get("commonCashReserve") or 0) / 100
    receipt["accountMarginSource"] = choice.get("accountMarginSource")
    for key in ("maxRiskBps", "maxWeightDriftBps", "maxDrawdownBps", "utilizationCapBps", "maxGrossDepositsCents"):
        receipt[key] = result["limits"].get(key)
    receipt["marginScenarios"] = result["marginScenarios"]
    receipt["marginBasis"] = spec["marginBasis"]
    receipt["marginSource"] = spec["marginSource"]
    receipt["regulatorySource"] = spec["regulatorySource"]
    baseline = result.get("baseline")
    if baseline:
        receipt["baseline"] = {k: baseline.get(k) for k in ("meanUtilization", "peakUtilization", "maxDrawdownFraction", "status")}
    if later is not None:
        receipt["holdout"] = {k: later.get(k) for k in ("meanUtilization", "peakUtilization", "maxDrawdownFraction", "status", "reasons")}
        receipt["holdout"]["window"] = [dates[0], dates[-1]]
        receipt["holdout"]["fullWindowEnd"] = replay_input["sessionDates"][-1]
        receipt["holdout"]["riskFraction"] = later["risk"] / spec["openingPool"] if later.get("risk") is not None else None
        receipt["holdout"]["maxWeightDrift"] = later.get("maxWeightDrift")
        if spec.get("baselineContracts"):
            later_base = sizing_search.replay(holdout, spec["baselineContracts"])
            receipt["holdout"]["baseline"] = {k: later_base.get(k) for k in ("meanUtilization", "maxDrawdownFraction", "status")}
    policy_history = {
        "equityBasis": "opening_only",
        "fundingCoverage": "modeled_opening_only",
        "source": "Fixed opening balance in the portfolio replay",
        "fundingEvents": [{"kind": "opening", "currency": "USD", "cents": spec["openingPool"],
                           "time": parse_time(opening.isoformat())}],
        "limits": {key: receipt[key] for key in ("maxDrawdownBps", "utilizationCapBps", "maxGrossDepositsCents")},
        "through": times[-1],
    }
    diagnostic = "Required margin at settlement"
    synthetic = spec["evidenceKind"] == "synthetic"
    return {"id": row["id"], "name": row["name"], "kind": "portfolio", "frequency": "daily",
            "periodsPerYear": row["periodsPerYear"], "sessionDates": dates,
            "currency": "USD", "times": [parse_time(opening.isoformat()), *times],
            "equity": [pool, *[h["equity"] / 100 for h in history]],
            "source": replay_input["ledgerSource"], "status": "Synthetic sizing study" if synthetic else "Historical sizing study",
            "accounting": ("Fixed contract counts replayed on a later window with a fresh opening balance."
                           if later is not None else "Fixed opening equity. Contract sizes selected on this historical window."),
            "allocation": {"version": 1, "currency": "USD", "cashModel": "pooled", "observationBasis": "modeled",
                           "startingFunding": pool, "fundingDate": opening.isoformat(),
                           "snapshots": snapshots, "observations": observations},
            "diagnostics": [{"name": diagnostic, "unit": "USD", "times": times,
                             "values": [h["margin"] / 100 for h in history],
                             "description": replay_input["marginSource"]}],
            "marginUtilization": {"basis": "schedule_scenario" if synthetic else "schedule_estimate",
                                  "sampling": "Modeled settlement marks", "marginDiagnostic": diagnostic},
            "evidence": {"sizingSearch": receipt, "policyHistory": policy_history, "type": "synthetic" if synthetic else "retrospective"},
            "notes": ["Holdout replay uses contract counts fixed before this window. Settlement observations cover the supplied times."
                      if later is not None else "Historical calibration and selection used the same settlement window. Intraday peaks and forward performance require separate records."]}


def check_sizing_receipt(row):
    """Check generated and reimported portfolio decisions against their saved account records."""
    from decimal import Decimal
    from math import fsum, isclose
    from lab.capital import firm_policy
    from lab.sizing_search import EQUALITY, EQUITY, MEAN, RISKS
    from .inputs import _allocation_day, _number, _text, parse_time

    def require(ok, reason):
        if not ok:
            raise ValueError("sizingSearch: " + reason)

    def cents(value, key):
        amount = Decimal(str(_number(value, key))) * 100
        require(amount == amount.to_integral_value(), key + " must use whole cents")
        return int(amount)

    info = row["evidence"]["sizingSearch"]
    require(isinstance(info, dict) and row["kind"] == "portfolio", "portfolio receipt expected")
    for key in ("equalityBasis", "riskBasis", "marginSource", "regulatorySource", "objective"):
        _text(info.get(key), "sizingSearch." + key)
    require(info["objective"] in (EQUITY, MEAN), "unknown objective")
    require(info["riskBasis"] in RISKS, "unknown riskBasis")
    require(info.get("evidenceKind") in ("historical", "synthetic"), "unknown evidenceKind")
    _allocation_day(info.get("asOf"))
    current_policy = firm_policy()
    require(info.get("firmPolicy") == current_policy, "policy version or ceilings differ. Rerun the sizing input for a current receipt")
    for key in ("maxDrawdownBps", "utilizationCapBps"):
        value = info.get(key)
        require(type(value) is int and int(key == "utilizationCapBps") <= value <= current_policy[key],
                "invalid effective " + key)
    scenarios = info.get("marginScenarios")
    require(isinstance(scenarios, list), "missing margin scenarios")
    for scenario in scenarios:
        require(isinstance(scenario, dict), "invalid margin scenario")
        requested = scenario.get("requestedCapBps")
        cap = scenario.get("capBps")
        require(type(requested) is int and 0 <= requested <= 10000 and type(cap) is int
                and cap == min(requested, current_policy["utilizationCapBps"]), "invalid effective scenario cap")
    deposit_cap = info.get("maxGrossDepositsCents")
    require(type(deposit_cap) is int and 0 <= deposit_cap <= current_policy["maxGrossDepositsCents"],
            "invalid effective gross deposit limit")
    opening_cash = _number(info.get("openingEquityUsd"), "opening equity")
    opening_cents = cents(opening_cash, "opening equity")
    require(0 < opening_cents <= deposit_cap and
            opening_cash == row["equity"][0] == info.get("grossExternalDepositsUsd"),
            "opening equity and gross deposits must reconcile within the effective deposit limit")
    search = info.get("search", {})
    require(isinstance(search, dict), "search coverage missing")
    tested, total, feasible = (search.get(k) for k in ("evaluated", "total", "feasible"))
    require(all(type(i) is int for i in (tested, total, feasible)) and 0 < feasible <= tested <= total,
            "invalid search coverage")
    require(search.get("exhaustive") is (tested == total), "exhaustive flag differs from coverage")
    require(info.get("status") == ("optimal" if tested == total else "bounded_feasible"), "search scope differs")
    selected = info.get("selected", {})
    require(isinstance(selected, dict), "selected weights missing")
    for key, limit in (("peakUtilization", "utilizationCapBps"), ("maxDrawdownFraction", "maxDrawdownBps"), ("riskFraction", "maxRiskBps")):
        if info.get(limit) is not None:
            require(10000 * _number(selected.get(key), key) <= _number(info[limit], limit) + 1e-9,
                    "selected vector exceeds " + limit)
    q = selected.get("contracts", {})
    shares = selected.get("basisShares", {})
    require(isinstance(shares, dict) and isinstance(q, dict) and q and q.keys() == shares.keys(),
            "member identities differ")
    require(all(type(n) is int and n > 0 for n in q.values()), "invalid whole-contract quantity")
    basis = info["equalityBasis"]
    require(basis in EQUALITY, "unknown equality basis")
    weights = {k: _number(v, "share") for k, v in shares.items()}
    require(isclose(fsum(weights.values()), 1, rel_tol=0, abs_tol=1e-9), "shares must sum to one")
    if basis not in ("portfolio_volatility_contribution", "portfolio_drawdown_contribution"):
        require(all(v >= 0 for v in weights.values()), "negative standalone or cash share")
    tolerance = _number(info.get("maxWeightDriftBps"), "maxWeightDriftBps")
    require(0 <= tolerance <= 10000 and
            max(abs(w - 1 / len(q)) for w in weights.values()) * 10000 <= tolerance + 1e-9,
            "selected shares exceed the effective drift tolerance")

    def cash_map(key):
        mapping = selected.get(key)
        require(isinstance(mapping, dict) and mapping.keys() == q.keys(), key + " member identities differ")
        return {k: cents(v, key) for k, v in mapping.items()}

    funded = basis == "equal_capital"
    if funded or basis == "equal_equity" or selected.get("deployedEquityByMember"):
        reserve = cents(info.get("commonReserveUsd"), "reserve")
        require(0 <= reserve < opening_cents, "invalid common cash reserve")
        deployed = cash_map("deployedEquityByMember")
        total = sum(deployed.values())
        require(all(v > 0 for v in deployed.values()) and total + reserve <= opening_cents,
                "deployments exceed available funded cash")
        require(cents(selected.get("residualEquityUsd"), "residual equity") == opening_cents - total and
                isclose(_number(selected.get("equityUtilization"), "equityUtilization"), total / opening_cents,
                        rel_tol=0, abs_tol=1e-12), "deployed and residual equity must reconcile")
        if funded:
            allowance, idle = cash_map("allowanceByMember"), cash_map("idleEquityByMember")
            share, remainder = divmod(opening_cents - reserve, len(q))
            for i, key in enumerate(sorted(q)):
                require(allowance[key] == share + int(i < remainder), "funded sleeve allowance differs")
                require(idle[key] == allowance[key] - deployed[key] and idle[key] >= 0,
                        "deployment does not reconcile to funded capital")
        if funded or basis == "equal_equity":
            amounts = allowance if funded else deployed
            basis_total = sum(amounts.values())
            require(all(isclose(weights[k], amounts[k] / basis_total, rel_tol=0, abs_tol=1e-12)
                        for k in q), "basis shares differ from funded or deployed cash")

    allocation = row.get("allocation", {})
    require(allocation.get("snapshots") and row.get("currency") == "USD", "USD allocation snapshots required")
    if funded:
        require([parse_time(s["date"]) for s in allocation["snapshots"]] == row["times"],
                "funded snapshots must cover the opening balance and every settlement")
    for snap in allocation["snapshots"]:
        members = snap.get("members", [])
        require(len(members) == len(q) and {m["strategyId"]: m.get("configuredContracts") for m in members} == q,
                "saved contract quantities differ from the selected vector")
        if funded:
            for member in members:
                budget = member.get("sizingBudget")
                require(budget is not None and cents(budget, "sizingBudget") == allowance[member["strategyId"]],
                        "snapshot sizingBudget differs from the funded sleeve allowance")
        require(snap.get("cumulativeDeposits") == opening_cash, "later deposit in fixed opening account")
    spec = row.get("marginUtilization", {})
    margin = next((d for d in row.get("diagnostics", []) if d["name"] == spec.get("marginDiagnostic")), None)
    require(margin and margin["times"] == row["times"][1:], "matched settlement margins required")
    from datetime import datetime, timezone
    iso = lambda t: datetime.fromtimestamp(t / 1000, timezone.utc).date().isoformat()
    scores = info.get("holdout", selected)
    if "holdout" in info:
        later = info["holdout"]
        require(isinstance(later, dict) and later.get("window") == [iso(row["times"][1]), iso(row["times"][-1])],
                "holdout dates differ from the equity series")
        require(iso(row["times"][0]) >= info["asOf"] and later["window"][0] > info["asOf"],
                "holdout reuses dates from before selection")
        reasons = later.get("reasons")
        require(isinstance(reasons, list) and later.get("status") == ("blocked" if reasons else "feasible"),
                "holdout status and risk checks differ")
        if later["status"] == "feasible":
            for key, limit in (("peakUtilization", "utilizationCapBps"), ("maxDrawdownFraction", "maxDrawdownBps"),
                               ("riskFraction", "maxRiskBps"), ("maxWeightDrift", "maxWeightDriftBps")):
                if info.get(limit) is None:
                    continue
                require(10000 * _number(later.get(key), key) <= _number(info.get(limit), limit) + 1e-9,
                        "holdout exceeds " + limit)
    else:
        require(info.get("window") == [iso(row["times"][1]), iso(row["times"][-1])],
                "calibration window differs from saved equity")
    require(isinstance(scores, dict), "missing realized risk measures")
    if all(v > 0 for v in row["equity"]):
        ratios = [m / e for m, e in zip(margin["values"], row["equity"][1:], strict=True)]
        for key, value in (("meanUtilization", fsum(ratios)/len(ratios)), ("peakUtilization", max(ratios))):
            require(isclose(_number(scores.get(key), key), value, abs_tol=1e-12), key + " differs from the replay")
    high = row["equity"][0]
    drawdown = 0
    for value in row["equity"]:
        high = max(high, value)
        drawdown = max(drawdown, (high - value) / high)
    require(isclose(drawdown, _number(scores.get("maxDrawdownFraction"), "drawdown"), abs_tol=1e-12),
            "drawdown differs from the replay")
