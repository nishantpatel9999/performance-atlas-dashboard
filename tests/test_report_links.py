"""Saved report URLs preserve the portfolio, strategy, page and analysis dates."""
import json
import os
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from urllib.parse import urlencode

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "Install Playwright to exercise report links")
class ReportLinks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        report = Path(folder.name) / "report.html"
        subprocess.run([sys.executable, "-m", "lab.performance", "--demo", "--output", str(report)],
                       check=True, cwd=Path(__file__).resolve().parents[1])
        cls.prepare(report)

    @classmethod
    def prepare(cls, report):
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(report.parent)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)
        cls.urls = (report.as_uri(), f"http://127.0.0.1:{server.server_port}/{report.name}")
        api = sync_playwright().start()
        cls.addClassCleanup(api.stop)
        cls.browser = api.chromium.launch(executable_path=os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"))
        cls.addClassCleanup(cls.browser.close)

    def test_saved_selection(self):
        for url in self.urls:
            with self.subTest(url=url):
                page = self.browser.new_page()
                self.addCleanup(page.close)
                page.goto(url)
                series = json.loads(page.locator("#report-data").text_content())["series"]
                book = next(s["id"] for s in series if s["kind"] == "portfolio")
                strategy = next(s["id"] for s in reversed(series) if s["kind"] == "strategy")
                query = urlencode({"portfolio": book, "strategy": strategy, "range": "1Y", "source": "reader"})
                page.goto(url + "?" + query + "#calendar")

                def expect(selected, route, period):
                    self.assertEqual(page.locator("#series-select").input_value(), selected)
                    self.assertEqual(page.locator("#navigation [aria-current=page]").get_attribute("data-view"), route)
                    self.assertEqual(page.locator("#ranges [aria-pressed=true]").inner_text(), period)

                expect(strategy, "calendar", "1Y")
                page.locator('[data-kind="portfolio"]').click()
                expect(book, "calendar", "1Y")
                page.reload()
                expect(book, "calendar", "1Y")
                page.go_back()
                expect(strategy, "calendar", "1Y")
                page.go_forward()
                expect(book, "calendar", "1Y")
                page.locator('[data-range="Custom"]').click()
                page.locator("#date-from").fill("2022-01-01")
                page.locator("#date-to").fill("2022-12-31")
                page.locator('#settings-form button[type=submit]').click()
                page.reload()
                expect(book, "calendar", "Custom")
                self.assertIn("2022", page.locator("#range-summary").inner_text())
                page.locator('#navigation [data-view="drawdowns"]').click()
                page.go_back()
                expect(book, "calendar", "Custom")
                self.assertIn("source=reader", page.url)
                page.goto(url + "?portfolio=unknown&strategy=unknown&range=Custom&from=2022-02-31&to=bad#calendar")
                expect(next(s["id"] for s in series if s["kind"]=="portfolio"), "calendar", "All")
