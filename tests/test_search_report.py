"""Verify that the optimized report uses the selected positions for every settlement."""
import json
from pathlib import Path

import pytest

from lab.performance.inputs import load_config
from lab.sizing_search import evaluate


EXAMPLE = Path(__file__).resolve().parents[1] / "examples/performance/sizing-search.json"


def build(folder, spec, **extras):
    (folder / "input.json").write_text(json.dumps(spec))
    cfg = {"id": "test", "name": "Sizing study", "sizingSearchFile": "input.json", "periodsPerYear": 252}
    config = folder / "report.json"
    config.write_text(json.dumps({"series": [dict(cfg, **extras)]}))
    return load_config(config)["series"][0]


def test_generated_history_uses_winning_quantities(tmp_path):
    spec = json.loads(EXAMPLE.read_bytes())
    result = evaluate(spec)
    chosen = result["selected"]["contracts"]
    row = build(tmp_path, spec)
    assert row["evidence"]["sizingSearch"]["selected"]["contracts"] == chosen
    cash = spec["openingPool"]
    assert row["equity"][0] == cash / 100
    for i, session in enumerate(spec["sessions"]):
        cash += sum(q * session["members"][k]["netPnl"] for k, q in chosen.items())
        assert row["equity"][i+1] == cash / 100
        assert row["allocation"]["observations"][i]["grossContracts"] == sum(
            abs(session["members"][k]["position"] * q) for k, q in chosen.items())
    utilization = [m / e for m, e in zip(row["diagnostics"][0]["values"], row["equity"][1:], strict=True)]
    assert max(utilization) == pytest.approx(result["selected"]["peakUtilization"])
    assert sum(utilization)/len(utilization) == pytest.approx(result["selected"]["meanUtilization"])
    with pytest.raises(ValueError, match="unknown fields"):
        build(tmp_path, spec, equity=[100, 120])
    spec["openingPool"] = 1
    with pytest.raises(ValueError, match="sizing search"):
        build(tmp_path, spec)


def test_holdout_requires_frozen_settings_and_later_dates(tmp_path):
    from copy import deepcopy
    from datetime import date, timedelta
    spec = json.loads(EXAMPLE.read_bytes())
    path = tmp_path / "later.json"
    path.write_text(json.dumps(spec))
    with pytest.raises(ValueError, match="after the sizing decision"):
        build(tmp_path, spec, sizingHoldoutFile=path.name)
    later = deepcopy(spec)
    later.pop("openingDate", None)
    shift = lambda d: (date.fromisoformat(d) + timedelta(days=8)).isoformat()
    later["sessionDates"] = [shift(d) for d in later["sessionDates"]]
    later["asOf"] = shift(later["asOf"])
    for s in later["sessions"]:
        s["date"] = shift(s["date"])
        for m in s["members"].values():
            m["marginFrom"] = shift(m["marginFrom"])
            m["marginTo"] = shift(m["marginTo"])
    path.write_text(json.dumps(later))
    report = build(tmp_path, spec, sizingHoldoutFile=path.name)
    assert report["evidence"]["sizingSearch"]["holdout"]["window"] == [later["sessionDates"][0], later["sessionDates"][-1]]
    later["maxRiskBps"] += 1
    path.write_text(json.dumps(later))
    with pytest.raises(ValueError, match="preserve"):
        build(tmp_path, spec, sizingHoldoutFile=path.name)


