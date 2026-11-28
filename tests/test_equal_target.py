import copy
import json
from pathlib import Path

import pytest

from lab.equal_target import evaluate


def example():
    path = Path(__file__).resolve().parents[1] / "examples/performance/equal-target.json"
    return json.loads(path.read_text())


def test_unequal_steps_shared_pool_and_integer_residual():
    result = evaluate(example())
    assert result["status"] == "feasible"
    winner = result["selected"]
    rows = winner["members"]
    assert [r["configuredContracts"] for r in rows] == [2, 1]
    assert [r["achievedWeight"] for r in rows] == [0.6, 0.4]
    assert [r["targetWeight"] for r in rows] == [0.5, 0.5]
    assert [r["unusedMemberBudget"] for r in rows] == [0, 200]
    assert winner["peakMargin"] == 250  # Separate peaks are 200 and 250.
    assert winner["maxDrawdown"] == 90
    assert winner["peakUtilization"] == pytest.approx(250 / 910)
    assert winner["poolRequired"] == 805  # 250 / 35% + 90 loss, rounded up.
    assert winner["peakMarginDate"] == "2021-01-05"
    assert result["openingPool"] == 1000
    assert [r["status"] for r in result["candidates"]] == ["blocked", "feasible", "blocked"]


def test_same_mark_overlap_and_zero_quota_block():
    data = example()
    data["sessions"][1]["members"]["a"]["position"] = 1
    result = evaluate(data)
    assert result["status"] == "blocked" and result["selected"] is None
    assert "zero_contract_member" in result["candidates"][0]["reasons"]
    assert result["candidates"][1]["peakMargin"] == 450
    assert set(result["candidates"][1]["reasons"]) >= {"utilization", "pool_reserve"}


def test_target_drift_drawdown_and_candidate_scope():
    data = example()
    data.update(maxDrawdownBps=899, maxWeightDriftBps=999)
    r = evaluate(data)["candidates"][1]
    assert {"drawdown", "weight_drift"} <= set(r["reasons"])
    data.update(maxDrawdownBps=900, maxWeightDriftBps=1000)
    assert evaluate(data)["selected"]["sizingBudget"] == 1200


def test_gaps_and_hindsight_prevent_selection():
    for damage in ("missing_session", "missing_member", "late_risk"):
        data = copy.deepcopy(example())
        if damage == "missing_session":
            data["sessions"].pop()
        elif damage == "missing_member":
            del data["sessions"][0]["members"]["a"]
        else:
            data["members"]["a"]["riskAsOf"] = "2022-01-01"
        result = evaluate(data)
        assert result["status"] == "incomplete" and result["selected"] is None


def test_objective_chooses_only_between_feasible_sizes():
    data = example()
    data.update(openingPool=5000, candidateSizingBudgets=[1200, 2400],
                maxWeightDriftBps=1000)
    assert evaluate(data)["selected"]["sizingBudget"] == 2400
    data["objective"] = "minimize_weight_drift"
    assert evaluate(data)["selected"]["sizingBudget"] == 2400
    data["candidateSizingBudgets"] = [1201, 1200]
    assert evaluate(data)["selected"]["sizingBudget"] == 1200


def test_fractional_contracts_cannot_enter_ledger():
    data = example()
    data["sessions"][0]["members"]["a"]["position"] = 0.5
    with pytest.raises(ValueError, match="position"):
        evaluate(data)


def test_explicit_over_target_exception_source_order_and_maximum():
    data = example()
    data.update(candidateSizingBudgets=[1200], openingPool=10000, objective="fixed_policy",
                maxWeightDriftBps=5000)
    data["members"]["b"].update(contractsPerOrder=2, stepIncrement=300)
    data["members"]["a"]["maxOrders"] = 1
    assert evaluate(data)["status"] == "blocked"
    data["admissionPolicy"] = "include_one_order"
    result = evaluate(data)
    a, b = result["selected"]["members"]
    assert a["configuredContracts"] == 1 and b["configuredContracts"] == 2
    assert b["step"] == 600 and b["aboveTarget"] and b["unusedMemberBudget"] == -600
    e = result["equalTarget"]
    assert e["members"] == [{"id": "a", "quantity": 1, "budget": 3},
                            {"id": "b", "quantity": 2, "budget": 12}]
    assert e["targetPerMember"] == 6 and e["asOf"] == data["asOf"]


def test_margin_dollar_peak_and_utilization_peak_can_differ():
    data = example()
    data.update(candidateSizingBudgets=[1200], openingPool=2000, maxDrawdownBps=5000)
    data["sessions"][0]["members"]["a"]["marginPerContract"] = 130
    row = evaluate(data)["selected"]
    assert row["peakMargin"] == 260 and row["peakMarginDate"] == data["sessionDates"][0]
    assert row["peakUtilizationDate"] == data["sessionDates"][1]
    assert row["peakUtilization"] == pytest.approx(250 / 1910)


def test_report_receipt_rejects_funding_as_achieved_budget_and_missing_rows():
    from lab.equal_target import check_evidence
    result = evaluate(example())
    receipt = copy.deepcopy(result["equalTarget"])
    receipt["members"].reverse()
    check_evidence(result, receipt)
    for k in ("budget", "quantity"):
        wrong = copy.deepcopy(receipt)
        wrong["members"][0][k] += 1
        with pytest.raises(ValueError, match="differ"):
            check_evidence(result, wrong)
    receipt["members"].pop()
    with pytest.raises(ValueError, match="differ"):
        check_evidence(result, receipt)
