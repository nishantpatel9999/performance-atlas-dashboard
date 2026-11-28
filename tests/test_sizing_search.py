import json
from pathlib import Path

import pytest

from lab import sizing_search as search


def problem():
    path = Path(__file__).resolve().parents[1] / "examples/performance/sizing-search.json"
    return dict(json.loads(path.read_text()), equalityBasis="equal_equity")


def test_winner_replays_with_matched_equity_regulatory_floor_and_named_scenario():
    s = problem()
    s["sessions"][0]["members"]["a"]["regulatoryMarginPerContract"] = 140
    r = search.evaluate(s)
    w = r["selected"]
    assert r["status"] == "optimal" and r["search"]["evaluated"] == r["search"]["total"] == 9
    assert w == search.replay(s, {"a": 2, "b": 1})
    assert w["meanUtilization"] == pytest.approx((280 / 1000 + 250 / 910) / 2)
    assert w["peakUtilization"] == 0.28 and w["stressPoolFloor"] == 779
    assert w["scenarioPeakUtilization"] == {"higher-margin": 0.35}
    assert w["assignedEquityByMember"] == {"a": 400, "b": 400}
    assert w["assignedEquity"] == 800 and w["residualEquity"] == 200
    assert w["basisShares"] == {"a": 0.5, "b": 0.5}
    assert w["risk"] == 40 and w["maxDrawdownFraction"] == 0.09
    assert r["baseline"]["status"] == "blocked" and "weight_drift" in r["baseline"]["reasons"]
    assert search.replay_history(s, w["contracts"]) == [
        {"date": "2021-01-04", "equity": 1000, "margin": 280},
        {"date": "2021-01-05", "equity": 910, "margin": 250}]


@pytest.mark.parametrize("basis,expected", [
    ("capital_step", {"a": 0.5, "b": 0.5}),
    ("standalone_sigma", {"a": 0.5, "b": 0.5}),
    ("standalone_drawdown", {"a": 2/3, "b": 1/3}),
])
def test_standalone_bases(basis, expected):
    s = problem()
    s["equalityBasis"] = basis
    assert search.replay(s, {"a": 2, "b": 1})["basisShares"] == expected


def test_portfolio_sigma_uses_concurrent_pnl_and_boundary():
    s = problem()
    for obs, value in zip(s["sessions"], [30, -30]):
        obs["members"]["a"]["netPnl"] = value
        obs["members"]["b"]["netPnl"] = -value
    q = {"a": 2, "b": 1}
    s.update(riskBasis="portfolio_daily_sigma", maxRiskBps=300)
    assert search.replay(s, q)["risk"] == 30 and search.replay(s, q)["status"] == "feasible"
    s["maxRiskBps"] -= 1
    assert "total_risk" in search.replay(s, q)["reasons"]


def test_modes_scope_and_limits():
    s = problem()
    s["maxEvaluations"] = 1
    assert search.evaluate(s)["status"] == "bounded_no_feasible"
    s["maxWeightDriftBps"] = 5000
    assert search.evaluate(s)["status"] == "bounded_feasible"
    s["maxEvaluations"] = 9
    s["maxRiskBps"] = 0
    assert search.evaluate(s)["status"] == "no_feasible"
    s["marginScenarios"][0]["capBps"] = 1
    row = search.replay(s, {"a": 2, "b": 1})
    assert set(row["reasons"]) == {"total_risk", "scenario:higher-margin"}
    assert "assigned_equity" in search.replay(s, {"a": 2, "b": 2})["reasons"]


def test_account_margins_are_vector_specific_and_regulatory_floor_still_applies():
    s = problem()
    s["marginBasis"] = "candidate_account"
    q = s["baselineContracts"]
    s["accountMargins"] = [{"contracts": q, "source": "Synthetic exact book",
                            "marks": [{"date": d, "margin": m}
                                      for d, m in zip(s["sessionDates"], [40, 90])]}]
    history = search.replay_history(s, q)
    assert [r["margin"] for r in history] == [80, 90]
    assert search.replay(s, {"a": 2, "b": 1})["status"] == "unsupported"
    assert search.evaluate(s)["status"] == "unsupported"
    assert search.evaluate(s)["selected"] is None


@pytest.mark.parametrize("damage", ["late", "unfunded", "missing_session", "nonlinear", "zero",
                                     "same_day", "contribution", "missing_regulatory"])
