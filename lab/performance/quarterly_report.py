"""Adapt a verified quarterly replay to the ordinary equity, margin and allocation views."""
from .inputs import _fields, _validate_allocation, parse_time
from .selection_report import same_json


def make_series(item, spec):
    from lab.quarterly_rebalance import evaluate

    _fields(item, {"id", "name", "periodsPerYear"}, {"id", "name", "periodsPerYear"}, "quarterlyRebalanceFile")
    run = evaluate(spec)
    if not run["history"]:
        raise ValueError("Quarterly replay has no holding marks. Inspect its receipt for the blocked decision.")
    return series_from_run(item, spec, run)


def series_from_run(item, spec, run):
    source = spec["selectionInput"]
    opening = run["openingPool"]
    quarters = {q["quarter"]: q for q in run["quarters"]}
    history = run["history"]
    start = run["quarters"][0]["asOf"]
    dates = [h["date"] for h in history]
    times = [parse_time(d) for d in [start, *dates]]
    equity = [opening / 100] + [h["equityCents"] / 100 for h in history]
    snapshots = [dict(date=start, accountEquity=equity[0], cumulativeDeposits=opening / 100, members=[])]
    events = []
    previous = None
    for h in history:
        q = quarters[h["quarter"]]
        if q["quarter"] != previous:
            quantities = q["contracts"]
            members = [dict(strategyId=k, configuredContracts=size,
                            sizingBudget=size * source["members"][k]["equityPerContract"] / 100)
                       for k, size in sorted(quantities.items())]
            events.append(dict(quarter=q["quarter"], effective=h["date"], asOf=q["asOf"],
                               openingEquity=q["openingEquityCents"] / 100, cost=q["rebalanceCostCents"] / 100,
                               contracts=quantities, weights=q["targetWeights"]))
            previous = q["quarter"]
        snapshots.append(dict(date=h["date"], accountEquity=h["equityCents"] / 100,
                              cumulativeDeposits=opening / 100, members=members))
    synthetic = source["evidenceKind"] == "synthetic"
    diagnostic = "Quarterly portfolio settlement margin"
    fund = dict(fundingCoverage="modeled_opening_only", equityBasis="opening_only", source="Initial funding ledger",
                fundingEvents=[dict(kind="opening", currency="USD", time=times[0], cents=opening)])
    # Keep the same governed profile used in selection. More restrictive account mandates still bind.
    fund["limits"] = {k: run["limits"][k]
                      for k in ("maxDrawdownBps", "utilizationCapBps", "maxGrossDepositsCents")}
    return dict(item, kind="portfolio", currency="USD", frequency="daily", times=times, sessionDates=dates,
                equity=equity, source=source["ledgerSource"],
                status="Synthetic quarterly replay" if synthetic else "Historical quarterly replay",
                accounting="Opening-only funding. Daily equity includes net trading results and costs of changing contract quantities.",
                diagnostics=[dict(name=diagnostic, unit="USD", times=times[1:],
                                  values=[h["marginCents"] / 100 for h in history], description=source["marginSource"])],
                marginUtilization=dict(basis="schedule_scenario" if synthetic else "schedule_estimate",
                                       sampling="Modeled settlement marks", marginDiagnostic=diagnostic),
                allocation=dict(version=1, currency="USD", cashModel="pooled", observationBasis="modeled",
                                fundingDate=start, startingFunding=opening / 100, snapshots=snapshots),
                evidence=dict(type="synthetic" if synthetic else "retrospective", policyHistory=fund,
                              quarterlyRebalance=dict(sourceInput=spec, schedule=events, status=run["status"], breaches=run["breaches"])))


def check_series(row, evaluated):
    record = row["evidence"]["quarterlyRebalance"]
    if evaluated.get(id(record)) is record:
        return
    if not isinstance(record, dict) or not isinstance(record.get("sourceInput"), dict):
        raise ValueError("Quarterly selection requires the original dated inputs")
    keys = ("id", "name", "periodsPerYear")
    expected = make_series({k: row[k] for k in keys}, record["sourceInput"])
    expected["allocation"] = _validate_allocation(expected["allocation"])
    for k in ("kind", "currency", "frequency", "sessionDates", "equity", "times", "diagnostics", "marginUtilization", "allocation"):
        if not same_json(row.get(k), expected[k]):
            raise ValueError(f"Quarterly {k} differs from the causal replay")
    for k in ("quarterlyRebalance", "policyHistory"):
        if not same_json(row["evidence"].get(k), expected["evidence"][k]):
            raise ValueError(f"Quarterly {k} differs from the causal replay")
