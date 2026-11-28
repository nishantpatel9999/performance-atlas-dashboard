"""All monetary examples in this file are synthetic unit tests."""
import json
import subprocess
import sys

import pytest

from lab.portfolio_selection import evaluate
from lab.selection_funnel import DESK_STEPS


def fixture():
    dates = [f"2024-01-0{i}" for i in range(2, 7)]
    streams = {"a": [10, 12, -6, 10, -4], "b": [5, -2, 12, -1, 10],
               "c": [10, 12, -6, 10, -4]}
    return dict(evidenceKind="synthetic", ledgerSource="test ledger", marginBasis="dated_gross_schedule",
                marginSource="test broker gross", regulatorySource="test regulatory", costSource="test costs",
                membershipSource="test universe", openingPool=1000, asOf=dates[-1], holdoutStart="2024-01-07",
                funnel=dict(mandate=dict(asOf="2024-01-01", source="test mandate"), holdoutStart="2024-01-07",
                            strategies=[dict(strategyId=k, decision="eligible", reason="fixture",
                                             steps=[dict(stage=s, source="test", asOf="2024-01-01") for s in DESK_STEPS])
                                        for k in streams]),
                members={k: dict(family="index" if k != "b" else "rates", equityPerContract=100,
                                 allowedContracts=[1, 2, 5], asOf="2024-01-01", source="test unit") for k in streams},
                sessions=[dict(date=d, members={k: dict(netPnl=p[i], cost=1, margin=5, regulatoryMargin=8)
                                                for k, p in streams.items()}) for i, d in enumerate(dates)],
                fitDates=dates[1:], replayDates=dates, controlMembers=["a", "b"],
                candidates=[dict(id="ab", contracts={"a": 1, "b": 1}), dict(id="ac", contracts={"a": 2, "c": 1})],
                mandate=dict(commonCashReserve=0, maxMemberShareBps=10000, maxFamilyShareBps=10000))


def test_audit_ranking_and_control():
    spec = fixture()
    spec["mandate"]["weights"] = dict(growth=1, drawdown=1, smoothness=2, correlation=1, familyConcentration=1)
    got = evaluate(spec)
    assert got["status"] == "selected" and got["ranking"][0] == got["selected"] == "ab"
    assert got["funnel"]["selectionCutoff"] == spec["replayDates"][-1]
    assert got["coverage"]
    rows = {row["id"]: row for row in got["candidates"]}
    ab, ac = rows["ab"], rows["ac"]
    assert ab["fit"]["metrics"]["netPnl"] == 31
    assert ab["fit"]["metrics"]["doubledCostPnl"] == 23
    assert ab["replay"]["metrics"]["netPnl"] == 46
    assert ab["preferences"]["correlation"] < ac["preferences"]["correlation"]
    assert ac["concentration"]["familyMemberCounts"] == {"index": 2}
    assert ab["preferences"]["familyConcentration"] == .5
    assert ab["replay"]["metrics"]["peakMargin"] == 16
    assert got["selectedHistory"][0] == dict(date=spec["replayDates"][0], equity=1015, margin=16, netPnl=15)
    assert got["comparison"]["replay"]["netPnl"] == 46 - 230
    assert got["control"]["contracts"] == {"a": 5, "b": 5}
    assert all(v["passed"] for v in ab["fit"]["gates"].values())


def test_only_fit_scores_preferences_and_long_history_can_block():
    spec = fixture()
    baseline = evaluate(spec)["candidates"][0]["preferences"]
    spec["sessions"][0]["members"]["a"]["netPnl"] = 200
    assert evaluate(spec)["candidates"][0]["preferences"] == baseline
    spec["sessions"][0]["members"]["a"]["netPnl"] = -240
    row = evaluate(spec)["candidates"][0]
    assert "replay.drawdown" in row["reasons"]
    assert "fit.drawdown" not in row["reasons"]
    assert row["replay"]["metrics"]["maxDrawdownFraction"] == .235


@pytest.mark.parametrize("key,value,blocked", [
    ("maxMembersPerFamily", 1, "family_member_count"),
    ("maxFamilyShareBps", 7000, "family_capital_share"),
    ("maxMemberShareBps", 6500, "member_capital_share"),
    ("maxFamilyMarginShareBps", 8000, "fit.family_margin_share"),
    ("commonCashReserve", 750, "assigned_equity"),
    ("maxGrossDepositsCents", 999, "fit.gross_deposits"),
])
def test_explicit_mandates(key, value, blocked):
    spec = fixture()
    spec["mandate"][key] = value
    row = evaluate(spec)["candidates"][1]
    assert row["status"] == "blocked" and blocked in row["reasons"]
    assert row["preferenceScore"] is None