def test_import_rejects_backdated_or_false_holdout(tmp_path):
    from copy import deepcopy
    from lab.performance.inputs import validate_bundle
    spec = json.loads(EXAMPLE.read_bytes())
    row = build(tmp_path, spec)
    info = row["evidence"]["sizingSearch"]
    info["holdout"] = dict(info["selected"], reasons=[], status="feasible", window=info["window"])
    with pytest.raises(ValueError, match="holdout reuses"):
        validate_bundle({"version":1, "title":"Study", "series":[row]})
    later = deepcopy(spec)
    later.pop("openingDate", None)
    later["sessionDates"] = ["2021-01-11", "2021-01-12"]
    later["asOf"] = later["sessionDates"][-1]
    for session, day in zip(later["sessions"], later["sessionDates"], strict=True):
        session["date"] = day
    later["sessions"][-1]["members"]["a"]["netPnl"] = -200
    target=tmp_path/"later.json"
    target.write_text(json.dumps(later))
    failed=build(tmp_path, spec, sizingHoldoutFile=target.name)
    result=failed["evidence"]["sizingSearch"]["holdout"]
    assert result["status"] == "blocked"
    result.update(status="feasible", reasons=[])
    with pytest.raises(ValueError, match="holdout exceeds"):
        validate_bundle({"version":1, "title":"Study", "series":[failed]})
    for s in later["sessions"]:
        s["members"]["a"]["netPnl"] = -2000
    target.write_text(json.dumps(later))
    exhausted=build(tmp_path, spec, sizingHoldoutFile=target.name)
    assert len(exhausted["equity"]) == 2
    assert validate_bundle({"version":1, "title":"Study", "series":[exhausted]})["series"][0] == exhausted
    later["openingDate"]="2020-01-01"
    target.write_text(json.dumps(later))
    with pytest.raises(ValueError, match="predates"):
        build(tmp_path, spec, sizingHoldoutFile=target.name)


def later_window(spec):
    from copy import deepcopy
    later = deepcopy(spec)
    later["sessionDates"] = ["2021-01-11", "2021-01-12"]
    later["asOf"] = later["sessionDates"][-1]
    for session, day in zip(later["sessions"], later["sessionDates"], strict=True):
        session["date"] = day
    return later


@pytest.mark.parametrize("reverse", [False, True])
def test_holdout_compares_effective_policy_in_both_directions(tmp_path, reverse):
    spec = json.loads(EXAMPLE.read_bytes())
    later = later_window(spec)
    for source in (spec, later):
        for key in ("objective", "riskBasis", "maxRiskBps", "maxWeightDriftBps", "maxDrawdownBps", "utilizationCapBps"):
            source.pop(key, None)
        source["marginScenarios"] = [
            {"id": "stress", "capBps": 9000, "multiplierBps": 13000},
            {"id": "base", "capBps": 4000, "multiplierBps": 10000}]
    explicit = spec if reverse else later
    explicit.update(equalityBasis="equal_weight", commonCashReserve=0, riskBasis="portfolio_daily_sigma",
                    objective="maximize_assigned_equity",
                    maxWeightDriftBps=0, maxDrawdownBps=3000, utilizationCapBps=8000,
                    maxGrossDepositsCents=40_000_000)
    explicit["marginScenarios"][0]["capBps"] = 8000
    explicit["marginScenarios"].reverse()
    path = tmp_path / "later.json"
    path.write_text(json.dumps(later))
    row = build(tmp_path, spec, sizingHoldoutFile=path.name)
    assert row["evidence"]["sizingSearch"]["holdout"]["status"] == "feasible"


@pytest.mark.parametrize("change", ["stepDate", "riskAsOf", "equityPerContract", "contractSetSource",
                                    "drawdownCap", "depositCap", "scenarioCap", "reserve", "sigmaBasis"])
