"""Offline chart interaction checks with mismatched observation clocks and missing marks."""
import json
import os
import unittest

from lab.performance.build import ASSET_DIR, DATA_SLOT, SCRIPTS, STYLES

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "Playwright required for chart interaction checks")
class LinkedChartTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        api = sync_playwright().start()
        cls.addClassCleanup(api.stop)
        cls.browser = api.chromium.launch(executable_path=os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"))
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page(offline=True, has_touch=True, viewport={"width": 1120, "height": 900})
        self.addCleanup(self.page.close)
        self.page.set_default_timeout(2500)
        self.errors = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.addCleanup(self.assertEqual, self.errors, [])
        day = 86400000
        times = [1704067200000 + day * i for i in range(22)]
        account = dict(id="s", name="Test history", kind="strategy", frequency="daily",
                       currency="USD", periodsPerYear=365, times=times, equity=[100+i for i in range(22)],
                       diagnostics=[dict(name="Sparse", unit="USD", times=[times[0], times[8], times[-1]],
                                         values=[None, 0, 22])],
                       trades=[dict(time=t, pnl=0 if i < 20 else 10, side="long", holdingHours=2)
                               for i, t in enumerate(times)])
        template = (ASSET_DIR / "template.html").read_text()
        payload = json.dumps({"version": 1, "title": "Interaction fixture", "series": [account]})
        self.page.set_content(template.replace(DATA_SLOT, '<script type="application/json" id="report-data">'
                                               + payload + '</script>'))
        for name in STYLES:
            self.page.add_style_tag(path=str(ASSET_DIR / name))
        for name in ("theme.js", *SCRIPTS):
            self.page.add_script_tag(path=str(ASSET_DIR / name))

    def view(self, name):
        self.page.locator(f'#navigation [data-view="{name}"]').click()

    def test_exact_linked_readings_pin_zoom_and_reset(self):
        self.view("explorer")
        chart = self.page.locator("#explorer-chart-source-0")
        returns = self.page.locator("#explorer-chart-returns")
        returns.press("Home")
        self.assertIn("No observation", chart.locator(".timeline-reading").inner_text())
        chart.press("Home")
        self.assertIn("Missing", chart.locator(".timeline-reading").inner_text())
        chart.press("ArrowRight")
        self.assertIn("0.00 USD", chart.locator(".timeline-reading").inner_text())
        chart.press("Enter")
        before = returns.locator(".timeline-reading").inner_text()
        self.assertIn("Pinned", before)
        self.assertIn("2024-01-09", before)
        self.assertIn("%", before)
        chart.get_by_role("button", name="Zoom in", exact=True).click()
        self.assertTrue(returns.get_by_role("button", name="Reset chart view").is_enabled())
        self.assertEqual(returns.locator(".crosshair").get_attribute("visibility"), "visible")
        chart.get_by_role("button", name="Reset chart view").click()
        self.assertFalse(returns.get_by_role("button", name="Reset chart view").is_enabled())
        self.assertEqual(returns.locator(".crosshair").get_attribute("visibility"), "hidden")

    def test_real_pointer_drag_and_touch_pin(self):
        equity = self.page.locator("#equity-chart")
        dd = self.page.locator("#dd-preview")
        svg = equity.locator("svg")
        svg.scroll_into_view_if_needed()
        box = svg.bounding_box()
        px, py = box["x"] + .5 * box["width"], box["y"] + .5 * box["height"]
        self.page.mouse.move(px, py)
        self.assertIn("Underwater", dd.locator(".timeline-reading").inner_text())
        self.page.mouse.down()
        self.page.mouse.move(px + .22 * box["width"], py, steps=6)
        self.page.mouse.up()
        self.assertTrue(dd.get_by_role("button", name="Reset chart view").is_enabled())
        svg.tap(position={"x": round(.6 * box["width"]), "y": round(.5 * box["height"])})
        self.assertIn("Pinned", dd.locator(".timeline-reading").inner_text())
        self.page.mouse.move(0, 0)
        self.assertEqual(dd.locator(".crosshair").get_attribute("visibility"), "visible")
        dd.press("0")
        self.assertFalse(equity.get_by_role("button", name="Reset chart view").is_enabled())

    def test_distribution_table_and_source_pages(self):
        self.view("trades")
        chart = self.page.locator("#trade-hist")
        chart.locator("rect[tabindex]").first.click()
        detail = chart.locator(".bar-inspection")
        self.assertIn("20 observations", detail.inner_text())
        self.assertEqual(detail.locator("tbody tr").count(), 10)
        detail.get_by_role("button", name="Next observations").click()
        self.assertIn("2024-01-20", detail.inner_text())
        detail.get_by_role("button", name="Previous observations").click()
        self.assertIn("2024-01-01", detail.inner_text())
        chart.locator("summary").click()
        chart.locator(".bar-table tbody tr").last.get_by_role("button").press("Enter")
        self.assertIn("2 observations", detail.inner_text())
        self.assertEqual(detail.locator("tbody tr").count(), 2)
        chart.locator("rect[tabindex]").nth(1).press("Enter")
        self.assertIn("0 observations", detail.inner_text())
        self.assertEqual(detail.locator("tbody tr").count(), 0)

    def test_card_readout_tracks_and_restores_the_selected_observation(self):
        self.view("explorer")
        timeline = self.page.locator("#explorer-chart-source-0")
        card = timeline.locator("xpath=ancestor::section[1]")
        # This is the optional report layout contract for cards with a headline reading.
        if not card.locator("dl.chart-reading").count():
            card.evaluate("""card => {
              const dl = document.createElement('dl');
              dl.className = 'chart-reading';
              dl.innerHTML = '<dt>Last recorded</dt><dd>22.00 USD</dd>';
              card.prepend(dl);
            }""")
            self.page.set_viewport_size({"width": 1000, "height": 900})
            self.page.wait_for_function("document.querySelector('#explorer-chart-source-0 svg').viewBox.baseVal.width "
                                        "=== Math.round(document.querySelector('#explorer-chart-source-0').getBoundingClientRect().width)")
        readout = card.locator("dl.chart-reading")
        original = readout.inner_text()
        timeline.press("Home")
        self.assertIn("Missing", readout.locator("dd").inner_text())
        timeline.press("ArrowRight")
        self.assertIn("2024-01-09", readout.locator("dt").inner_text())
        self.assertEqual(readout.locator("dd").inner_text(), "0.00 USD")
        timeline.press("Enter")
        self.assertIn("Pinned", readout.locator("dt").inner_text())
        timeline.press("Escape")
        self.assertEqual(readout.inner_text(), original)

    def test_inspect_bin_date_and_keep_selection_across_scale_change(self):
        self.view("explorer")
        hist = self.page.locator("#explorer-distribution-source-0")
        hist.locator("rect[tabindex]").first.press("Enter")
        hist.get_by_role("button", name="Log count axis").click()
        detail = hist.locator(".bar-inspection")
        self.assertTrue(detail.is_visible())
        detail.get_by_role("button", name="Show on timeline").click()
        sparse = self.page.locator("#explorer-chart-source-0")
        self.assertIn("Pinned", sparse.locator(".timeline-reading").inner_text())
        self.assertIn("2024-01-09", sparse.locator(".timeline-reading").inner_text())
        self.assertIn("0.00 USD", sparse.locator(".timeline-reading").inner_text())

    def test_disjoint_clocks_and_empty_zoom_window(self):
        # A second series can own a timestamp which is absent from the first.
        self.page.set_content('<div class="chart" id="multi" style="width:760px"></div>')
        self.page.add_style_tag(path=str(ASSET_DIR / "style.css"))
        self.page.add_script_tag(path=str(ASSET_DIR / "charts.js"))
        self.page.evaluate("""() => PerformanceCharts.line(document.querySelector('#multi'), [
          {label:'A', times:[0, 100000], values:[0, 4]},
          {label:'B', times:[50000], values:[5]}
        ])""")
        chart = self.page.locator("#multi")
        chart.press("Home")
        chart.press("ArrowRight")
        reading = chart.locator(".timeline-reading").inner_text()
        self.assertIn("B 5", " ".join(reading.split()))
        self.assertIn("A No observation", " ".join(reading.split()))
        svg = chart.locator("svg")
        box = svg.bounding_box()
        y = box["y"] + box["height"] / 2
        self.page.mouse.move(box["x"] + box["width"] * .25, y)
        self.page.mouse.down()
        self.page.mouse.move(box["x"] + box["width"] * .33, y, steps=4)
        self.page.mouse.up()
        self.assertIn("No recorded values in this window", svg.text_content())
        chart.press("0")
        self.assertNotIn("No recorded values in this window", svg.text_content())
        chart.press("End")
        self.assertIn("A 4", " ".join(chart.locator(".timeline-reading").inner_text().split()))
