"""Browser checks for the plotted marks, source readings and input targets."""
import os
import tempfile
import unittest
from pathlib import Path

from lab.performance.build import render_bundle
from lab.performance.demo import demo_bundle

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "Playwright required for chart graphics checks")
class ChartGraphicsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.report = Path(directory.name) / "report.html"
        render_bundle(demo_bundle(), cls.report)
        api = sync_playwright().start()
        cls.addClassCleanup(api.stop)
        cls.browser = api.chromium.launch(executable_path=os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"))
        cls.addClassCleanup(cls.browser.close)

    def open(self, width):
        page = self.browser.new_page(offline=True, has_touch=width < 500,
                                     color_scheme="dark" if width < 500 else "light",
                                     viewport={"width": width, "height": 900})
        self.addCleanup(page.close)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        self.addCleanup(self.assertEqual, errors, [])
        page.goto(self.report.as_uri())
        return page

    def test_overview_year_ticks_and_exact_pinned_endpoint(self):
        for width in (1440, 390):
            with self.subTest(width=width):
                page = self.open(width)
                chart = page.locator("#equity-chart")
                labels = chart.locator(".time-label")
                years = [int(year) for year in labels.all_text_contents()]
                self.assertGreaterEqual(len(years), 2)
                self.assertEqual(len(set(b-a for a, b in zip(years, years[1:]))), 1)
                boxes = [label.bounding_box() for label in labels.all()]
                self.assertTrue(all(a["x"] + a["width"] < b["x"] for a, b in zip(boxes, boxes[1:])))
                chart.press("End")
                chart.press("Enter")
                dot = chart.locator('.inspection-dot[visibility="visible"]')
                end = chart.locator(".line-end")
                for axis in ("cx", "cy"):
                    self.assertEqual(dot.get_attribute(axis), end.get_attribute(axis))
                pinned = chart.locator(".timeline-reading").inner_text()
                self.assertIn("Pinned", pinned)
                chart.press("+")
                self.assertEqual(chart.locator(".timeline-reading").inner_text(), pinned)
                self.assertEqual(dot.get_attribute("cy"), end.get_attribute("cy"))
                chart.press("0")
                self.assertEqual(dot.count(), 0)
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)

    def test_markers_respect_both_scales_and_missing_source_times(self):
        page = self.open(390)
        page.evaluate("""() => {
          const host = document.createElement('div');
          host.id = 'fixture';
          host.className = 'chart';
          document.body.replaceChildren(host);
          const series = [
            {times:[0, 1, 2], values:[0, null, 0.123456], label:'Use'},
            {times:[0, 2], values:[900, 700], axis:'right', label:'Equity'},
            {times:[0, 2], values:[100, 50], detailOnly:true, label:'Required'}
          ];
          PerformanceCharts.line(host, series, {format: n => n*100+'%', rightFormat: String,
            detailFormat: v => v.toFixed(6)});
        }""")
        chart = page.locator("#fixture")
        chart.press("Home")
        dots = chart.locator('.inspection-dot[visibility="visible"]')
        self.assertEqual(dots.count(), 2)
        self.assertLess(float(dots.nth(1).get_attribute("cy")), float(dots.first.get_attribute("cy")))
        chart.press("ArrowRight")
        self.assertEqual(dots.count(), 0)
        self.assertIn("Use Missing", chart.locator(".timeline-reading").inner_text())
        self.assertIn("Equity No observation", chart.locator(".timeline-reading").inner_text())
        chart.press("ArrowRight")
        self.assertEqual(dots.count(), 2)
        self.assertIn("Use 0.123456", chart.locator(".timeline-reading").inner_text())
        labels = chart.locator(".time-label").all_text_contents()
        self.assertGreaterEqual(len(labels), 2)
        self.assertEqual(len(labels), len(set(labels)))

    def test_touch_above_a_small_bin_selects_its_exact_count(self):
        page = self.open(390)
        page.get_by_role("button", name="Open navigation").click()
        page.locator('#navigation [data-view="trades"]').click()
        hist = page.locator("#trade-hist")
        self.assertEqual(hist.locator(".bar-axis-title").text_content(), "Closed trades")
        self.assertIn("USD", hist.locator(".bar-domain").inner_text())
        option = hist.get_by_role("option").first
        name = option.get_attribute("aria-label")
        target = hist.locator(".bar-target").first
        target.tap(position={"x": 4, "y": 4})
        self.assertEqual(hist.locator(".bar-inspection > strong").inner_text(), name)
        self.assertEqual(option.get_attribute("aria-selected"), "true")
        hist.get_by_role("button", name="Close bar details").click()
        self.assertEqual(option.get_attribute("aria-selected"), "false")
        page.keyboard.press("ArrowRight")
        self.assertEqual(hist.locator('[role="option"]:focus').get_attribute("data-bar-index"), "1")
        self.assertEqual(hist.locator('[role="option"][tabindex="0"]').count(), 1)

    def test_calendar_touch_selection_keeps_return_and_amount(self):
        page = self.open(390)
        page.get_by_role("button", name="Open navigation").click()
        page.locator('#navigation [data-view="calendar"]').click()
        cell = page.locator('.heat td[data-month][data-amount]').nth(1)
        value, amount = cell.locator(".heat-value").inner_text(), cell.locator("small").inner_text()
        cell.get_by_role("button").tap()
        self.assertEqual(cell.get_by_role("button").get_attribute("aria-pressed"), "true")
        detail = page.locator("#selected-month-detail")
        self.assertIn(value, detail.inner_text())
        self.assertIn(amount, detail.inner_text())
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390)