def test_unsupported_evidence_never_selects(damage):
    s = problem()
    if damage == "late":
        s["members"]["a"]["equityAsOf"] = s["asOf"]
    if damage == "unfunded":
        del s["members"]["a"]["equityPerContract"]
    if damage == "missing_session":
        s["sessions"].pop()
    if damage == "nonlinear":
        s["sessions"][0]["members"]["a"]["offset"] = -1
    if damage == "zero":
        s["equalityBasis"] = "standalone_sigma"
        s["members"]["a"]["sigma"] = 0
    if damage == "same_day":
        s["stepDate"] = s["sessionDates"][0]
    if damage == "contribution":
        s["equalityBasis"] = "portfolio_risk_contribution"
    if damage == "missing_regulatory":
        del s["sessions"][0]["members"]["a"]["regulatoryMarginPerContract"]
    r = search.evaluate(s)
    assert r["status"] == "unsupported" and r["selected"] is None and r["reason"]


def test_whole_contract_domain_and_replay_reject_invalid_vector():
    s = problem()
    s["members"]["a"]["contractsPerOrder"] = 2
    with pytest.raises(ValueError, match="allowedContracts"):
        search.evaluate(s)
    with pytest.raises(ValueError, match="contracts"):
        search.replay(problem(), {"a": True, "b": 1})


@pytest.mark.parametrize("basis", ["portfolio_volatility_contribution", "portfolio_drawdown_contribution"])
def test_signed_portfolio_contributions_and_identified_interval(basis):
    s = problem()
    q = {"a": 1, "b": 1}
    s["equalityBasis"] = basis
    for session, pnl in zip(s["sessions"], [[40, -10], [-40, 10]]):
        for key, value in zip(q, pnl):
            session["members"][key]["netPnl"] = value
    row = search.replay(s, q)
    assert row["basisShares"] == pytest.approx({"a": 4/3, "b": -1/3})
    assert row["drawdownPeakDate"] == s["sessionDates"][0]
    assert row["drawdownTroughDate"] == s["sessionDates"][1]
    assert row["maxDrawdown"] == 30 and row["reasons"] == ["weight_drift"]
    for session in s["sessions"]:
        for obs in session["members"].values():
            obs["netPnl"] = 0
    row = search.replay(s, q)
    assert row["basisShares"] is None and row["reasons"] == ["undefined_basis"]


def test_drawdown_from_opening_and_exact_ties_choose_first_trough_and_high():
    import copy
    s = problem()
    s.update(equalityBasis="portfolio_drawdown_contribution", openingDate="2021-01-01",
             asOf="2021-01-08")
    dates = [f"2021-01-{d:02d}" for d in range(4, 9)]
    s["sessionDates"] = dates
    template = s["sessions"][0]
    s["sessions"] = []
    for d, pnl in zip(dates, [[0, 0], [-20, 0], [0, 20], [0, -20], [0, 0]]):
        session = copy.deepcopy(template)
        session["date"] = d
        for key, value in zip(["a", "b"], pnl):
            session["members"][key]["netPnl"] = value
        s["sessions"].append(session)
    row = search.replay(s, {"a": 1, "b": 1})
    assert (row["drawdownPeakDate"], row["drawdownTroughDate"]) == ("2021-01-01", dates[1])
    assert row["basisShares"] == {"a": 1.0, "b": 0.0}


def test_mean_ranks_sustained_use_above_an_isolated_higher_peak():
    import copy
    s = problem()
    s.update(equalityBasis="capital_step", maxWeightDriftBps=10000, openingPool=2000,
             maxDrawdownBps=0, asOf="2021-01-08")
    s["sessionDates"] = [f"2021-01-{i:02d}" for i in range(4, 9)]
    template = s["sessions"][0]
    s["sessions"] = []
    for index, date in enumerate(s["sessionDates"]):
        session = copy.deepcopy(template)
        session["date"] = date
        for k, rate in (("a", 100), ("b", 200)):
            session["members"][k].update(position=int(k == "a" or index == 0), marginPerContract=rate)
        s["sessions"].append(session)
    for key in s["members"]:
        s["members"][key].update(allowedContracts=[1, 2], equityPerContract=600)
    w = search.evaluate(s)["selected"]
    rival = search.replay(s, {"a": 1, "b": 2})
    assert w["contracts"] == {"a": 2, "b": 1}
    assert w["meanUtilization"] > rival["meanUtilization"] and w["peakUtilization"] < rival["peakUtilization"]


