"""Synthetic walk-forward account examples. Amounts are USD cents."""
import json
import subprocess
import sys
from copy import deepcopy

import pytest

from lab.quarterly_rebalance import evaluate
from lab.selection_funnel import DESK_STEPS


def session(stamp, pnl, cost=0, margin=10):
    return {"date": stamp, "members": {"a": dict(netPnl=pnl, cost=cost, margin=margin,
                                                 regulatoryMargin=8)}}


def problem():
    dates = ["2024-01-02", "2024-02-01", "2024-03-28"]
    cutoff = "2024-03-29"
    first = "2024-04-01"
    history = [session(d, 10) for d in dates]
    hold = [session(first, 120), session("2024-06-28", 10), session("2024-07-01", 20)]
    for row in hold:
        row["knownAsOf"] = row["date"]
    sel = dict(evidenceKind="synthetic", ledgerSource="unit ledger", marginBasis="dated_gross_schedule",
               marginSource="broker", regulatorySource="floor", costSource="ledger",
               membershipSource="desk", openingPool=1000, asOf=cutoff, holdoutStart=first,
               funnel=dict(mandate=dict(asOf=dates[0], source="mandate"), holdoutStart=first,
                           strategies=[dict(strategyId="a", decision="eligible", reason="approved",
                                            steps=[dict(stage=s, source=s, asOf=dates[0]) for s in DESK_STEPS])]),
               members={"a": dict(family="rates", equityPerContract=550, allowedContracts=[1, 2],
                                  asOf=dates[0], source="lot schedule")},
               sessions=history, fitDates=dates[1:], replayDates=dates, controlMembers=["a"],
               search={"maxEvaluations": 4}, mandate=dict(commonCashReserve=0, maxMemberShareBps=10000,
                                                         maxFamilyShareBps=10000, maxGrossDepositsCents=1000,
                                                         weights=dict(growth=1, drawdown=0, smoothness=0,
                                                                      correlation=0, familyConcentration=0)))
    return dict(selectionInput=sel, knownAsOf=cutoff,
                quarterCloses=dict(asOf=cutoff, source="settlement calendar", dates=["2024-06-28", "2024-09-30"]),
                holdingDates=[row["date"] for row in hold],
                holdingSessions=hold, rebalanceCosts=dict(asOf=cutoff, source="fees", perContractCents={"a": 2}))


def test_compounds_and_charges_only_changed_contracts():
    spec = problem()
    original = deepcopy(spec)
    result = evaluate(spec)
    assert result["status"] == "complete"
    first, second = result["quarters"]
    assert [first["contracts"], second["contracts"]] == [{"a": 1}, {"a": 2}]
    assert first["targetWeights"] == {"a": .55}
    assert second["openingEquityCents"] == 1128
    assert second["targetWeights"]["a"] == pytest.approx(1100 / 1128)
    assert [d["rebalanceCostCents"] for d in (first, second)] == [2, 2]
    assert result["grossDepositsCents"] == 1000
    assert result["endingEquityCents"] == 1166 and result["earnedEquityCents"] == 166
    assert [r["equityCents"] for r in result["history"]] == [1118, 1128, 1166]
    assert spec == original


def test_future_prices_and_a_shorter_prefix_do_not_change_prior_decisions():
    spec = problem()
    baseline = evaluate(spec)
    spec["holdingSessions"][-1]["members"]["a"]["netPnl"] = -999
    changed = evaluate(spec)
    assert changed["quarters"] == baseline["quarters"]
    assert changed["history"][:-1] == baseline["history"][:-1]
    spec["holdingSessions"].pop()
    spec["holdingDates"].pop()
    prefix = evaluate(spec)
    assert prefix["quarters"] == baseline["quarters"][:1]
    assert prefix["history"] == baseline["history"][:2]


def test_drawdown_carries_the_previous_quarter_high():
    spec = problem()
    spec["selectionInput"]["members"]["a"]["allowedContracts"] = [1]
    for row, net in zip(spec["holdingSessions"], [200, -90, -95]):
        row["members"]["a"]["netPnl"] = net
    out = evaluate(spec)
    assert out["status"] == "blocked"
    assert out["quarters"][1]["rebalanceCostCents"] == 0
    assert out["history"][-1]["drawdownCents"] == 185
    assert {"date": "2024-07-01", "check": "drawdown"} in out["breaches"]


