"""Exercise a reader's navigation, saved report and CSV download without a server."""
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


@unittest.skipUnless(sync_playwright, "Install Playwright and Chromium to run reader acceptance")
class ReaderJourney(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.report = Path(directory.name) / "shared report.html"
        subprocess.run([sys.executable, "-m", "lab.performance", "--demo", "--output", str(cls.report)],
                       cwd=Path(__file__).resolve().parents[1], check=True)
        api = sync_playwright().start()
        cls.addClassCleanup(api.stop)
        cls.browser = api.chromium.launch(executable_path=os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"))
        cls.addClassCleanup(cls.browser.close)

    def reader(self, width, report=None):
        ctx = self.browser.new_context(viewport={"width": width, "height": 812},
                                       has_touch=width < 768, offline=True)
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        page.goto((report or self.report).as_uri())
        return page

    def navigate(self, page, label):
        menu = page.get_by_role("button", name="Open navigation")
        if menu.is_visible():
            menu.click()
        page.locator("#navigation").get_by_role("button", name=label, exact=True).click()

    def test_find_opens_pages_sections_and_histories_without_a_network(self):
        page = self.reader(375)
        opener = page.get_by_role("button", name="Find in report")
        search = page.get_by_role("searchbox")
        opener.tap()
        search.fill("calendar")
        search.press("Enter")
        self.assertEqual(page.locator("h1").inner_text(), "Calendar returns")
        self.assertTrue(page.locator(".calendar-heatmap").evaluate(
            "el => !!(el.compareDocumentPosition(document.querySelector('.annual-performance')) & Node.DOCUMENT_POSITION_FOLLOWING)"))
        page.keyboard.press("Control+k")
        search.fill("FULL-YEAR AVERAGES")
        search.press("ArrowDown")
        page.keyboard.press("Enter")
        self.assertEqual(page.locator(":focus").inner_text(), "Full-year averages")
        opener.tap()
        search.fill("Missing strategy xyz")
        self.assertIn("No matches", page.locator("#report-finder [role=status]").inner_text())
        page.keyboard.press("Escape")
        self.assertFalse(page.locator("#report-finder").is_visible())
        series = json.loads(page.locator("#report-data").text_content())["series"]
        member = next(item for item in series if item["kind"] == "strategy")
        opener.tap()
        search.fill(member["name"])
        page.locator("#report-finder").get_by_role("button", name=member["name"], exact=True).click()
        self.assertEqual(page.locator("#series-select").input_value(), member["id"])
        self.assertEqual(page.locator("h1").inner_text(), "Strategy overview")

    def test_phone_reads_every_route_for_the_selected_portfolio_or_strategy(self):
        page = self.reader(375)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        exports = {
            "Overview": "Export equity and drawdown",
            "Drawdowns": "Export equity and drawdown",
            "Rolling metrics": "Export rolling metrics",
            "Calendar returns": "Export monthly returns",
            "Trades and costs": "Export closed trades",
            "Activity and margin": "Export activity and margin",
            "Metric explorer": "Export measures",
            "Comparisons": "Export correlation matrix",
            "Evidence and methods": "Export equity and drawdown",
        }
        for kind in ("portfolio", "strategy"):
            page.locator(f'#scope [data-kind="{kind}"]').tap()
            selected = page.locator("#series-select").input_value()
            expected = dict(exports)
            if kind == "strategy":
                del expected["Activity and margin"]
            page.get_by_role("button", name="Open navigation").tap()
            buttons = page.locator("#navigation").get_by_role("button")
            self.assertCountEqual(buttons.all_inner_texts(), expected)
            page.locator("#close-navigation").tap()
            for title, action in expected.items():
                with self.subTest(kind=kind, title=title):
                    self.navigate(page, title)
                    heading = f"{kind.title()} overview" if title == "Overview" else title
                    self.assertEqual(page.get_by_role("heading", level=1).inner_text(), heading)
                    self.assertEqual(page.locator("#navigation [aria-current=page]").text_content().strip(), title)
                    self.assertEqual(page.locator("#series-select").input_value(), selected)
                    self.assertTrue(page.get_by_role("button", name=action, exact=True).is_visible())
                    self.assertTrue(page.locator("#view h2").first.is_visible())
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 375)
        self.assertFalse(errors)

    def test_select_strategy_and_export_its_actual_calendar_returns_offline(self):
        page = self.reader(375)
        page.get_by_role("button", name="Strategy", exact=True).click()
        page.locator("#series-picker-trigger").click()
        page.get_by_role("dialog").get_by_role("button", name="Currency Carry").click()
        self.navigate(page, "Calendar returns")
        page.get_by_role("button", name="1Y", exact=True).click()
        data = json.loads(page.locator("#report-data").text_content())
        series = next(s for s in data["series"] if s["name"] == "Currency Carry")
        from datetime import datetime
        equity = dict(zip(series["times"], series["equity"]))
        with page.expect_download() as event:
            page.get_by_role("button", name="Export monthly returns").click()
        with Path(event.value.path()).open(newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertTrue(10 <= len(rows) <= 13)
        checked = 0
        for row in rows:
            if row["return_pct"] and row["opening_utc"]:
                marks = [int(datetime.fromisoformat(row[key].replace("Z", "+00:00")).timestamp() * 1000)
                         for key in ("opening_utc", "closing_utc")]
                expected = 100 * (equity[marks[1]] / equity[marks[0]] - 1)
                self.assertAlmostEqual(float(row["return_pct"]), expected, places=6)
                checked += 1
        self.assertGreaterEqual(checked, 10)

    def test_portfolio_and_strategy_keep_the_correct_source_through_comparisons_and_evidence(self):
        from lab.performance import render_bundle
        from lab.performance.demo import demo_bundle

        bundle = demo_bundle()
        for source in bundle["series"]:
            source["source"] = f"Synthetic ledger for {source['name']}"
        report = self.report.with_name("distinct ledger sources.html")
        render_bundle(bundle, report)
        page = self.reader(375, report)
        data = bundle["series"]
        for kind in ("portfolio", "strategy"):
            series = next(item for item in data if item["kind"] == kind)
            with self.subTest(kind=kind):
                page.locator(f'#scope [data-kind="{kind}"]').tap()
                self.navigate(page, "Overview")
                total = 100 * (series["equity"][-1] / series["equity"][0] - 1)
                self.assertEqual(page.locator('[data-metric="totalReturn"] .kpi-value').inner_text(),
                                 f"{total:+.2f}%")
                if kind == "portfolio":
                    self.navigate(page, "Activity and margin")
                    rows = series["activity"]["rows"]
                    index = next(i for i, row in enumerate(rows[:-1]) if row["active"] > 0)
                    page.get_by_label("Inspect trading day").fill(rows[index]["date"])
                    page.get_by_role("button", name="Next trading day").tap()
                    target = rows[index + 1]
                    self.assertEqual(page.get_by_label("Inspect trading day").input_value(), target["date"])
                    for label, expected in [("Active during session", target["active"]), ("Held overnight", target["overnight"])]:
                        value = page.locator("#activity-reading dt").filter(has_text=label)
                        self.assertEqual(value.locator("+ dd").inner_text(), str(expected))
                self.navigate(page, "Comparisons")
                peer = next(item for item in data if item["kind"] == "strategy" and item["id"] != series["id"])
                page.get_by_label("Comparison series", exact=True).select_option(peer["id"])
                shared = sorted(set(series["times"]).intersection(peer["times"]))
                panel = page.locator("section.panel").filter(
                    has=page.get_by_role("heading", name="Common-window performance", exact=True))
                for source in [series, peer]:
                    marks = dict(zip(source["times"], source["equity"]))
                    growth = 100 * (marks[shared[-1]] / marks[shared[0]] - 1)
                    row = panel.get_by_role("row").filter(has=page.get_by_role("cell", name=source["name"], exact=True))
                    self.assertEqual(row.get_by_role("cell").last.inner_text(), f"{growth:+.1f}%")
                self.navigate(page, "Evidence and methods")
                self.assertEqual(page.locator("#series-select").input_value(), series["id"])
                analyst = page.locator("#view").get_by_text("Analyst records and methods", exact=True)
                analyst.tap()
                summary = analyst.locator("..").get_by_text("Source and assumptions", exact=True)
                summary.tap()
                assumptions = summary.locator("..")
                identity = assumptions.get_by_text("Series", exact=True).locator("+ dd")
                self.assertTrue(identity.is_visible())
                self.assertEqual(identity.inner_text(), series["name"])
                self.assertTrue(assumptions.get_by_text(series["source"], exact=True).is_visible())

    def test_recipient_opens_report_and_checks_build_identity(self):
        page = self.reader(1280)
        self.navigate(page, "Evidence and methods")
        self.assertTrue(page.get_by_role("heading", name="How this history was built").is_visible())
        details = page.locator("#atlas-build-info")
        details.locator("summary").click()
        self.assertTrue(details.evaluate("el => el.open"))
        self.assertTrue(details.locator("dd").count())
        page.get_by_label("Report theme").select_option("light")
        page.get_by_label("Report theme").select_option("dark")
        page.get_by_role("button", name="Report settings").click()
        self.assertTrue(page.get_by_role("dialog").is_visible())
        page.keyboard.press("Escape")
        self.assertFalse(page.get_by_role("dialog").is_visible())

    def test_portfolio_overview_opens_the_member_behind_a_sizing_budget(self):
        page = self.reader(375)
        panel = page.locator(".alloc-panel")
        self.assertTrue(panel.get_by_role("heading", name="Capital and contracts").is_visible())
        series = json.loads(page.locator("#report-data").text_content())["series"]
        book = next(item for item in series if item["kind"] == "portfolio")
        member = book["allocation"]["snapshots"][-1]["members"][0]
        name = next(item["name"] for item in series if item["id"] == member["strategyId"])
        row = panel.get_by_role("row").filter(has=page.get_by_role("button", name=name, exact=True))
        cash, share = row.get_by_role("cell").first.inner_text().split()
        total = sum(m["sizingBudget"] for m in book["allocation"]["snapshots"][-1]["members"])
        self.assertEqual(share, f"({100 * member['sizingBudget'] / total:.2f}%)")
        self.assertEqual(float(cash.replace("$", "").replace(",", "")), member["sizingBudget"])
        row.get_by_role("button", name=name).click()
        self.assertEqual(page.get_by_role("heading", level=1).inner_text(), "Strategy overview")
        budget = panel.locator("dt").filter(has_text="Strategy sizing budget")
        self.assertEqual(budget.locator("..").locator("dd").inner_text(), cash)
