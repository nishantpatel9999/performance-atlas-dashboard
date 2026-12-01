"""Browser regression checks. Install Playwright and its Chromium browser to run."""
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "Playwright is optional for browser verification")
class ReportBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.directory.cleanup)
        report = Path(cls.directory.name) / "report.html"
        subprocess.run([sys.executable, "-m", "lab.performance", "--demo", "--output", str(report)],
                       check=True, cwd=Path(__file__).resolve().parents[1])
        cls.url = report.as_uri()
        api = sync_playwright().start()
        cls.addClassCleanup(api.stop)
        executable = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH")
        cls.browser = api.chromium.launch(executable_path=executable)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page(viewport={"width": 1440, "height": 960})
        self.addCleanup(self.page.close)
        self.errors = []
        self.external = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.on("request", lambda req: self.external.append(req.url)
                     if req.url.startswith(("https:", "http:")) else None)
        self.page.goto(self.url)

    def tearDown(self):
        self.assertEqual(self.errors, [])
        self.assertEqual(self.external, [])

    def test_cash_expectancy_and_export_use_the_ledger_currency(self):
        from lab.performance import render_bundle
        report = Path(self.directory.name) / "cash-ledger.html"
        day = 86_400_000
        row = {"id": "index", "name": "Indexed book", "kind": "portfolio",
               "currency": "INDEX", "frequency": "daily", "periodsPerYear": 365,
               "times": [0, day, day * 2], "equity": [100, 101, 100],
               "trades": [{"time": day, "pnl": 20}, {"time": day * 2, "pnl": -10}],
               "tradeSummary": {"currency": "USD", "closedTrades": 2}}
        render_bundle({"version": 1, "title": "Trade unit check", "series": [row]}, report)
        self.page.goto(report.as_uri())
        card = self.page.locator('[data-overview-stat="expectancy"]')
        self.assertEqual(card.locator("strong").inner_text(), "5.00 USD")
        self.page.locator('[data-view="trades"]').click()
        outcome = self.page.locator("tr").filter(has_text="Expectancy per trade")
        self.assertIn("5.00 USD", outcome.inner_text())
        with self.page.expect_download() as result:
            self.page.locator("#export").click()
        with result.value.path().open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual([r["unit"] for r in rows], ["USD", "USD"])

    def test_explores_both_scopes_and_all_views_offline(self):
        page = self.page
        self.assertIn("Portfolio overview", page.locator("h1").inner_text())
        self.assertGreater(page.locator("#equity-chart svg").count(), 0)
        page.get_by_role("button", name="Strategy", exact=True).click()
        self.assertIn("Strategy overview", page.locator("h1").inner_text())
        self.assertGreater(page.locator("#series-select option").count(), 1)
        page.locator("#series-select").select_option(index=1)
        for view, title in (("drawdowns", "Drawdowns"), ("rolling", "Rolling metrics"),
                            ("calendar", "Calendar returns"), ("trades", "Trades and costs"),
                            ("compare", "Comparisons"), ("evidence", "Evidence and methods")):
            page.locator(f'[data-view="{view}"]').click()
            self.assertEqual(page.locator("h1").inner_text(), title)
        page.locator('[data-view="overview"]').click()
        page.locator('[data-range="1Y"]').click()
        self.assertEqual(page.locator('[data-range="1Y"]').get_attribute("aria-pressed"), "true")
        with page.expect_download() as result:
            page.locator("#export").click()
        self.assertTrue(result.value.suggested_filename.endswith(".csv"))

    def test_scorecard_paging_and_full_export_avoid_chart_analysis(self):
        from lab.performance import render_bundle

        # The last strategy is outside both the first page and the default correlation group.
        day = 86400000
        strategies = [
            {"id": f"s{i:02}", "name": f"Strategy {i:02}", "kind": "strategy", "currency": "USD",
             "frequency": "daily", "periodsPerYear": 365, "times": [0, day, 2 * day],
             "equity": [100, 100 + i, 101 + i]}
            for i in range(23)
        ]
        report = Path(self.directory.name) / "scorecard.html"
        render_bundle({"version": 1, "title": "Strategy scorecard", "series": strategies}, report)
        self.page.add_init_script("""
            window.analyzed = [];
            Object.defineProperty(window, "PerformanceMetrics", {
              configurable: true,
              set(api) {
                const instrumented = {...api, analyze(series, options) {
                  window.analyzed.push(series.id);
                  return api.analyze(series, options);
                }};
                Object.defineProperty(window, "PerformanceMetrics", {value: instrumented, configurable: true});
              }
            });
        """)
        self.page.goto(report.as_uri() + "#compare")
        rows = self.page.locator("#score-rows tbody tr")
        self.assertEqual(rows.count(), 10)
        self.assertNotIn("s22", self.page.evaluate("window.analyzed"))
        self.page.locator("#score-next").click()
        self.assertEqual(rows.first.locator("[data-series]").get_attribute("data-series"), "s10")
        self.assertNotIn("s22", self.page.evaluate("window.analyzed"))

        def export():
            with self.page.expect_download() as result:
                self.page.locator("#score-export").click()
            with Path(result.value.path()).open(newline="") as source:
                return list(csv.DictReader(source))

        exported = export()
        self.assertEqual([r["strategy_id"] for r in exported], [s["id"] for s in strategies])
        self.assertNotIn("s22", self.page.evaluate("window.analyzed"))
        self.assertAlmostEqual(float(exported[-1]["total_return_fraction"]), 0.23)
        self.page.locator("#score-filter").fill("Strategy 2")
        self.page.locator("#score-sort").select_option("cagr")
        self.assertEqual([r["strategy_id"] for r in export()], ["s22", "s21", "s20"])

    def test_filter_opens_a_strategy_from_the_comparison_scorecard(self):
        page = self.page
        page.locator('[data-view="compare"]').click()
        page.get_by_label("Find strategies").fill("carry")
        rows = page.locator("#score-rows tbody tr")
        self.assertEqual(rows.count(), 1)
        rows.first.get_by_role("button").click()
        self.assertEqual(page.locator("h1").inner_text(), "Strategy overview")
        self.assertIn("Carry", page.locator("#series-select option:checked").inner_text())

    def test_metric_explorer_exports_all_displayed_measures(self):
        page = self.page
        page.locator('[data-view="explorer"]').click()
        self.assertEqual(page.locator("#explorer-chart-returns svg").count(), 1)
        with page.expect_download() as result:
            page.locator("#export").click()
        with Path(result.value.path()).open(newline="") as file:
            reader = csv.DictReader(file)
            self.assertEqual(reader.fieldnames, ["measure_id", "measure", "timestamp_utc", "value", "unit", "window_months"])
            rows = list(reader)
        chart_ids = page.locator('#explorer-grid [id^="explorer-chart-"]').evaluate_all(
            "charts => charts.map(e => e.id.slice('explorer-chart-'.length))")
        self.assertEqual({r["measure_id"] for r in rows}, set(chart_ids))
        self.assertIn("-measures-", result.value.suggested_filename)
        returns = [r for r in rows if r["measure_id"] == "returns"]
        self.assertGreater(len(returns), 100)
        self.assertEqual(returns[-1]["unit"], "%")
        self.assertEqual(returns[-1]["window_months"], "")
        account = next(s for s in json.loads(page.locator("#report-data").text_content())["series"]
                       if s["id"] == page.locator("#series-select").input_value())
        self.assertAlmostEqual(float(returns[-1]["value"]), 100 * (account["equity"][-1] / account["equity"][-2] - 1))
        self.assertEqual({r["window_months"] for r in rows if r["measure_id"].startswith("rolling-")}, {"6"})

    def test_indexed_chart_uses_the_same_opening_mark_as_headline_return(self):
        page = self.page
        page.locator('[data-range="1Y"]').click()
        chart = page.locator("#equity-chart")
        chart.focus()
        page.keyboard.press("End")
        indexed_end = float(chart.locator(".chart-tip span").inner_text().split()[-1].replace(",", ""))
        total = float(page.locator('[data-metric="totalReturn"] .kpi-value').inner_text().strip("+%"))
        self.assertAlmostEqual(indexed_end, 100 + total, delta=0.015)

    def test_full_source_cost_totals_do_not_create_gross_pnl_for_a_truncated_account(self):
        from lab.performance import render_bundle
        report = Path(self.directory.name) / "truncated.html"
        series = {"id":"sample", "name":"Test account", "kind":"strategy", "currency":"USD",
                  "frequency":"daily", "periodsPerYear":365, "times":[0,86400000,172800000],
                  "equity":[100,0,100], "accounting":"Net asset value", "costModel":"Source fees",
                  "costs":{"currency":"USD","total":55}, "evidence":{"sourceHorizon":{"start":0,"end":172800000}}}
        render_bundle({"version":1,"title":"Account limits","series":[series]}, report)
        self.page.goto(report.as_uri())
        self.page.locator('[data-view="trades"]').click()
        view = self.page.locator("#view").inner_text()
        self.assertIn("55.00 USD", view)
        self.assertNotIn("Before reported costs", view)

    def test_settings_and_mobile_navigation(self):
        page = self.page
        page.set_viewport_size({"width": 390, "height": 844})
        page.get_by_role("button", name="Report settings").click()
        page.get_by_label("Annual risk-free rate (%)").fill("2")
        page.get_by_role("button", name="Apply settings").click()
        page.get_by_role("button", name="Report settings").click()
        self.assertEqual(page.get_by_label("Annual risk-free rate (%)").input_value(), "2")
        page.keyboard.press("Escape")
        page.get_by_role("button", name="Open navigation").click()
        page.locator('[data-view="rolling"]').click()
        self.assertEqual(page.locator("h1").inner_text(), "Rolling metrics")
        self.assertLessEqual(page.locator("body").evaluate("e => e.scrollWidth"), 391)
        page.set_viewport_size({"width": 320, "height": 740})
        self.assertLessEqual(page.locator("body").evaluate("e => e.scrollWidth"), 321)


if __name__ == "__main__":
    unittest.main()
