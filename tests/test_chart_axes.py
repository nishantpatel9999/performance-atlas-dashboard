"""Browser checks for the values printed next to SVG grid lines."""
import os
from pathlib import Path
import unittest

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "Playwright required for SVG axis checks")
class AxisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        api = sync_playwright().start()
        cls.addClassCleanup(api.stop)
        cls.browser = api.chromium.launch(executable_path=os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"))
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page(offline=True)
        self.addCleanup(self.page.close)
        self.page.set_content('<section id="chart"></section>')
        self.page.add_script_tag(path=str(Path(__file__).resolve().parents[1] / "lab/performance/charts.js"))
        self.chart = self.page.locator("#chart")

    def labels(self):
        return self.chart.locator('line[stroke-dasharray] + text').all_text_contents()

    def test_drawdown_ticks_follow_zoom_and_preserve_observation_reading(self):
        self.page.evaluate("""() => {
          const group = PerformanceCharts.timelineGroup();
          const series = [{label: "Underwater", times: [0, 1, 2, 3], values: [-.1, 0, -.00093, 0]}];
          group.include(series);
          PerformanceCharts.line(chart, series, {group, zero: true,
            format: n => (100 * n).toFixed(0) + "%",
            detailFormat: n => (100 * n).toFixed(4) + "%"});
          window.group = group;
        }""")
        self.assertEqual(self.labels(), ["-10%", "-7.5%", "-5%", "-2.5%", "0%"])
        self.page.evaluate("group.range(1, 3)")
        self.assertEqual(self.labels(), ["-0.1%", "-0.075%", "-0.05%", "-0.025%", "0%"])
        self.page.evaluate("group.select(2, chart)")
        self.assertIn("Underwater  -0.0930%", self.chart.locator(".chart-tip").text_content())
        self.page.evaluate("group.reset()")
        self.assertEqual(self.labels(), ["-10%", "-7.5%", "-5%", "-2.5%", "0%"])

    def test_narrow_offset_preserves_compact_currency_and_source_precision(self):
        self.page.evaluate("""() => {
          const compact = Intl.NumberFormat("en", {style:"currency", currency:"USD",
            notation:"compact", maximumFractionDigits:1});
          PerformanceCharts.line(chart, [{label:"Balance", times:[1,2], values:[1000000,1000000.0093]}],
            {format: compact.format, detailFormat: n => "$" + n.toFixed(4)});
        }""")
        labels = self.labels()
        self.assertEqual(len(labels), 5)
        def dollars(label):
            from decimal import Decimal
            self.assertTrue(label.startswith("$"), label)
            magnitude = {"K": 1000, "M": 1000000}.get(label[-1], 1)
            number = label[1:-1] if magnitude != 1 else label[1:]
            return Decimal(number.replace(",", "")) * magnitude
        self.assertEqual([str(dollars(label).normalize()) for label in labels],
                         ["1E+6", "1000000.0025", "1000000.005", "1000000.0075", "1000000.01"])
        self.chart.press("End")
        self.assertIn("$1000000.0093", self.chart.locator(".timeline-reading").inner_text())

    def test_bars_preserve_fractional_units_and_integer_counts(self):
        self.page.evaluate("""() => PerformanceCharts.bars(chart,
          [{label:"A",value:-.0093,detail:"-0.00930 hours"}, {label:"B",value:0}],
          {format:n => n.toFixed(0) + " hours"})""")
        self.assertEqual(self.labels(), ["-0.01 hours", "-0.0075 hours", "-0.005 hours", "-0.0025 hours", "0 hours"])
        self.chart.locator("[data-bar-index='0']").focus()
        self.assertIn("-0.00930 hours", self.chart.locator(".chart-tip").text_content())
        self.page.evaluate("""() => PerformanceCharts.bars(chart, [{label:"A",value:2}], {countScale:"linear"})""")
        self.assertEqual(self.labels(), ["0", "1", "2"])
        self.page.evaluate("""() => PerformanceCharts.bars(chart, [{label:"A",value:220}], {countScale:"log"})""")
        self.assertEqual(self.labels(), ["0", "1", "10", "100", "220"])

    def test_report_resize_keeps_visible_drawdown_ticks_and_hover(self):
        import json
        from lab.performance.build import ASSET_DIR, DATA_SLOT, SCRIPTS, STYLES

        times = [1704067200000 + i * 86400000 for i in range(3)]
        account = dict(id="s", name="Narrow history", kind="strategy", currency="USD",
                       frequency="daily", periodsPerYear=365, times=times, equity=[100, 99.773, 100])
        data = json.dumps(dict(version=1, title="Axis fixture", series=[account]))
        template = (ASSET_DIR / "template.html").read_text()
        self.page.set_content(template.replace(DATA_SLOT, '<script type="application/json" id="report-data">'
                                               + data + '</script>'))
        for name in STYLES:
            self.page.add_style_tag(path=str(ASSET_DIR / name))
        for name in ("theme.js", *SCRIPTS):
            self.page.add_script_tag(path=str(ASSET_DIR / name))
        chart = self.page.locator("#dd-preview")
        for width in (1440, 375, 1024):
            self.page.set_viewport_size({"width": width, "height": 900})
            self.page.wait_for_function("""() => {
              const chart = document.querySelector("#dd-preview");
              return Math.abs(chart.querySelector("svg").viewBox.baseVal.width - chart.clientWidth) < 2;
            }""")
            ticks = chart.locator('line[stroke-dasharray] + text')
            self.assertEqual(ticks.all_text_contents(), ["-0.3%", "-0.2%", "-0.1%", "0%"])
            self.assertTrue(ticks.evaluate_all("nodes => nodes.every(n => n.getBBox().x >= 0)"))
            chart.press("Home")
            chart.press("ArrowRight")
            self.assertIn("Underwater -0.2%", chart.locator(".timeline-reading").inner_text())

    def test_two_axes_preserve_units_and_share_controls(self):
        self.page.set_viewport_size({"width": 375, "height": 800})
        self.page.evaluate("""() => {
          const times = [10, 20, 30];
          const series = [{times, label:"Use", values:[0, .3, .1]},
            {times, label:"Equity", values:[500, 1000, 800], axis:"right", detailFormat:n => "$"+n},
            {times, label:"Required", values:[0, 300, 80], detailOnly:true, detailFormat:n => "$"+n}];
          const group = PerformanceCharts.timelineGroup();
          group.include(series);
          PerformanceCharts.line(chart, series, {format:n => Math.round(n*100)+"%", rightFormat:String, zero:true, group});
          window.group = group;
        }""")
        self.assertEqual(self.labels()[-1], "30%")
        right = self.chart.locator('text[data-axis="right"]')
        self.assertEqual(right.last.text_content(), "1000")
        self.assertTrue(right.evaluate_all("ns => ns.every(n => n.getBBox().x+n.getBBox().width <= n.ownerSVGElement.viewBox.baseVal.width)"))
        self.assertEqual(self.chart.locator('path[fill="none"]').count(), 2)
        self.assertEqual(self.chart.locator(".chart-actions").count(), 1)
        self.page.evaluate("group.select(20, chart, true)")
        reading = self.chart.locator(".timeline-reading").inner_text()
        for label in ("Pinned", "Use 30%", "Equity $1000", "Required $300"):
            self.assertIn(label, reading)
        self.page.evaluate("group.range(10, 19)")
        self.assertEqual(right.last.text_content(), "600")
