import json
from pathlib import Path

import pytest

from lab.performance.inputs import load_config, validate_bundle


EXAMPLES = Path(__file__).resolve().parents[1] / "examples/performance"


def sizing_bundle():
    return load_config(EXAMPLES / "sizing-report.json")


@pytest.mark.parametrize("key,value", [
    ("objective", "multiobjective"),
    ("riskBasis", "unassessed"),
    ("evidenceKind", "verified_live"),
])
def test_unrecognized_sizing_claim_is_rejected(key, value):
    bundle = sizing_bundle()
    bundle["series"][0]["evidence"]["sizingSearch"][key] = value
    with pytest.raises(ValueError, match=key):
        validate_bundle(bundle)


def test_bounded_search_cannot_claim_exhaustive_coverage():
    bundle = sizing_bundle()
    search = bundle["series"][0]["evidence"]["sizingSearch"]["search"]
    search["total"] += 1
    bundle["series"][0]["evidence"]["sizingSearch"]["status"] = "bounded_feasible"
    with pytest.raises(ValueError, match="exhaustive"):
        validate_bundle(bundle)


def bare_history():
    return {"id": "context", "name": "Reference account", "kind": "portfolio", "currency": "USD",
            "periodsPerYear": 252, "frequency": "daily", "times": [1707091200000, 1707177600000], "equity": [10, 11]}


def check_row(row):
    return validate_bundle({"version": 1, "title": "Study", "series": [row]})


@pytest.mark.parametrize("claim", [None, {}, {"schema": "atlas-portfolio-selection-v1", "status": "selected",
                                              "selected": "best"}, {"status": "live"}])
def test_incomplete_portfolio_selection_never_becomes_a_decision(claim):
    with pytest.raises(ValueError, match="portfolioSelection"):
        check_row(dict(bare_history(), evidence={"portfolioSelection": claim}))


def test_legacy_sizing_receipt_cannot_pose_as_a_new_selection():
    row = sizing_bundle()["series"][0]
    row["evidence"]["portfolioSelection"] = row["evidence"]["sizingSearch"]
    with pytest.raises(ValueError, match="portfolioSelection"):
        check_row(row)


@pytest.mark.parametrize("kind", ["sizing", "selection"])
def test_stale_firm_policy_requires_a_new_decision(tmp_path, kind):
    if kind == "selection":
        bundle = selection_bundle(tmp_path, research_input())
        receipt = bundle["series"][0]["evidence"]["portfolioSelection"]
    else:
        bundle = sizing_bundle()
        receipt = bundle["series"][0]["evidence"]["sizingSearch"]
    receipt["firmPolicy"].update(id="atlas-firm-limits-v1", utilizationCapBps=7500)
    with pytest.raises(ValueError, match="policy version or ceilings differ"):
        validate_bundle(bundle)
    assert receipt["firmPolicy"]["utilizationCapBps"] == 7500


def research_input():
    dates = ["2024-02-01", "2024-02-02", "2024-02-05", "2024-02-06"]
    from lab.selection_funnel import DESK_STEPS
    keys = ("alpha", "beta")
    streams = {"alpha": [8, -2, 6, 1], "beta": [-1, 8, -1, 9]}
    return dict(
        openingPool=1000, evidenceKind="synthetic", ledgerSource="Synthetic settlements",
        marginBasis="dated_gross_schedule", marginSource="Synthetic schedule", regulatorySource="Synthetic floor",
        membershipSource="Synthetic universe", costSource="Synthetic costs", fitDates=dates[1:], replayDates=dates,
        asOf=dates[-1], holdoutStart="2024-02-07", controlMembers=list(keys),
        funnel={"mandate": {"asOf": "2024-01-31", "source": "Synthetic mandate"}, "holdoutStart": "2024-02-07",
                "strategies": [{"strategyId": k, "decision": "eligible", "reason": "Synthetic review",
                                "steps": [{"stage": s, "asOf": "2024-01-31", "source": "Synthetic review"}
                                          for s in DESK_STEPS]} for k in keys]},
        members={k: {"family": "Rates" if k == "alpha" else "Energy", "equityPerContract": 100,
                     "allowedContracts": [1, 2] if k == "alpha" else [1], "asOf": "2024-01-31", "source": "Synthetic unit"} for k in keys},
        sessions=[{"date": day, "members": {k: {"netPnl": streams[k][i], "cost": 0, "margin": 20,
                                                "regulatoryMargin": 10} for k in keys}}
                  for i, day in enumerate(dates)],
        candidates=[{"id": "balanced", "contracts": {"alpha": 1, "beta": 1}},
                    {"id": "tilted", "contracts": {"alpha": 2, "beta": 1}}],
        mandate={"maxMemberShareBps": 6000, "maxFamilyShareBps": 6000, "commonCashReserve": 0},
    )