def test_concurrent_family_margin_uses_positive_marks_and_dated_peak():
    spec = fixture()
    for session in spec["sessions"]:
        for obs in session["members"].values():
            obs.update(margin=0, regulatoryMargin=0)
    obs = spec["sessions"][-1]["members"]
    obs["a"]["margin"] = 9
    obs["b"]["regulatoryMargin"] = 1
    spec["mandate"]["maxFamilyMarginShareBps"] = 8999
    row = evaluate(spec)["candidates"][0]
    assert row["fit"]["metrics"]["familyMarginSessions"] == 1
    assert row["fit"]["metrics"]["peakFamilyMarginShare"]["index"] == dict(share=.9, date=spec["fitDates"][-1])
    assert "fit.family_margin_share" in row["reasons"]
    spec["mandate"]["maxFamilyMarginShareBps"] = 9000
    assert evaluate(spec)["candidates"][0]["status"] == "feasible"


def test_pool_opening_and_matched_margin_and_doubled_cost_are_distinct():
    spec = fixture()
    spec["mandate"]["utilizationCapBps"] = 3000
    obs = spec["sessions"][1]["members"]
    obs["a"].update(netPnl=-100, regulatoryMargin=280, cost=500)
    row = evaluate(spec)["candidates"][0]
    assert "fit.utilization" in row["reasons"] and "fit.opening_pool_utilization" not in row["reasons"]
    assert "fit.doubled_cost_pnl" in row["reasons"]
    obs["a"]["regulatoryMargin"] = 510
    reasons = evaluate(spec)["candidates"][0]["reasons"]
    assert {"fit.pool_reserve", "fit.opening_pool_utilization"} <= set(reasons)


def test_missing_marks_do_not_rank_or_impute():
    spec = fixture()
    del spec["sessions"][2]["members"]["b"]
    got = evaluate(spec)
    assert got["ranking"] == ["ac"] and got["candidates"][0]["status"] == "unsupported"
    assert got["control"]["status"] == "unsupported"


@pytest.mark.parametrize("bad", ["sealed", "mismatch", "postdated", "asof", "fit", "margin", "duplicate"])
def test_reject_invalid_evidence(bad):
    spec = fixture()
    if bad == "sealed":
        spec["holdoutStart"] = spec["funnel"]["holdoutStart"] = spec["replayDates"][-1]
    if bad == "mismatch":
        spec["funnel"]["holdoutStart"] = "2024-01-08"
    if bad == "postdated":
        spec["members"]["a"]["asOf"] = spec["fitDates"][-1]
    if bad == "asof":
        spec["asOf"] = spec["holdoutStart"]
    if bad == "fit":
        spec["fitDates"].pop(1)
    if bad == "margin":
        spec["marginBasis"] = "candidate_account"
    if bad == "duplicate":
        spec["candidates"][1]["contracts"] = spec["candidates"][0]["contracts"]
    with pytest.raises(ValueError):
        evaluate(spec)


def test_cli_workflow_and_output_path(tmp_path):
    problem, receipt = tmp_path/"in.json", tmp_path/"out.json"
    spec = fixture()
    problem.write_text(json.dumps(spec))
    cmd = [sys.executable, "-m", "lab.portfolio_selection", str(problem), "--output", str(receipt)]
    subprocess.run(cmd, check=True)
    assert json.loads(receipt.read_text()) == evaluate(spec)
    spec["funnel"]["strategies"].clear()
    problem.write_text(json.dumps(spec))
    run = subprocess.run(cmd, capture_output=True, text=True)
    assert run.returncode == 2 and "Traceback" not in run.stderr


def test_equal_capital_control_cannot_silently_drop_member():
    spec = fixture()
    spec["members"]["b"]["equityPerContract"] = 600
    got = evaluate(spec)
    assert got["control"]["status"] == "blocked"
    assert got["comparison"]["fit"] is None


def test_bounded_search_and_firm_limits():
    spec = fixture()
    del spec["candidates"]
    spec["search"] = {"maxEvaluations": 5}
    spec["mandate"].update(utilizationCapBps=9000, maxDrawdownBps=9000, maxGrossDepositsCents=90000000)
    got = evaluate(spec)
    assert len(got["candidates"]) == got["coverage"]["tested"]
    assert len(got["candidates"]) in (5, 6)
    assert got["limits"]["utilizationCapBps"] == 7500
    assert got["limits"]["maxDrawdownBps"] == 1500
    assert got["limits"]["maxGrossDepositsCents"] == 30000000


