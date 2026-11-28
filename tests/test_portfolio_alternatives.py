import pytest

from lab.portfolio_alternatives import candidate_set


def make(limit):
    return {"members": {"index": {"allowedContracts": [1, 3]}, "rates": {"allowedContracts": [2]}},
            "search": {"maxEvaluations": limit}}


def test_search_varies_membership_and_legal_quantities():
    rows, coverage = candidate_set(make(5))
    assert coverage == {"method": "exhaustive", "tested": 5, "domainSize": 5}
    assert {tuple(sorted(r["contracts"].items())) for r in rows} == {
        (("index", 1),), (("index", 3),), (("rates", 2),),
        (("index", 1), ("rates", 2)), (("index", 3), ("rates", 2))}
    for limit in range(1, 5):
        first = candidate_set(make(limit))
        assert first == candidate_set(make(limit))
        assert first[1]["method"] == "bounded"
        assert len(set(tuple(r["contracts"].items()) for r in first[0])) == limit


def test_explicit_shortlist_has_no_claim_to_domain_coverage():
    rows = [{"id": "a", "contracts": {"index": 1}}]
    assert candidate_set({"candidates": rows})[1]["domainSize"] is None
    with pytest.raises(ValueError):
        candidate_set(dict(make(1), candidates=rows))


def test_equal_capital_is_available_even_when_user_supplies_a_shortlist():
    spec = make(1)
    spec.update(openingPool=10000, controlMembers=["index", "rates"],
                mandate={"commonCashReserve": 0})
    for member in spec["members"].values():
        member["equityPerContract"] = 1000
    control = {"index": 3, "rates": 2}
    bounded, coverage = candidate_set(spec)
    assert len(bounded) == 1 and bounded[0]["contracts"] == control and coverage["controlAdded"]
    del spec["search"]
    spec["candidates"] = [{"id": "sample", "contracts": {"rates": 2}}]
    shortlist, coverage = candidate_set(spec)
    assert shortlist == [spec["candidates"][0], {"id": "equal-capital-incumbent", "contracts": control}]
    assert coverage == {"tested": 2, "domainSize": None, "method": "supplied_shortlist", "controlAdded": True}
