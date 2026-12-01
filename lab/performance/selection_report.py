"""Build research-only portfolio comparisons and reconcile the selected replay on import."""
from datetime import date, timedelta

from .inputs import _fields, parse_time


def require(condition, message):
    if not condition:
        raise ValueError("portfolioSelection: " + message)


def attach_selection(row, source):
    """Read a comparison beside an existing series, or build its selected daily history."""
    if isinstance(source, dict) and "schema" in source:
        receipt = verified_receipt(source)
    else:
        from lab.portfolio_selection import evaluate
        receipt = evaluate(source)
    choice = selected_candidate(receipt)
    if {"times", "csv"} & row.keys():
        evidence = row.setdefault("evidence", {})
        require(isinstance(evidence, dict) and "portfolioSelection" not in evidence,
                "supply one selection receipt")
        evidence["portfolioSelection"] = receipt
        return receipt
    metadata = {"id", "name", "periodsPerYear"}
    _fields(row, metadata, metadata, "portfolioSelection series")
    require(choice is not None, f"{receipt['status']}. Supply a reference history to show a comparison without a winner")
    dates = receipt["replayDates"]
    history = receipt["selectedHistory"]
    opening = receipt["openingDate"] or (date.fromisoformat(dates[0]) - timedelta(days=1)).isoformat()
    times = [parse_time(day) for day in [opening, *dates]]
    pool = receipt["openingPool"] / 100
    equity = [pool, *[mark["equity"] / 100 for mark in history]]
    quantities = [{"strategyId": key, "configuredContracts": n} for key, n in choice["contracts"].items()]
    snapshots = [{"date": day, "accountEquity": value, "cumulativeDeposits": pool, "members": quantities}
                 for day, value in zip([opening, *dates], equity, strict=True)]
    diagnostic = "Required margin at settlement"
    synthetic = receipt["evidenceKind"] == "synthetic"
    notes = [] if receipt["openingDate"] else [
        "The opening date was unspecified. The chart places opening cash on the day before the first settlement. "
        "The full-replay selection CAGR starts at the first dated close."]
    policy_limits = {k: receipt["limits"][k] for k in ("maxDrawdownBps", "utilizationCapBps", "maxGrossDepositsCents")}
    row.update(notes=notes, source=receipt["ledgerSource"], kind="portfolio", currency="USD", frequency="daily", times=times, equity=equity,
               sessionDates=dates, status="Synthetic research comparison" if synthetic else "Historical research comparison",
               accounting="Fixed opening cash. Each settlement includes the selected quantities and net profit or loss.",
               diagnostics=[{"name": diagnostic, "unit": "USD", "times": times[1:],
                             "values": [mark["margin"] / 100 for mark in history], "description": receipt["marginSource"]}],
               marginUtilization={"basis": "schedule_scenario" if synthetic else "schedule_estimate",
                                  "sampling": "Modeled settlement marks", "marginDiagnostic": diagnostic},
               allocation={"version": 1, "currency": "USD", "cashModel": "pooled", "observationBasis": "modeled",
                           "startingFunding": pool, "fundingDate": opening, "snapshots": snapshots},
               evidence={"portfolioSelection": receipt, "type": "synthetic" if synthetic else "retrospective",
                         "policyHistory": {"fundingCoverage": "modeled_opening_only", "equityBasis": "opening_only",
                                           "source": "Opening cash in selected research replay", "limits": policy_limits,
                                           "fundingEvents": [{"kind": "opening", "currency": "USD",
                                                              "time": times[0], "cents": receipt["openingPool"]}]}})

    return receipt


def same_json(left, right):
    # JSON distinguishes booleans from numbers. Python treats True as equal to 1.
    if isinstance(right, dict):
        return isinstance(left, dict) and left.keys() == right.keys() and all(same_json(left[k], v) for k, v in right.items())
    if isinstance(right, list):
        return isinstance(left, list) and len(left) == len(right) and all(same_json(a, b) for a, b in zip(left, right))
    return left == right and isinstance(left, bool) == isinstance(right, bool)


def verified_receipt(info):
    require(isinstance(info, dict) and info.get("schema") == "atlas-portfolio-selection-v1",
            "expected an atlas-portfolio-selection-v1 receipt")
    source = info.get("sourceInput")
    require(isinstance(source, dict), "sourceInput required to reproduce the research comparison")
    from lab.capital import firm_policy
    from lab.portfolio_selection import evaluate
    require(same_json(info.get("firmPolicy"), firm_policy()),
            "policy version or ceilings differ. Rerun sourceInput for a current receipt")
    try:
        expected = evaluate(source)
    except (ValueError, KeyError, TypeError, ArithmeticError) as exc:
        raise ValueError(f"portfolioSelection: invalid sourceInput ({exc})") from exc
    require(same_json(info, expected), "receipt differs from the comparison computed from sourceInput")
    return expected


def selected_candidate(info):
    return next((row for row in info["candidates"] if row["id"] == info["selected"]), None)


def check_selection_series(series, evaluated):
    evidence = series["evidence"]
    require(series["kind"] == "portfolio" and "sizingSearch" not in evidence,
            "a selection needs its own portfolio comparison record")
    info = evidence["portfolioSelection"]
    if id(info) not in evaluated:
        verified_receipt(info)
    choice = selected_candidate(info)
    if choice is None:
        return
    dates = info["replayDates"]
    times = [parse_time(day) for day in dates]
    history = info["selectedHistory"]
    pool = info["openingPool"] / 100
    if info["openingDate"]:
        require(series["times"][0] == parse_time(info["openingDate"]), "opening date differs from the source")
    require(series["currency"] == "USD" and series["frequency"] == "daily" and
            series["times"][1:] == times and series["times"][0] < times[0] and
            series["equity"] == [pool, *[mark["equity"] / 100 for mark in history]], "selected equity history differs")
    basis = series.get("marginUtilization", {})
    margin = next((d for d in series.get("diagnostics", []) if d["name"] == basis.get("marginDiagnostic")), None)
    require(basis.get("basis") in ("schedule_scenario", "schedule_estimate") and "equityDiagnostic" not in basis and
            margin and margin["unit"] == "USD" and margin["times"] == times and
            margin["values"] == [mark["margin"] / 100 for mark in history], "selected settlement margins differ")
    allocation = series.get("allocation", {})
    snapshots = allocation.get("snapshots", [])
    require(allocation.get("currency") == "USD" and allocation.get("cashModel") == "pooled" and
            allocation.get("startingFunding") == pool and
            [parse_time(s["date"]) for s in snapshots] == series["times"], "selected allocation dates or funding differ")
    for snap, value in zip(snapshots, series["equity"], strict=True):
        members = snap.get("members") or []
        require({m["strategyId"]: m.get("configuredContracts") for m in members} == choice["contracts"] and
                snap.get("accountEquity") == value and snap.get("cumulativeDeposits") == pool,
                "selected contract quantities, cash or equity differ from the snapshot")
