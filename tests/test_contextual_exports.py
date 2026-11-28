"""Check the reader's two page-specific downloads against offline source records."""
import csv
from datetime import UTC, datetime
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


@unittest.skipUnless(sync_playwright, "Install Playwright and Chromium for browser exports")
class ContextualExports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.report = Path(directory.name) / "exports.html"
        subprocess.run([sys.executable, "-m", "lab.performance", "--demo", "--output", str(cls.report)],
                       cwd=Path(__file__).resolve().parents[1], check=True)
        api = sync_playwright().start()
        cls.addClassCleanup(api.stop)
        cls.browser = api.chromium.launch(executable_path=os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"))
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        ctx = self.browser.new_context(offline=True, viewport={"width": 1280, "height": 850})
        self.addCleanup(ctx.close)
        self.page = ctx.new_page()
        self.page.goto(self.report.as_uri())
        self.series = next(s for s in json.loads(self.page.locator("#report-data").text_content())["series"]
                           if s["id"] == self.page.locator("#series-select").input_value())

    def export(self, name):
        with self.page.expect_download() as event:
            self.page.get_by_role("button", name=name, exact=True).click()
        with Path(event.value.path()).open(newline="") as f:
            return event.value.suggested_filename, list(csv.DictReader(f))

    def open_year(self, title):
        self.page.locator("#navigation").get_by_role("button", name=title, exact=True).click()
        self.page.get_by_role("button", name="1Y", exact=True).click()

    def test_closed_trades_follow_dates_and_use_source_pnl(self):
        self.open_year("Trades and costs")
        name, rows = self.export("Export closed trades")
        self.assertIn("-closed-trades-", name)
        self.assertTrue(rows)
        self.assertLess(len(rows), len(self.series["trades"]))
        start, end = rows[0]["range_start"], rows[0]["range_end"]
        expected = sorted((t for t in self.series["trades"]
                           if start <= datetime.fromtimestamp(t["time"] / 1000, tz=UTC).date().isoformat() <= end),
                          key=lambda t: t["time"])
        self.assertEqual(len(expected), len(rows))
        for actual, source in zip(rows, expected):
            self.assertEqual(actual["series_id"], self.series["id"])
            self.assertEqual(actual["unit"], self.series["currency"])
            self.assertEqual(float(actual["net_pnl"]), source["pnl"])
            self.assertEqual(datetime.fromisoformat(actual["close_utc"]).timestamp() * 1000, source["time"])

    def test_trade_direction_updates_results_and_download_together(self):
        self.open_year("Trades and costs")
        _, all_rows = self.export("Export closed trades")
        short = [r for r in all_rows if r["side"] == "short"]
        self.assertTrue(short)
        self.page.get_by_role("button", name="Short trades", exact=True).click()
        name, rows = self.export("Export closed trades")
        self.assertIn("closed-trades-short", name)
        self.assertEqual(rows, short)
        figures = self.page.locator(".trade-readout strong").all_inner_texts()
        self.assertEqual(int(figures[1].replace(",", "")), len(short))
        self.assertAlmostEqual(float(figures[0].split()[0].replace(",", "")),
                               sum(float(r["net_pnl"]) for r in short), places=2)
        self.page.get_by_role("button", name="All trades", exact=True).click()
        _, restored = self.export("Export closed trades")
        self.assertEqual(restored, all_rows)

    def test_rolling_charts_use_selected_window_and_correct_return_units(self):
        self.open_year("Rolling metrics")
        self.page.locator("#rolling-window").select_option("3")
        name, rows = self.export("Export rolling metrics")
        self.assertIn("-rolling-3m-", name)
        self.assertGreater(len(rows), 150)
        equity = dict(zip(self.series["times"], self.series["equity"]))
        expected_columns = {"sharpe_ratio","sortino_ratio","calmar_ratio","max_drawdown_pct","volatility_pct","return_pct"}
        self.assertTrue(expected_columns.issubset(rows[0]))
        self.assertEqual({r["window_months"] for r in rows}, {"3"})
        checked = 0
        for r in rows:
            self.assertLessEqual(r["range_start"], r["close_utc"][:10])
            self.assertLessEqual(r["close_utc"][:10], r["range_end"])
            if r["return_pct"]:
                marks = [int(datetime.fromisoformat(r[key]).timestamp()*1000) for key in ("return_open_utc", "close_utc")]
                self.assertAlmostEqual(float(r["return_pct"]), 100 * (equity[marks[1]] / equity[marks[0]] - 1))
                checked += 1
        self.assertGreater(checked, 100)

    def test_summary_only_series_explains_disabled_trade_export(self):
        from lab.performance import render_bundle
        account = dict(self.series)
        account.pop("trades", None)
        account.pop("allocation", None)
        account.pop("benchmarkId", None)
        account.pop("holdings", None)
        account.pop("activity", None)
        account["kind"] = "strategy"
        report = self.report.with_name("summary-only.html")
        render_bundle({"version":1,"title":"Summary only","series":[account]}, report)
        self.page.goto(report.as_uri())
        self.open_year("Trades and costs")
        self.assertTrue(self.page.get_by_role("button", name="Export closed trades").is_disabled())
        self.assertIn("no dated trade ledger", self.page.locator("#view").inner_text().lower())
