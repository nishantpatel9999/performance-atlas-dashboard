import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

from lab.performance.build import render_bundle


def portfolio(**overrides):
    return dict(dict(id="book", name="Book", kind="portfolio", currency="USD",
                     frequency="daily", periodsPerYear=252, times=[0, 3600000, 86400000],
                     equity=[100, 125, 100]), **overrides)


def evidence(events=(), **changes):
    history = dict(source="Broker event ledger", equityBasis="flow_adjusted",
                   riskCoverage="all_intraday_events_from_inception", riskTimes=[0, 3600000, 86400000],
                   fundingCoverage="all_external_events_from_inception", through=86400000,
                   fundingEvents=list(events))
    history.update(changes)
    return dict(policyHistory=history)


def cash(kind, amount, time=0, unit="USD"):
    return dict(kind=kind, cents=amount, currency=unit, time=time)


def margin(basis="broker_requirement", currency="USD", times=None, values=None):
    times = [0, 3600000, 86400000] if times is None else times
    return dict(marginUtilization=dict(basis=basis, marginDiagnostic="Requirement",
                                      equityDiagnostic="Account", sampling="Intraday source events"),
                diagnostics=[dict(name="Requirement", unit=currency, times=times, values=values or [80]*len(times)),
                             dict(name="Account", unit=currency, times=times, values=[100]*len(times))])