def test_default_and_independent_opening_matched_and_drawdown_limits():
    spec = fixture()
    row = evaluate(spec)["candidates"][0]
    gates = row["fit"]["gates"]
    assert (gates["drawdown"]["limit"], gates["opening_pool_utilization"]["limit"],
            gates["utilization"]["limit"]) == (.15, .4, .75)
    spec["sessions"][1]["members"]["a"].update(netPnl=500, margin=405)
    row = evaluate(spec)["candidates"][0]
    assert "fit.opening_pool_utilization" in row["reasons"] and "fit.utilization" not in row["reasons"]
    spec["mandate"].update(maxOpeningMarginBps=4500, maxDrawdownBps=1900)
    got = evaluate(spec)
    assert "fit.opening_pool_utilization" in got["candidates"][0]["reasons"]
    assert got["limits"]["maxDrawdownBps"] == 1500 and got["limits"]["maxOpeningMarginBps"] == 4000
    assert got["requestedMandate"]["maxDrawdownBps"] == 1900 and got["requestedMandate"]["maxOpeningMarginBps"] == 4500
    assert got["firmPolicy"]["maxDrawdownBps"] == 2000 and got["firmPolicy"]["utilizationCapBps"] == 7500
    spec["mandate"].update(maxOpeningMarginBps=9000, maxDrawdownBps=1000)
    limits = evaluate(spec)["limits"]
    assert limits["maxOpeningMarginBps"] == 4000 and limits["maxDrawdownBps"] == 1000


def test_complete_year_mean_and_compound_growth_use_known_closes():
    spec = fixture()
    spec["openingDate"] = "2019-12-31"
    dates = ["2020-01-02", "2020-12-31", "2021-01-04", "2021-12-30", "2022-01-03"]
    spec["replayDates"], spec["fitDates"] = dates, dates[:-1]
    spec["yearEndDates"] = ["2021-12-30"]
    for session, stamp in zip(spec["sessions"], dates):
        session["date"] = stamp
    for member in spec["members"].values():
        member["asOf"] = spec["openingDate"]
    spec["asOf"] = "2024-01-05"
    spec["mandate"]["growthMetric"] = "meanCalendarYearReturn"
    got = evaluate(spec)
    row = got["candidates"][0]
    assert got["funnel"]["selectionCutoff"] == spec["asOf"]
    metrics = row["fit"]["metrics"]
    first, second = (1025/1000 - 1), (1040/1025 - 1)
    assert metrics["meanCalendarYearReturn"] == pytest.approx((first + second)/2)
    assert row["preferences"]["growth"] == metrics["meanCalendarYearReturn"]
    assert metrics["cagr"] == pytest.approx((1040/1000)**(365.2425 / 730) - 1)
    assert [y["complete"] for y in row["replay"]["metrics"]["calendarYears"]] == [True, True, False]
    assert {"cagr", "meanCalendarYearReturn"} <= got["comparison"]["fit"].keys()


def test_partial_calendar_and_undated_opening_are_disclosed():
    spec = fixture()
    got = evaluate(spec)
    row = got["candidates"][0]
    for key, basis in (("fit", "dated_opening_equity"), ("replay", "first_dated_close")):
        m = row[key]["metrics"]
        assert m["annualization"]["shortWindow"] and m["annualization"]["basis"] == basis
        assert m["meanCalendarYearReturn"] is None
        assert not m["calendarYears"][0]["complete"]
    spec["mandate"]["growthMetric"] = "meanCalendarYearReturn"
    got = evaluate(spec)
    assert got["status"] == "unsupported" and got["selected"] is None and got["ranking"] == []
    assert got["candidates"][0]["feasibilityStatus"] == "feasible"
    assert "fit.growth: missing meanCalendarYearReturn" in got["preferenceFailures"]["ab"]


def test_net_pair_correlations_weight_actual_deployed_cash():
    spec = fixture()
    spec["candidates"] = [dict(id="abc", contracts={"a": 2, "b": 1, "c": 5})]
    for i, row in enumerate(spec["sessions"]):
        # Costs change gross correlation, while the net series is unchanged.
        row["members"]["c"]["cost"] = [0, 2, 100, 0, 200][i]
    row = evaluate(spec)["candidates"][0]
    pairs = {(p["left"], p["right"]): p for p in row["fit"]["pairCorrelations"]}
    assert pairs["a", "c"]["correlation"] == pytest.approx(1)
    assert pairs["a", "c"]["weight"] == pytest.approx(10/17)
    assert row["preferences"]["correlation"] == pytest.approx(sum(
        p["weight"] * p["correlation"] for p in pairs.values()))