def test_bounded_baseline_competes_once_and_domain_input_order_is_irrelevant():
    s = problem()
    s["maxEvaluations"] = 2
    s["baselineContracts"] = {"a": 2, "b": 1}
    r = search.evaluate(s)
    assert r["baseline"] == r["selected"] and r["status"] == "bounded_feasible"
    assert [trial["contracts"] for trial in r["trials"]] == [{"a": 2, "b": 1}, {"a": 1, "b": 1}]
    s["members"]["a"]["allowedContracts"].reverse()
    assert search.evaluate(s)["trials"] == r["trials"]
    s["maxEvaluations"] = 1
    r = search.evaluate(s)
    assert r["search"]["evaluated"] == 1 and r["selected"] == r["baseline"]
    s["maxEvaluations"] = 9
    r = search.evaluate(s)
    assert len({tuple(t["contracts"].values()) for t in r["trials"]}) == 9


def test_declared_cash_caps_all_bases_and_portfolio_risk_attribution_is_observation_based():
    s = problem()
    s.update(equalityBasis="portfolio_volatility_contribution")
    s["members"]["a"]["equityPerContract"] = 1000
    row = search.replay(s, {"a": 1, "b": 1})
    assert row["basisShares"] == {"a": 1.0, "b": 0.0}
    assert "assigned_equity" in row["reasons"]


def test_insolvency_has_no_finite_utilization_winner():
    s = problem()
    s["sessions"][0]["members"]["a"]["netPnl"] = -1000
    r = search.evaluate(s)
    assert r["status"] == "no_feasible"
    assert all(t["meanUtilization"] is None and "nonpositive_equity" in t["reasons"]
               for t in r["trials"])


def test_exact_ranking_distinguishes_float_ties():
    s = problem()
    s.update(equalityBasis="standalone_drawdown", openingPool=2000, maxWeightDriftBps=10000)
    s.pop("baselineContracts")
    s["members"]["a"]["allowedContracts"] = [1, 2]
    s["members"]["b"]["allowedContracts"] = [1]
    for session in s["sessions"]:
        a, b = session["members"].values()
        a.update(position=0, netPnl=-1, marginPerContract=1, regulatoryMarginPerContract=1)
        b.update(position=1, netPnl=10**24, marginPerContract=100)
    r = search.evaluate(s)
    assert r["trials"][0]["meanUtilization"] == r["trials"][1]["meanUtilization"]
    assert r["selected"]["contracts"] == {"a": 2, "b": 1}


def test_sourced_equity_efficiency_objective_can_select_a_different_book():
    s = problem()
    s.update(equalityBasis="standalone_sigma", openingPool=1050, maxDrawdownBps=5000,
             utilizationCapBps=10000, maxWeightDriftBps=5000, marginScenarios=[])
    s["members"]["a"].update(equityPerContract=220, allowedContracts=[1, 2, 3])
    s["members"]["b"].update(equityPerContract=350, allowedContracts=[1, 2])
    for session in s["sessions"]:
        session["members"]["a"].update(position=1, marginPerContract=20, regulatoryMarginPerContract=10,
                                        netPnl=0)
        session["members"]["b"].update(position=1, marginPerContract=120, netPnl=0)
    # a3,b1 uses 1010 of 1050 cents. a1,b2 uses more daily collateral.
    mean_result = search.evaluate(s)
    assert mean_result["selected"]["contracts"] == {"a": 1, "b": 2}
    s["objective"] = "maximize_assigned_equity"
    r = search.evaluate(s)
    winner = r["selected"]
    assert r["status"] == "optimal"
    assert winner["contracts"] == {"a": 3, "b": 1}
    assert winner["objective"] == s["objective"]
    assert winner["equityUtilization"] == pytest.approx(1010 / 1050)
    assert winner["equityUtilization"] > r["baseline"]["equityUtilization"]
    assert winner["meanUtilization"] < mean_result["selected"]["meanUtilization"]
    assert winner == search.replay(s, winner["contracts"])
    assert all(t["equityUtilization"] is not None for t in r["trials"])
    for m in s["members"].values():
        for k in ["equityPerContract", "equityAsOf", "equitySource"]:
            del m[k]
    assert search.evaluate(s)["status"] == "unsupported"