def test_stress_reserve_combines_margin_and_loss_from_different_quarters():
    spec = problem()
    spec["selectionInput"]["members"]["a"]["allowedContracts"] = [1]
    spec["holdingSessions"][0]["members"]["a"]["margin"] = 390
    spec["holdingSessions"][-1]["members"]["a"]["netPnl"] = -90
    result = evaluate(spec)
    assert {"date": "2024-07-01", "check": "pool_reserve"} in result["breaches"]


def test_marked_margin_floor_and_cost_stress_use_the_whole_book():
    spec = problem()
    spec["selectionInput"]["mandate"]["utilizationCapBps"] = 1000
    spec["holdingSessions"][-1]["members"]["a"].update(regulatoryMargin=65, cost=85)
    spec["holdingDates"][-1] = "2024-09-30"
    spec["holdingSessions"][-1].update(date="2024-09-30", knownAsOf="2024-09-30")
    out = evaluate(spec)
    checks = [b["check"] for b in out["breaches"]]
    assert "utilization" in checks and "doubled_cost_pnl" in checks
    assert out["history"][-1]["marginCents"] == 130


@pytest.mark.parametrize("fault", ["late-source", "late-cost", "late-mark", "missing-cost", "missing-mark",
                                   "skipped-quarter", "missing-date", "funding", "bad-holdout"])
def test_unavailable_or_invalid_evidence_fails_closed(fault):
    spec = problem()
    if fault == "late-source":
        spec["knownAsOf"] = "2024-04-01"
    elif fault == "late-cost":
        spec["rebalanceCosts"]["asOf"] = "2024-04-01"
    elif fault == "late-mark":
        spec["holdingSessions"][1]["knownAsOf"] = "2024-07-02"
    elif fault == "missing-cost":
        spec["rebalanceCosts"]["perContractCents"].clear()
    elif fault == "missing-mark":
        del spec["holdingSessions"][0]["members"]["a"]["margin"]
    elif fault == "skipped-quarter":
        spec["holdingDates"][-1] = spec["holdingSessions"][-1]["date"] = "2024-10-01"
        spec["holdingSessions"][-1]["knownAsOf"] = "2024-10-01"
    elif fault == "missing-date":
        spec["holdingSessions"].pop()
    elif fault == "funding":
        spec["selectionInput"]["cashFlows"] = "daily"
    else:
        spec["selectionInput"]["funnel"]["holdoutStart"] = "2024-04-15"
    with pytest.raises(ValueError):
        evaluate(spec)


def test_cli_outputs_reproducible_receipt(tmp_path):
    spec = problem()
    path, output = tmp_path / "input.json", tmp_path / "receipt.json"
    path.write_text(json.dumps(spec))
    command = [sys.executable, "-m", "lab.quarterly_rebalance", str(path), "--output", str(output)]
    subprocess.run(command, check=True)
    assert json.loads(output.read_text()) == evaluate(spec)
    spec["selectionInput"]["mandate"]["maxGrossDepositsCents"] = 999
    path.write_text(json.dumps(spec))
    assert subprocess.run(command).returncode == 1
    assert json.loads(output.read_text())["status"] == "blocked"
    del spec["knownAsOf"]
    path.write_text(json.dumps(spec))
    failure = subprocess.run(command, capture_output=True, text=True)
    assert failure.returncode == 2 and "Traceback" not in failure.stderr


def two_members():
    spec = problem()
    base = spec["selectionInput"]
    base["members"]["a"].update(equityPerContract=100, allowedContracts=[1])
    base["members"]["b"] = dict(base["members"]["a"], family="index")
    base["funnel"]["strategies"].append(dict(base["funnel"]["strategies"][0], strategyId="b"))
    base["controlMembers"] = ["a", "b"]
    spec["rebalanceCosts"]["perContractCents"]["b"] = 3
    for row in base["sessions"] + spec["holdingSessions"]:
        row["members"]["b"] = dict(row["members"]["a"])
    return spec


def test_exit_fees_and_unchanged_members():
    spec = two_members()
    # Both positive during training, then b loses and a remains profitable.
    for row in spec["holdingSessions"][:2]:
        row["members"]["a"]["netPnl"] = 40
        row["members"]["b"]["netPnl"] = -20
    result = evaluate(spec)
    first, second = result["quarters"]
    assert first["contracts"] == {"a": 1, "b": 1} and first["rebalanceCostCents"] == 5
    assert second["contracts"] == {"a": 1} and second["rebalanceCostCents"] == 3
    assert result["endingEquityCents"] == 1052


