from copy import deepcopy

import pytest

from lab.selection_funnel import DESK_STEPS, check_funnel


def step(stage, day=1):
    return dict(stage=stage, asOf=f"2021-01-{day:02}", source=f"research/{stage}.json")


def record():
    return dict(mandate=dict(asOf="2020-12-01", source="signed research mandate"),
                holdoutStart="2021-02-01", strategies=[
                    dict(strategyId="trend", decision="eligible", reason="Passed desk review",
                         steps=[step(s, i+1) for i, s in enumerate(DESK_STEPS)]),
                    dict(strategyId="carry", decision="paper_only", reason="External ledger",
                         steps=[step("import_record"), step("disposition")]),
                    dict(strategyId="duplicate", decision="excluded", reason="Data check failed",
                         steps=[step("hypothesis"), step("data_check"), step("disposition")])])


def check(f, ids=("trend", "carry")):
    return check_funnel(f, ids, selection_cutoff="2021-01-31")


def test_trace_retains_ineligible_rows_and_import_provenance():
    original = record()
    receipt = check(deepcopy(original))
    assert receipt["strategies"] == original["strategies"]
    assert receipt["importedPaperOnly"] == ["carry"]
    assert receipt["holdoutStart"] > receipt["selectionCutoff"]


@pytest.mark.parametrize("index", range(len(DESK_STEPS)))
def test_eligibility_cannot_skip_a_review_stage(index):
    f = record()
    f["strategies"][0]["steps"].pop(index)
    with pytest.raises(ValueError):
        check(f)


def test_prevents_rejected_unreviewed_future_or_untraceable_input():
    for ids in [("duplicate",), ("unknown",)]:
        with pytest.raises(ValueError):
            check(record(), ids)
    for stage, field, value in [(0, "source", ""), (2, "asOf", "2021-02-01"),
                                (3, "asOf", "2021-01-01")]:
        f = record()
        f["strategies"][0]["steps"][stage][field] = value
        with pytest.raises(ValueError):
            check(f)
    f = record()
    f["holdoutStart"] = "2021-01-31"
    with pytest.raises(ValueError):
        check(f)


def test_an_eligible_strategy_cannot_silently_disappear():
    f = record()
    with pytest.raises(ValueError, match="omissionReason"):
        check(f, ("trend",))
    f["strategies"][1]["omissionReason"] = "Mandate covers desk-tested records only"
    receipt = check(f, ("trend",))
    assert receipt["omittedFromSelection"] == {"carry": f["strategies"][1]["omissionReason"]}