def test_equal_funded_equity_prefers_lower_peak_after_drift_tie():
    s = problem()
    s.update(equalityBasis="equal_equity", objective="maximize_assigned_equity",
             openingPool=1000, maxWeightDriftBps=5000, maxDrawdownBps=5000)
    for member in s["members"].values():
        member.update(allowedContracts=[1, 2], equityPerContract=300)
    for row in s["sessions"]:
        for key, obs in row["members"].items():
            obs.update(netPnl=0, position=1, marginPerContract=60 if key == "a" else 80,
                       regulatoryMarginPerContract=10)
    assert search.evaluate(s)["selected"]["contracts"] == {"a": 2, "b": 1}
    for row in s["sessions"]:
        row["members"]["a"]["marginPerContract"] = 80
    assert search.evaluate(s)["selected"]["contracts"] == {"a": 1, "b": 2}


def test_default_equal_capital_funds_sleeves_keeps_idle_cash_and_returns_unequal_sizes():
    path = Path(__file__).resolve().parents[1] / "examples/performance/sizing-search.json"
    s = json.loads(path.read_text())
    assert "equalityBasis" not in s
    s.update(openingPool=1002, commonCashReserve=101, objective="maximize_assigned_equity")
    r = search.evaluate(s)
    assert r["equalityBasis"] == "equal_capital"
    w = r["selected"]
    assert w["contracts"] == {"a": 2, "b": 1}
    assert w["allowanceByMember"] == {"a": 451, "b": 450} and w["totalAllowance"] == 901
    assert w["idleEquityByMember"] == {"a": 51, "b": 50} and w["commonCashReserve"] == 101
    assert w["deployedEquityByMember"] == {"a": 400, "b": 400} and w["residualEquity"] == 202
    assert w["basisShares"] == pytest.approx({"a": 451 / 901, "b": 450 / 901})
    assert w["equityUtilization"] == pytest.approx(800 / 1002)
    base = r["baseline"]
    assert base["deployedEquityShares"] == pytest.approx({"a": 1/3, "b": 2/3})
    assert base["basisShares"] == w["basisShares"] and base["status"] == "feasible"
    s.update(equalityBasis="equal_weight", maxWeightDriftBps=10000)
    assert search.evaluate(s)["equalityBasis"] == "equal_capital"
    row = search.replay(s, {"a": 3, "b": 1})
    assert "sleeve_allowance" in row["reasons"]
    s["equalityBasis"] = "equal_equity"
    assert search.replay(s, {"a": 1, "b": 1})["basisShares"] == base["deployedEquityShares"]


def test_fixed_pool_firm_deposit_cap_exact_with_gains_and_one_cent_over():
    from lab import capital
    s = problem()
    s.update(openingPool=30_000_000, utilizationCapBps=10000, maxDrawdownBps=10000)
    s["sessions"][0]["members"]["a"]["netPnl"] = 10_000_000
    r = search.evaluate(s)
    assert r["status"] == "optimal" and r["selected"]["endingEquity"] > 30_000_000
    assert r["grossExternalDeposits"] == 30_000_000
    assert r["firmPolicy"] == capital.firm_policy()
    assert r["limits"]["maxDrawdownBps"] == 2000 and r["limits"]["utilizationCapBps"] == 7500
    assert r["requestedLimits"]["maxDrawdownBps"] == 10000
    s["openingPool"] += 1
    r = search.evaluate(s)
    assert r["status"] == "no_feasible" and r["selected"] is None
    assert all("gross_deposits" in t["reasons"] for t in r["trials"])
    s.update(openingPool=5000, maxGrossDepositsCents=4999)
    assert search.evaluate(s)["status"] == "no_feasible"


def test_exact_drawdown_and_margin_boundaries_and_omitted_controls():
    s = problem()
    del s["maxDrawdownBps"], s["utilizationCapBps"]
    s.update(openingPool=10000, marginScenarios=[], maxWeightDriftBps=10000)
    q = s["baselineContracts"]
    obs = s["sessions"][0]["members"]["a"]
    obs.update(marginPerContract=7500, netPnl=0)
    s["sessions"][1]["members"]["a"]["netPnl"] = -2000
    r = search.evaluate(s)
    assert r["requestedLimits"]["maxDrawdownBps"] is None
    assert r["limits"]["maxDrawdownBps"] == 2000 and r["limits"]["utilizationCapBps"] == 7500
    row = search.replay(s, q)
    assert row["peakUtilization"] == .75 and row["maxDrawdownFraction"] == .20
    assert set(row["reasons"]) == {"pool_reserve"}
    obs["marginPerContract"] += 1
    s["sessions"][1]["members"]["a"]["netPnl"] -= 1
    assert {"drawdown", "utilization", "opening_pool_utilization"} <= set(search.replay(s, q)["reasons"])
    s.update(maxDrawdownBps=1900, utilizationCapBps=7000)
    assert search.evaluate(s)["limits"]["utilizationCapBps"] == 7000