def selection_bundle(folder, spec, **series):
    (folder / "spec.json").write_text(json.dumps(spec))
    path = folder / "build.json"
    row = {"id": "review", "name": "Synthetic review", "periodsPerYear": 252, "portfolioSelectionFile": "spec.json"}
    path.write_text(json.dumps({"series": [dict(row, **series)]}))
    return load_config(path)


def test_selected_replay_uses_checked_contracts_and_net_cents(tmp_path):
    bundle = selection_bundle(tmp_path, research_input())
    row = bundle["series"][0]
    assert row["evidence"]["portfolioSelection"]["selected"] == "balanced"
    assert row["equity"] == [10, 10.07, 10.13, 10.18, 10.28]
    assert row["diagnostics"][0]["values"] == [0.40] * 4
    assert validate_bundle(json.loads(json.dumps(bundle))) == bundle
    from lab.performance.portfolio_policy import assess
    assert assess(row)["status"] != "verified"


@pytest.mark.parametrize("change", ["quantity", "equity", "margin", "cutoff", "coverage", "rank", "gate",
                                    "concentration", "holdout", "funnel", "fit", "false_winner"])
def test_imported_selection_rejects_inconsistent_evidence(tmp_path, change):
    row = selection_bundle(tmp_path, research_input())["series"][0]
    receipt = row["evidence"]["portfolioSelection"]
    selected = next(c for c in receipt["candidates"] if c["id"] == receipt["selected"])
    if change == "quantity":
        row["allocation"]["snapshots"][-1]["members"][0]["configuredContracts"] += 1
    elif change == "equity":
        row["equity"][1] += .01
    elif change == "margin":
        row["diagnostics"][0]["values"][1] += .01
    elif change == "cutoff":
        receipt["funnel"]["selectionCutoff"] = receipt["holdoutStart"]
    elif change == "coverage":
        receipt["coverage"].update(method="exhaustive", domainSize=1000)
    elif change == "rank":
        receipt["ranking"].append(receipt["selected"])
    elif change == "gate":
        next(iter(selected["fit"]["gates"].values()))["passed"] = False
    elif change == "concentration":
        selected["concentration"]["familyMemberCounts"]["Rates"] = 5
    elif change == "holdout":
        receipt["holdoutStart"] = receipt["asOf"]
    elif change == "funnel":
        receipt["funnel"]["strategies"][0]["steps"].pop()
    elif change == "fit":
        selected["fit"]["dates"][1] = receipt["holdoutStart"]
    else:
        receipt["selected"] = "tilted"
    with pytest.raises(ValueError):
        check_row(row)


def test_unselected_comparison_requires_a_reference_history(tmp_path):
    spec = research_input()
    spec["mandate"]["maxFamilyShareBps"] = 3000
    with pytest.raises(ValueError, match="no_feasible"):
        selection_bundle(tmp_path, spec)
    row = selection_bundle(tmp_path, spec, **bare_history())["series"][0]
    assert row["evidence"]["portfolioSelection"]["selected"] is None
    assert row["equity"] == [10, 11]