def test_two_members_combine_regulatory_floors_net_costs_and_margin():
    spec = two_members()
    spec["selectionInput"]["mandate"]["utilizationCapBps"] = 1500
    for name in ("a", "b"):
        spec["holdingSessions"][0]["members"][name].update(regulatoryMargin=100, cost=7)
    out = evaluate(spec)
    assert out["status"] == "blocked"
    row = out["history"][0]
    assert (row["equityCents"], row["costsCents"], row["marginCents"]) == (1235, 19, 200)
    assert out["breaches"] == [{"date": row["date"], "check": "utilization"}]


def test_common_cash_reserve_survives_transition_fee():
    spec = problem()
    base = spec["selectionInput"]
    base["mandate"]["commonCashReserve"] = 450
    out = evaluate(spec)
    assert out["status"] == "blocked"
    assert out["history"] == []
    assert out["quarters"][0]["selected"] is None
    assert any("assigned_equity" in reasons for reasons in out["quarters"][0]["rejected"].values())


def test_double_cost_includes_initial_transition_twice_and_regular_cost_once_more():
    spec = problem()
    spec["holdingDates"] = spec["holdingDates"][:1]
    spec["holdingSessions"] = spec["holdingSessions"][:1]
    spec["holdingDates"][0] = "2024-06-28"
    spec["holdingSessions"][0].update(date="2024-06-28", knownAsOf="2024-06-28")
    spec["holdingSessions"][0]["members"]["a"].update(netPnl=9, cost=5)
    result = evaluate(spec)
    row = result["history"][0]
    assert row["netPnlCents"] == 7 and row["doubledCostPnlCents"] == 0
    assert result["breaches"] == [dict(date=row["date"], check="doubled_cost_pnl")]


def test_interim_loss_recovers_without_changing_prefix_status_or_ledger():
    spec = problem()
    spec["holdingSessions"][0]["members"]["a"]["netPnl"] = -10
    spec["holdingSessions"][1]["members"]["a"]["netPnl"] = 140
    full = evaluate(spec)
    assert full["status"] == "complete"
    for length in (1, 2):
        short = dict(spec, holdingDates=spec["holdingDates"][:length],
                     holdingSessions=spec["holdingSessions"][:length])
        prefix = evaluate(short)
        assert prefix["status"] == "complete" and not prefix["breaches"]
        assert prefix["history"] == full["history"][:length]
        assert prefix["quarters"] == full["quarters"][:1]
    first, close = full["history"][:2]
    assert first["doubledCostPnlCents"] < 0 < close["doubledCostPnlCents"]
    assert not first["isQuarterClose"] and close["isQuarterClose"]


def test_inception_margin_cap_remains_binding_after_compounding():
    spec = problem()
    spec["holdingSessions"][-1]["members"]["a"]["regulatoryMargin"] = 210
    result = evaluate(spec)
    row = result["history"][-1]
    assert row["marginToQuarterOpeningEquity"] == pytest.approx(420 / 1128)
    assert row["marginToInceptionEquity"] == .42
    checks = {b["check"] for b in result["breaches"]}
    assert "inception_opening_margin" in checks and "quarter_opening_margin" not in checks


@pytest.mark.parametrize("fault", ["absent", "late", "missing-quarter", "missing-close-mark", "ambiguous"])
def test_quarter_close_requires_a_known_consistent_schedule(fault):
    spec = problem()
    if fault == "absent":
        del spec["quarterCloses"]
    elif fault == "late":
        spec["quarterCloses"]["asOf"] = "2024-04-05"
    elif fault == "missing-quarter":
        spec["quarterCloses"]["dates"].pop()
    elif fault == "missing-close-mark":
        spec["quarterCloses"]["dates"][0] = "2024-06-29"
    else:
        spec["quarterCloses"]["dates"].insert(0, "2024-06-27")
    with pytest.raises(ValueError):
        evaluate(spec)


def test_failed_scheduled_close_stops_both_short_and_extended_runs():
    spec = problem()
    spec["holdingSessions"][0]["members"]["a"]["netPnl"] = 5
    spec["holdingSessions"][1]["members"]["a"]["netPnl"] = -3
    full = evaluate(spec)
    short = evaluate(dict(spec, holdingDates=spec["holdingDates"][:2],
                          holdingSessions=spec["holdingSessions"][:2]))
    assert short == full
    assert full["breaches"] == [{"date": "2024-06-28", "check": "doubled_cost_pnl"}]