def test_holdout_rejects_revised_assumptions_and_effective_limits(tmp_path, change):
    spec = json.loads(EXAMPLE.read_bytes())
    later = later_window(spec)
    if change == "stepDate":
        later["stepDate"] = "2021-01-01"
    elif change == "riskAsOf":
        later["members"]["a"]["riskAsOf"] = "2020-12-30"
    elif change == "equityPerContract":
        later["members"]["a"]["equityPerContract"] += 1
    elif change == "contractSetSource":
        later["members"]["a"]["contractSetSource"] = "Different synthetic source"
    elif change == "drawdownCap":
        later["maxDrawdownBps"] -= 1
    elif change == "depositCap":
        later["maxGrossDepositsCents"] = 5000
    elif change == "scenarioCap":
        later["marginScenarios"][0]["capBps"] -= 1
    elif change == "reserve":
        later["commonCashReserve"] = 1
    else:
        later["riskBasis"] = "portfolio_daily_sigma"
    path = tmp_path / "later.json"
    path.write_text(json.dumps(later))
    with pytest.raises(ValueError, match="preserve"):
        build(tmp_path, spec, sizingHoldoutFile=path.name)


@pytest.mark.parametrize("change", ["cap", "missing_cap", "shares", "rounding", "budget", "missing_budget",
                                    "deployed", "residual", "drift", "missing_snapshot"])
def test_import_reconciles_funded_cash_and_shares_at_every_mark(tmp_path, change):
    from lab.performance.inputs import validate_bundle
    spec = json.loads(EXAMPLE.read_bytes())
    spec.update(openingPool=1001, maxGrossDepositsCents=1001)
    # A serialized bundle gives each dated snapshot an independent member object.
    row = json.loads(json.dumps(build(tmp_path, spec)))
    info = row["evidence"]["sizingSearch"]
    selected = info["selected"]
    if change == "cap":
        info["maxGrossDepositsCents"] -= 1
    elif change == "missing_cap":
        del info["maxGrossDepositsCents"]
    elif change == "shares":
        selected["basisShares"] = {"a": .51, "b": .49}
    elif change == "rounding":
        for key in ("allowanceByMember", "idleEquityByMember"):
            selected[key]["a"] -= .01
            selected[key]["b"] += .01
    elif change in ("budget", "missing_budget"):
        member = row["allocation"]["snapshots"][1]["members"][0]
        if change == "budget":
            member["sizingBudget"] -= .01
        else:
            del member["sizingBudget"]
    elif change == "missing_snapshot":
        row["allocation"]["snapshots"].pop(1)
    elif change == "deployed":
        selected["equityUtilization"] -= .01
    elif change == "drift":
        info["maxWeightDriftBps"] = 0
    else:
        selected["residualEquityUsd"] += .01
    with pytest.raises(ValueError, match="sizingSearch"):
        validate_bundle({"version": 1, "title": "Study", "series": [row]})


@pytest.mark.parametrize("key,value", [("utilizationCapBps", 8001), ("utilizationCapBps", 0),
                                        ("utilizationCapBps", 7999.5), ("scenario", 8001)])
def test_import_rejects_invalid_effective_margin_cap(tmp_path, key, value):
    from lab.performance.inputs import validate_bundle
    spec = json.loads(EXAMPLE.read_bytes())
    spec["marginScenarios"][0]["capBps"] = 9000
    row = build(tmp_path, spec)
    info = row["evidence"]["sizingSearch"]
    assert info["marginScenarios"][0]["capBps"] == 8000
    if key == "scenario":
        info["marginScenarios"][0]["capBps"] = value
    else:
        info[key] = value
    with pytest.raises(ValueError, match="invalid effective"):
        validate_bundle({"version": 1, "title": "Study", "series": [row]})


def test_policy_check_preserves_effective_limits_and_funding_source(tmp_path):
    from lab.performance.portfolio_policy import assess
    spec = json.loads(EXAMPLE.read_bytes())
    spec["maxGrossDepositsCents"] = spec["openingPool"]
    row = build(tmp_path, spec)
    policy = assess(row)
    assert policy["drawdown"]["limit"] == spec["maxDrawdownBps"] / 10000
    assert policy["margin"]["limit"] == spec["utilizationCapBps"] / 10000
    assert policy["deposits"]["limit"] == policy["deposits"]["value"] == spec["openingPool"] / 100
    assert policy["status"] == policy["deposits"]["status"] == "unverified"