def test_weights_change_preferences_without_overriding_limits():
    spec = fixture()
    spec["mandate"]["commonCashReserve"] = 700  # Control vector equals the nominated ab book.
    spec["mandate"]["weights"] = {k: int(k == "growth") for k in
                                 ["growth", "drawdown", "smoothness", "correlation", "familyConcentration"]}
    assert evaluate(spec)["selected"] == "ac"
    spec["mandate"]["maxMembersPerFamily"] = 1
    assert evaluate(spec)["ranking"] == ["ab"]


def test_flat_leg_correlation_and_zero_stressed_profit_are_explicit():
    spec = fixture()
    for row in spec["sessions"]:
        row["members"]["a"].update(netPnl=1, cost=1)
        row["members"]["b"].update(netPnl=1, cost=1)
    got = evaluate(spec)
    row = got["candidates"][0]
    assert row["fit"]["metrics"]["doubledCostPnl"] == 0
    assert "fit.doubled_cost_pnl" in row["reasons"]
    assert row["preferences"]["correlation"] is None
    assert row["fit"]["pairCorrelations"][0]["correlation"] is None


def test_undocumented_december_settlement_does_not_establish_year_end():
    spec = fixture()
    dates = ["2020-01-02", "2020-06-30", "2020-12-23", "2021-01-04", "2021-01-05"]
    spec.update(openingDate="2019-12-31", replayDates=dates, fitDates=dates[:-1])
    for member in spec["members"].values():
        member["asOf"] = spec["openingDate"]
    for session, stamp in zip(spec["sessions"], dates):
        session["date"] = stamp
    assert evaluate(spec)["candidates"][0]["fit"]["metrics"]["meanCalendarYearReturn"] is None
    spec["yearEndDates"] = ["2020-12-23"]
    assert evaluate(spec)["candidates"][0]["fit"]["metrics"]["meanCalendarYearReturn"] is not None


@pytest.mark.parametrize("alias", ["INDEX", "index ", " Index", "ＩＮＤＥＸ"])
def test_family_alias_cannot_escape_count_capital_or_margin_limits(alias):
    spec = fixture()
    spec["members"]["c"]["family"] = alias
    spec["mandate"].update(maxFamilyShareBps=9000, maxFamilyMarginShareBps=9000, maxMembersPerFamily=1)
    got = evaluate(spec)
    row = next(r for r in got["candidates"] if r["id"] == "ac")
    assert row["concentration"]["familyMemberCounts"] == {"index": 2}
    assert {"family_member_count", "family_capital_share", "fit.family_margin_share"} <= set(row["reasons"])
    assert got["sourceInput"] == spec
    spec["members"]["a"]["family"] = "modified"
    assert got["sourceInput"]["members"]["a"]["family"] == "index"


def test_recompute_from_saved_input_matches_entire_receipt():
    got = evaluate(fixture())
    saved = json.loads(json.dumps(got))
    assert evaluate(saved["sourceInput"]) == saved


def test_undefined_weighted_pair_correlation_fails_closed_except_for_single_member():
    spec = fixture()
    for session in spec["sessions"]:
        session["members"]["a"]["netPnl"] = 8
    got = evaluate(spec)
    assert got["status"] == "unsupported" and not got["ranking"] and got["selected"] is None
    assert all("fit.correlation" in r["reasons"][0] for r in got["candidates"])
    spec["candidates"].append(dict(id="single", contracts={"a": 1}))
    assert evaluate(spec)["ranking"] == ["single"]
    spec["mandate"]["weights"] = dict(growth=1, drawdown=1, smoothness=1, correlation=0, familyConcentration=1)
    assert evaluate(spec)["candidates"][0]["status"] == "feasible"


def test_control_beats_shortlist_on_customer_growth_objective():
    spec = fixture()
    spec["mandate"]["weights"] = dict(growth=1, drawdown=0, smoothness=0, correlation=0, familyConcentration=0)
    got = evaluate(spec)
    assert got["coverage"]["controlAdded"] and got["control"]["status"] == "feasible"
    winner = next(r for r in got["candidates"] if r["id"] == got["selected"])
    assert winner["contracts"] == got["control"]["contracts"]
    assert got["comparison"]["fit"]["cagr"] == 0
