"""The public walkthrough must stay in sync with the selector's actual interface."""
from pathlib import Path
from runpy import run_path

from lab.portfolio_selection import evaluate


def test_example_checks_both_equity_strategies_as_one_family():
    root = Path(__file__).resolve().parents[1]
    spec = run_path(str(root / "examples/performance/make_selection_example.py"))["example"]()
    result = evaluate(spec)
    assert result["status"] == "selected"
    assert result["coverage"] == {"method": "exhaustive", "tested": 80, "domainSize": 80}
    assert result["control"]["status"] == "blocked"
    winner = next(r for r in result["candidates"] if r["id"] == result["selected"])
    assert len({"index_carry", "index_breakout"}.intersection(winner["contracts"])) <= 1
    assert len(result["funnel"]["strategies"]) == 4


def test_portfolio_limits_allow_offsetting_members_and_block_shared_index_exposure():
    from lab.selection_funnel import DESK_STEPS

    dates = ["2020-07-01", "2020-07-02", "2020-07-03", "2020-07-06"]
    keys = [f"index_signal_{i}" for i in range(7)] + ["rates"]
    members = {k: dict(family="indices" if k != "rates" else "rates", equityPerContract=1000,
                       allowedContracts=[1], asOf="2020-06-30", source="invented contract")
               for k in keys}
    # One index unit alone loses 19% of the opening account in a single session.
    # In the cross-market alternative the rates leg absorbs that loss at the same mark.
    sessions = [dict(date=day, members={k: dict(netPnl=values[i], margin=30, regulatoryMargin=20, cost=1)
                                       for k in keys
                                       for values in [[2000, -1900, 100, 100] if k != "rates"
                                                      else [-1750, 1950, 100, 100]]})
                for i, day in enumerate(dates)]
    candidates = [dict(id="seven-names-one-market", contracts=dict.fromkeys(keys[:-1], 1)),
                  dict(id="cross-market", contracts={keys[0]: 1, "rates": 1})]
    spec = dict(evidenceKind="synthetic", openingPool=10000, asOf=dates[-1], holdoutStart="2020-07-07",
                ledgerSource="synthetic settlements", membershipSource="study roster", costSource="synthetic fees",
                marginBasis="dated_gross_schedule", marginSource="synthetic schedule", regulatorySource="fixture",
                members=members, sessions=sessions, replayDates=dates, fitDates=dates[1:], candidates=candidates,
                controlMembers=[keys[0], "rates"], mandate=dict(maxFamilyShareBps=6500, maxMemberShareBps=6500,
                                                              commonCashReserve=0),
                funnel=dict(mandate=dict(asOf="2020-06-30", source="example mandate"),
                            holdoutStart="2020-07-07",
                            strategies=[dict(strategyId=k, decision="eligible", reason="Synthetic eligible strategy",
                                             steps=[dict(stage=stage, asOf="2020-06-30", source=f"example/{k}/{stage}")
                                                    for stage in DESK_STEPS]) for k in keys]))
    result = evaluate(spec)
    rows = {r["id"]: r for r in result["candidates"]}
    assert result["selected"] == "cross-market"
    assert rows["cross-market"]["fit"]["metrics"]["maxDrawdownFraction"] == 0
    assert rows["seven-names-one-market"]["concentration"]["familyMemberCounts"]["indices"] == 7
    assert "family_capital_share" in rows["seven-names-one-market"]["reasons"]