class HistoricalPolicyTests(unittest.TestCase):
    def assess(self, **series):
        from lab.performance.portfolio_policy import assess
        return assess(portfolio(**series))

    def test_gross_includes_opening_and_withdrawals_never_restore_headroom(self):
        for middle in ([], [cash("withdrawal", 500000, 5)]):
            events = [cash("opening", 29900000), *middle, cash("deposit", 200000, 6)]
            row = self.assess(evidence=evidence(events, fundingCoverage="partial"))["deposits"]
            self.assertEqual((row["status"], row["value"], row["time"]), ("failed", 301000, 6))

    def test_exact_ceiling_can_be_verified_only_with_complete_records(self):
        events = [cash("opening", 29900000), cash("deposit", 100000, 5)]
        result = self.assess(evidence=evidence(events), **margin())
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["drawdown"]["value"], .2)
        self.assertEqual(result["margin"]["value"], .80)
        self.assertEqual(result["deposits"]["value"], 300000)
        self.assertEqual(self.assess(equity=[299000, 600000, 600000], evidence=evidence(events))["deposits"]["value"], 300000)

    def test_current_assessment_uses_marks_and_keeps_the_saved_decision(self):
        saved = {"policyId": "atlas-firm-limits-v1", "margin": {"limit": .75, "status": "failed"}}
        ev = dict(evidence([cash("opening", 10000)]), historicalPolicy=saved)
        result = self.assess(evidence=ev, **margin(values=[76]*3))
        self.assertEqual(result["policyId"], "atlas-firm-limits-v2")
        self.assertEqual((result["margin"]["status"], result["margin"]["limit"]), ("verified", .80))
        self.assertEqual(ev["historicalPolicy"]["margin"], {"limit": .75, "status": "failed"})
        ev["policyHistory"]["limits"] = {"utilizationCapBps": 7500}
        result = self.assess(evidence=ev, **margin(values=[76]*3))
        self.assertEqual((result["margin"]["status"], result["margin"]["limit"]), ("failed", .75))

    def test_sparse_independent_usd_broker_diagnostics_on_index_and_missing_pair(self):
        risk = margin(times=[3600000], values=[80.01])
        result = self.assess(currency="INDEX", **risk)
        self.assertEqual(result["margin"]["status"], "failed")
        self.assertEqual(result["margin"]["value"], .8001)
        risk["diagnostics"][1]["times"] = [3600001]
        self.assertEqual(self.assess(currency="INDEX", **risk)["margin"]["status"], "unverified")

    def test_partial_marks_and_scenario_never_qualify(self):
        ev = evidence([cash("opening", 100000)], riskTimes=[0, 86400000])
        result = self.assess(times=[0, 86400000], equity=[100, 79], evidence=ev,
                             **margin(times=[0, 86400000]))
        self.assertEqual((result["drawdown"]["status"], result["margin"]["status"]), ("failed", "unverified"))
        self.assertEqual(self.assess(evidence={**evidence([cash("opening", 100000)]), "type":"synthetic"},
                                     **margin())["status"], "unverified")
        self.assertEqual(self.assess(**margin("schedule_scenario", values=[99]*3))["margin"]["status"], "unverified")

    def test_raw_equity_foreign_and_net_flows_are_unverified(self):
        self.assertEqual(self.assess(equity=[100, 70, 69])["drawdown"]["status"], "unverified")
        events = [cash("opening", 100), cash("net", 40000000, 1)]
        self.assertEqual(self.assess(evidence=evidence(events))["deposits"]["status"], "unverified")
        self.assertEqual(self.assess(evidence=evidence([cash("opening", 40000000, unit="EUR")]))["deposits"]["status"], "unverified")
        self.assertEqual(self.assess(**margin(currency="EUR", values=[95]*3))["margin"]["status"], "unverified")

    def test_legacy_snapshot_and_opening_do_not_double_count(self):
        alloc = dict(version=1, currency="USD", cashModel="pooled", fundingDate="1970-01-01",
                     startingFunding=299000, snapshots=[dict(date="1970-01-02", cumulativeDeposits=301000)])
        row = self.assess(allocation=alloc)["deposits"]
        self.assertEqual((row["status"], row["value"]), ("failed", 301000))
        alloc.pop("snapshots")
        row = self.assess(allocation=alloc, evidence=evidence([cash("deposit", 200000, 5)]))["deposits"]
        self.assertEqual((row["status"], row["value"]), ("failed", 301000))

    def test_explicit_daily_close_sampling_and_missing_sessions_block_verification(self):
        ev = evidence([cash("opening", 10000)])
        risk = margin()
        risk["marginUtilization"]["sampling"] = "Daily close"
        self.assertEqual(self.assess(evidence=ev, **risk)["margin"]["status"], "unverified")
        stamps = [0, 3600000, 2 * 86400000]
        ev["policyHistory"].update(through=stamps[-1], riskTimes=stamps)
        result = self.assess(times=stamps, sessionDates=["1970-01-01", "1970-01-02", "1970-01-03"],
                             evidence=ev, **margin(times=stamps))
        self.assertEqual(result["drawdown"]["status"], "unverified")
        self.assertEqual(result["margin"]["status"], "unverified")

    def test_historical_settlement_search_verifies_only_gross_funding(self):
        h = evidence([cash("opening", 29900000)], equityBasis="opening_only")
        del h["policyHistory"]["riskCoverage"], h["policyHistory"]["riskTimes"]
        h.update(type="retrospective")
        r = self.assess(evidence=h, **margin("schedule_estimate"))
        self.assertEqual([r[k]["status"] for k in ("deposits", "drawdown", "margin")],
                         ["verified", "unverified", "unverified"])
        self.assertEqual(r["margin"]["value"], .80)

    @unittest.skipUnless(importlib.util.find_spec("playwright"), "Playwright optional")
    def test_offline_overview_switches_portfolio_without_allocation(self):
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
            out = Path(tmp)/"report.html"
            render_bundle(dict(version=1, title="Policy", series=[
                portfolio(evidence=evidence([cash("opening", 30100000)])),
                portfolio(id="other", name="Other")]), out)
            browser = pw.chromium.launch(executable_path=os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"))
            try:
                page = browser.new_page()
                page.goto(out.as_uri())
                box = page.locator('[data-overview-summary] [data-metric="deposits"]')
                self.assertIn("Failed", box.inner_text(timeout=2500))
                self.assertIn("301,000", box.inner_text())
                page.locator("#series-select").select_option("other")
                self.assertIn("Unverified", box.inner_text())
                self.assertNotIn("301,000", box.inner_text())
                page.goto(out.as_uri() + "#evidence?portfolio=book")
                history = page.locator("[data-portfolio-policy]")
                self.assertIn("Full history", history.inner_text())
                self.assertIn("$301,000", history.inner_text())
            finally:
                browser.close()


class BookPolicyTests(unittest.TestCase):
    def test_old_persisted_money_recommendations_rechecked_on_render(self):
        from lab.portfolio_decisions import guard_book_report
        old = dict(rule=dict(decision="enter at half weight", money_ok=True), perf={"entry":{"s":{"mdd":-.21}}})
        guard_book_report(old)
        self.assertIn("failed", old["rule"]["decision"])
        self.assertFalse(old["rule"]["money_ok"])
        old = dict(proposal=dict(status="money", members=["a","b"], mdd=-.20, decision="money allowed"),
                   strats={"a":dict(proposed="in the book, money allowed"),"b":dict(proposed="in the book, money allowed")})
        guard_book_report(old)
        self.assertIn("unverified", old["proposal"]["decision"])
        self.assertEqual(old["proposal"]["status"], "paper")
        self.assertNotIn("money allowed", old["strats"]["a"]["proposed"])
