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

    def reader(self, width):
        ctx = self.browser.new_context(viewport={"width": width, "height": 812},
                                       has_touch=width < 768, offline=True)
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        page.goto(self.report.as_uri())
        return page

    def navigate(self, page, label):
        menu = page.get_by_role("button", name="Open navigation")
        if menu.is_visible():
            menu.click()
        page.locator("#navigation").get_by_role("button", name=label, exact=True).click()

    def test_phone_reads_every_portfolio_page_without_horizontal_page_scrolling(self):
        page = self.reader(375)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        for title in ("Overview", "Drawdowns", "Rolling metrics", "Calendar returns", "Trades and costs",
                      "Activity and margin", "Metric explorer", "Comparisons", "Evidence and methods"):
            with self.subTest(title=title):
                self.navigate(page, title)
                expected = "Portfolio overview" if title == "Overview" else title
                self.assertEqual(page.get_by_role("heading", level=1).inner_text(), expected)
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 376)
                self.assertTrue(page.locator("#view h2").first.is_visible())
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

    def test_recipient_opens_report_and_checks_build_identity(self):
        page = self.reader(1280)
        self.navigate(page, "Evidence and methods")
        self.assertTrue(page.get_by_role("heading", name="Source and assumptions").is_visible())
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
        cash = row.get_by_role("cell").first.inner_text()
        self.assertEqual(float(cash.replace("$", "").replace(",", "")), member["sizingBudget"])
        row.get_by_role("button", name=name).click()
        self.assertEqual(page.get_by_role("heading", level=1).inner_text(), "Strategy overview")
        budget = panel.locator("dt").filter(has_text="Strategy sizing budget")
        self.assertEqual(budget.locator("..").locator("dd").inner_text(), cash)