@pytest.mark.parametrize("change", ["deployment", "family_share", "altered_weights", "missing_gate", "comparison",
                                    "domain_size", "fit_score", "control", "paper_scope", "funds"])
def test_imported_comparison_requires_consistent_controls_and_measures(tmp_path, change):
    row = selection_bundle(tmp_path, research_input())["series"][0]
    receipt = row["evidence"]["portfolioSelection"]
    chosen = receipt["candidates"][0]
    if change == "deployment":
        receipt["decision"] = "live"
    elif change == "family_share":
        chosen["concentration"]["familyCapitalShares"]["Rates"] = .99
    elif change == "altered_weights":
        receipt["weights"]["growth"] = 99
    elif change == "missing_gate":
        chosen["fit"]["gates"].pop("drawdown")
    elif change == "comparison":
        receipt["comparison"]["replay"]["netPnl"] += 5
    elif change == "domain_size":
        receipt["coverage"].update(method="exhaustive", domainSize=2)
    elif change == "fit_score":
        chosen["preferenceScore"] = 0
    elif change == "control":
        receipt["control"]["allowanceByMember"]["alpha"] = 1
    elif change == "paper_scope":
        receipt["funnel"]["importedPaperOnly"] = ["unreviewed"]
    else:
        receipt["openingPool"] += 1
    with pytest.raises(ValueError):
        check_row(row)