def test_legacy_fixed_policy_is_versioned_subject_to_shared_firm_gates():
    from lab import equal_target, capital
    p = Path(__file__).resolve().parents[1] / "examples/performance/equal-target.json"
    s = json.loads(p.read_text())
    del s["utilizationCapBps"], s["maxDrawdownBps"]
    s.update(openingPool=30_000_000, candidateSizingBudgets=[1200], objective="fixed_policy")
    s["sessions"][0]["members"]["a"]["netPnl"] = 100000
    r = equal_target.evaluate(s)
    assert r["status"] == "feasible" and r["selected"]["endingEquity"] > 30_000_000
    assert r["schema"] == "atlas-equal-target-v2" and r["equalityBasis"] == "capital_step"
    assert r["firmPolicy"] == capital.firm_policy()
    assert r["constraints"]["utilizationCapBps"] == 7500
    assert r["constraints"]["maxDrawdownBps"] == 2000
    assert equal_target.check_evidence(r, r["equalTarget"])["scope"] == "construction_only"
    s.update(openingPool=30_000_001, utilizationCapBps=9000, maxDrawdownBps=9999)
    r = equal_target.evaluate(s)
    assert r["selected"] is None and "gross_deposits" in r["candidates"][0]["reasons"]
    assert r["constraints"]["maxDrawdownBps"] == 2000


def test_funded_defaults_and_derived_whole_orders_require_dated_eligibility():
    s = problem()
    for k in ("equalityBasis", "riskBasis", "maxRiskBps", "maxWeightDriftBps", "baselineContracts"):
        del s[k]
    s.update(openingPool=1001)
    for m in s["members"].values():
        del m["allowedContracts"]
    assert search.evaluate(s)["status"] == "unsupported"
    for m in s["members"].values():
        m["scalableUnit"] = True
    r = search.evaluate(s)
    assert r["status"] == "optimal" and r["search"]["total"] == 2
    assert r["limits"]["maxRiskBps"] is None and r["selected"]["risk"] == 45
    assert r["limits"]["maxWeightDriftBps"] == pytest.approx(5000/1001)
    assert r["search"]["domains"]["a"]["origin"] == "funded_sleeve"
    s["members"]["a"]["contractsPerOrder"] = 2
    r = search.evaluate(s)
    assert r["search"]["fixedOnly"] and r["selected"]["contracts"] == {"a": 2, "b": 1}
    s["members"]["a"]["maxOrders"] = 1
    s["members"]["a"]["equityPerContract"] = 400
    r = search.evaluate(s)
    assert r["status"] == "no_feasible" and r["search"]["total"] == 0 and r["search"]["exhaustive"]
    s["members"]["a"]["contractSetAsOf"] = s["asOf"]
    assert search.evaluate(s)["status"] == "unsupported"


def test_singleton_evidence_and_one_cent_overspend_cannot_be_waived():
    s = problem()
    s.update(equalityBasis="equal_capital", maxWeightDriftBps=10000)
    s["members"]["a"].update(allowedContracts=[1], equityPerContract=501)
    s["members"]["b"]["allowedContracts"] = [1]
    r = search.evaluate(s)
    assert r["search"]["fixedOnly"] and "sleeve_allowance" in r["baseline"]["reasons"]
    del s["members"]["a"]["contractSetSource"]
    assert search.evaluate(s)["status"] == "unsupported"


@pytest.mark.parametrize("basis", [None, "equal_weight", "equal_capital"])
def test_ordinary_equal_weight_searches_for_efficient_deployment(basis):
    spec = problem()
    spec.pop("objective")
    if basis is None:
        spec.pop("equalityBasis")
    else:
        spec["equalityBasis"] = basis
    result = search.evaluate(spec)
    assert result["objective"] == "maximize_assigned_equity"
    assert result["equalityBasis"] == "equal_capital"
    assert result["selected"]["contracts"] == {"a": 2, "b": 1}
    assert result["search"]["evaluated"] > 1