def test_standard_overview_shows_decision_and_concentration(tmp_path):
    import os
    from lab.performance import render_bundle
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as api:
        browser = api.chromium.launch(executable_path=os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"))
        page = browser.new_page(viewport={"width": 390, "height": 844}, offline=True)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        spec = research_input()
        incumbent = research_input()
        incumbent["members"]["alpha"]["allowedContracts"] = [1]
        incumbent["candidates"] = [{"id": "incumbent-alias", "contracts": {"alpha": 1, "beta": 1}}]
        for label, bundle in [
            ("selected", selection_bundle(tmp_path, spec)),
            ("reference", selection_bundle(tmp_path, dict(spec, mandate=dict(spec["mandate"], maxFamilyShareBps=3000)),
                                           **bare_history())),
            ("retained", selection_bundle(tmp_path, incumbent)),
            ("legacy", sizing_bundle()),
        ]:
            page.goto(render_bundle(bundle, tmp_path / (label + ".html")).as_uri())
            page.locator("#view h2").first.wait_for()
            view = page.locator("#view")
            decision = view.get_by_role("heading", name="Portfolio selection decision", exact=True)
            if label == "legacy":
                assert decision.count() == 0
                assert "single sizing objective" in view.inner_text()
                continue
            assert decision.is_visible()
            assert view.get_by_role("heading", name="Group concentration").is_visible()
            assert "Supplied shortlist" in view.inner_text()
            assert "Live trading requires a separate decision" in view.inner_text()
            if label == "selected":
                assert "Selected for research: balanced" in view.inner_text()
                measures = view.get_by_role("table", name="Fit-window comparison")
                for label in ("CAGR", "Maximum drawdown", "Return standard deviation", "Capital-weighted pair correlation"):
                    assert measures.get_by_role("rowheader", name=label, exact=True).is_visible()
                assert measures.get_by_role("row", name="Arithmetic mean full-year return").inner_text().count("—") == 2
                assert "0%" in measures.get_by_role("row", name="Maximum drawdown").inner_text()
                view.get_by_text("Fit-window pair correlations and weights", exact=True).click()
                assert view.get_by_role("table", name="Matched daily net profit and loss").is_visible()
                families = view.get_by_role("table", name="balanced · feasible")
                rates = families.get_by_role("row").filter(has_text="Rates").inner_text()
                assert "$1" in rates and "50%" in rates and spec["replayDates"][0] in rates
                page.set_viewport_size({"width": 1440, "height": 1000})
                page.locator('[data-range="Custom"]').first.click()
                page.locator("#date-from").fill(spec["replayDates"][0])
                page.locator("#date-to").fill(spec["replayDates"][-2])
                page.get_by_role("button", name="Apply settings").click()
                assert "after the selected end date" in decision.locator("xpath=ancestor::section[1]").inner_text()
                assert "Selected for research:" not in view.inner_text()
                assert view.get_by_role("heading", name="Group concentration").count() == 0
                page.set_viewport_size({"width": 390, "height": 844})
            elif label == "retained":
                assert "Equal capital retained · incumbent-alias" in view.inner_text()
            else:
                assert "No feasible candidate" in view.inner_text()
                assert "Selected for research:" not in view.inner_text()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        assert not errors
        browser.close()


def test_source_input_required_even_when_report_and_receipt_agree(tmp_path):
    bundle = selection_bundle(tmp_path, research_input())
    info = bundle["series"][0]["evidence"]["portfolioSelection"]
    info.pop("sourceInput", None)
    with pytest.raises(ValueError, match="sourceInput"):
        validate_bundle(bundle)


@pytest.mark.parametrize("claim", ["unmeasured_alternative", "false_control_profit"])
def test_candidate_and_control_claims_require_source_reexecution(tmp_path, claim):
    spec = research_input()
    # Both nominated vectors qualify. The equal-capital control also has a measured replay.
    spec["mandate"].update(maxMemberShareBps=10000, maxFamilyShareBps=10000)
    bundle = selection_bundle(tmp_path, spec)
    info = bundle["series"][0]["evidence"]["portfolioSelection"]
    if claim == "false_control_profit":
        m = info["control"]["replay"]["metrics"]
        for key in ("endingEquity", "netPnl", "doubledCostPnl"):
            m[key] += 100000
        info["control"]["replay"]["gates"]["doubled_cost_pnl"]["value"] += 100000
        for key in ("netPnl", "doubledCostPnl"):
            info["comparison"]["replay"][key] -= 100000
    else:
        # Replace the result with a genuine comparison that lacked one alternative's marks,
        # then attach the original, complete source ledger to that internally consistent receipt.
        from copy import deepcopy
        modified = deepcopy(spec)
        extra = dict(modified["members"]["alpha"], family="Other")
        for source in (spec, modified):
            source["members"]["other"] = extra
            source["funnel"]["strategies"].append(dict(source["funnel"]["strategies"][0], strategyId="other"))
            source["candidates"].append({"id": "additional", "contracts": {"other": 1}})
            for day in source["sessions"]:
                day["members"]["other"] = dict(day["members"]["alpha"], netPnl=100)
        modified["sessions"][0]["members"].pop("other")
        bundle = selection_bundle(tmp_path, modified)
        bundle["series"][0]["evidence"]["portfolioSelection"]["sourceInput"] = spec
    with pytest.raises(ValueError, match="sourceInput"):
        validate_bundle(bundle)


@pytest.mark.parametrize("saved_receipt", [False, True])
def test_standard_build_evaluates_inputs_or_saved_receipts_once(tmp_path, monkeypatch, saved_receipt):
    from lab import portfolio_selection
    from lab.performance.__main__ import main

    spec = research_input()
    source = portfolio_selection.evaluate(spec) if saved_receipt else spec
    (tmp_path / "comparison.json").write_text(json.dumps(source))
    config = tmp_path / "report.json"
    config.write_text(json.dumps({"series": [{"id": "test", "name": "Review", "periodsPerYear": 252,
                                              "portfolioSelectionFile": "comparison.json"}]}))
    evaluate = portfolio_selection.evaluate
    calls = []

    def counted(value):
        calls.append(value)
        return evaluate(value)

    monkeypatch.setattr(portfolio_selection, "evaluate", counted)
    main(["--config", str(config), "--output", str(tmp_path / "report.html")])
    assert calls == [spec]
    if saved_receipt:
        source["selectedHistory"][0]["margin"] += 10
        (tmp_path / "comparison.json").write_text(json.dumps(source))
        with pytest.raises(ValueError, match="sourceInput"):
            load_config(config)
