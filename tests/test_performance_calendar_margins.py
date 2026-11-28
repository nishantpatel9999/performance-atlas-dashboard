"""Browser checks for calendar returns and full-history averages on synthetic equity."""
from datetime import date, datetime, timedelta, timezone
import os
from pathlib import Path
import tempfile
import unittest

from lab.performance import render_bundle

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


def timestamp(day):
    return int(datetime(day.year, day.month, day.day, tzinfo=timezone.utc).timestamp() * 1000)


def calendar_history():
    # Each pair is the January and February closing equity. Hold the February
    # value through December. The prior December close funds the January move.
    closes = {2019: (200, 100), 2020: (100, 100), 2021: (120, 120),
              2022: (132, 264), 2023: (290.4, 261.36), 2024: (392.04, None)}
    day = date(2018, 12, 31)
    times, equity = [timestamp(day)], [100]
    while day < date(2024, 1, 15):
        day += timedelta(days=1)
        # Remove one expected day in February and all June marks. July also
        # loses its opening boundary. This market has seven sessions per week.
        if day == date(2022, 2, 12) or (day.year, day.month) == (2022, 6):
            continue
        times.append(timestamp(day))
        equity.append(closes[day.year][0 if day.month == 1 else 1])
    return {"id": "account", "kind": "strategy", "name": "Account", "currency": "USD",
            "frequency": "daily", "periodsPerYear": 365, "times": times, "equity": equity}


@unittest.skipUnless(sync_playwright, "Install Playwright to run browser checks")
class CalendarMarginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        account = calendar_history()
        index = {**account, "id": "index", "name": "Short index history", "kind": "portfolio",
                 "currency": "INDEX", "times": [timestamp(date(2020, 1, d)) for d in (2, 3)],
                 "equity": [10, 25]}
        dest = Path(folder.name) / "calendar.html"
        render_bundle({"version": 1, "title": "Calendar fixture", "series": [account, index]}, dest)
        cls.url = dest.as_uri()
        api = sync_playwright().start()
        cls.addClassCleanup(api.stop)
        cls.browser = api.chromium.launch(executable_path=os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"))
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page(viewport={"width": 1440, "height": 960}, offline=True)
        self.addCleanup(self.page.close)
        self.page.set_default_timeout(3500)
        self.page.goto(self.url)
        self.page.locator('#scope [data-kind="strategy"]').click()
        self.heat = self.page.locator(".heat")

    def view(self, name):
        if self.page.locator("#open-navigation").is_visible():
            self.page.locator("#open-navigation").click()
        self.page.locator(f'#navigation [data-view="{name}"]').click()

    def assert_structure(self, years):
        self.assertEqual(self.heat.locator("thead th").last.inner_text(), "Year return")
        rows = self.heat.locator("tbody tr")
        self.assertEqual(rows.locator("th").all_inner_texts(), list(map(str, years)))
        for row, year in zip(rows.all(), years):
            cells = row.locator("td")
            self.assertEqual(cells.evaluate_all("cs => cs.slice(0, -1).map(c => c.dataset.month)"),
                             [f"{year}-{month:02}" for month in range(1, 13)])
            self.assertEqual(cells.last.get_attribute("data-year-return"), str(year))
        footer = self.heat.locator("tfoot tr")
        self.assertEqual(footer.locator("th").inner_text(), "Average")
        cells = footer.locator("td")
        self.assertEqual(cells.evaluate_all("cs => cs.slice(0, -1).map(c => c.dataset.monthAverage)"),
                         list(map(str, range(1, 13))))
        self.assertIsNotNone(cells.last.get_attribute("data-year-average"))

    def assert_return(self, cell, expected):
        self.assertAlmostEqual(float(cell.get_attribute("data-return")), expected)
        label = cell.locator(".heat-value")
        self.assertTrue(label.is_visible())
        text = label.inner_text().replace("−", "-")
        self.assertTrue(text.endswith("%"), text)
        self.assertAlmostEqual(float(text[:-1]), expected * 100, delta=.0050001)

    def assert_amount(self, cell, amount):
        self.assertAlmostEqual(float(cell.get_attribute("data-amount")), amount)
        small = cell.locator("small")
        self.assertTrue(small.is_visible())
        first = cell.locator(".heat-value").bounding_box()
        self.assertGreaterEqual(small.bounding_box()["y"], first["y"] + first["height"] - 1)
        text = small.inner_text().replace("−", "-").replace(",", "")
        self.assertEqual(float(text.split()[0]), round(amount, 2))

    def assert_year(self, year, expected, coverage, amount=None):
        cell = self.heat.locator(f'tbody td[data-year-return="{year}"]')
        self.assert_return(cell, expected)
        self.assertEqual(cell.get_attribute("data-coverage"), coverage)
        if amount is not None:
            self.assert_amount(cell, amount)
        return cell

    def assert_average(self, selector, value, count, amount=None):
        cell = self.heat.locator("tfoot td" + selector)
        self.assertEqual(float(cell.get_attribute("data-count")), count)
        if count == 0:
            self.assertEqual(cell.inner_text().strip(), "—")
            self.assertIsNone(cell.get_attribute("data-return"))
        else:
            self.assert_return(cell, value)
            if amount is not None and cell.locator("small").count():
                self.assert_amount(cell, amount)

    def assert_account_averages(self):
        # 2024 January is partial. 2022 February has a measurable gain and a
        # missing day. Neither belongs in its month mean or the complete-year mean.
        self.assert_average('[data-month-average="1"]', (1 + 0 + .2 + .1 + .1) / 5, 5, 31.68)
        self.assert_average('[data-month-average="2"]', (-.5 + 0 + 0 - .1) / 4, 4, -32.26)
        for month in range(3, 13):
            self.assert_average(f'[data-month-average="{month}"]', 0, 4 if month in (6, 7) else 5, 0)
        self.assert_average("[data-year-average]", (0 + 0 + .2 - .01) / 4, 4, 4.34)

    def assert_month_detail(self, month, percent, amount, coverage):
        detail = self.page.locator("#selected-month-detail")
        self.assertTrue(detail.is_visible())
        self.assertEqual(detail.get_by_role("heading").inner_text(), month)
        values = {dt.inner_text(): dt.locator("+ dd").inner_text() for dt in detail.locator("dt").all()}
        self.assertEqual(values["Monthly return"], percent)
        self.assertEqual(values["Change in equity"], amount)
        self.assertEqual(values["Coverage"], coverage)
        return values

    def test_keyboard_month_selection_survives_navigation_and_reconciles_a_date_filter(self):
        self.page.get_by_role("region", name="Monthly returns by year").focus()
        self.page.keyboard.press("Tab")
        self.assertEqual(self.page.locator(":focus").get_attribute("data-month-choice"), "2024-01")
        self.page.keyboard.press("Space")
        self.assert_month_detail("January 2024", "+50.00%", "130.68 USD", "Partial month")
        button = self.heat.get_by_role("button", name="Feb 2022", exact=False)
        button.focus()
        button.press("Enter")
        self.assertEqual(button.get_attribute("aria-pressed"), "true")
        self.assertTrue(button.evaluate("b => b === document.activeElement"))
        values = self.assert_month_detail("February 2022", "+100.00%", "132.00 USD", "Missing observations")
        self.assertEqual(values["Valuation dates (UTC)"], "31 Jan 2022 – 28 Feb 2022")

        self.page.locator('.calendar-preview [data-jump="calendar"]').click()
        self.assert_month_detail("February 2022", "+100.00%", "132.00 USD", "Missing observations")
        self.heat.get_by_role("button", name="Jun 2022", exact=False).press("Space")
        self.assert_month_detail("June 2022", "Unavailable", "Unavailable", "No recorded marks")
        self.assertEqual(self.heat.locator('button[aria-pressed="true"]').count(), 1)
        self.page.locator('[data-range="Custom"]').click()
        self.page.locator("#date-from").fill("2023-02-01")
        self.page.locator("#date-to").fill("2023-02-28")
        self.page.get_by_role("button", name="Apply settings").click()
        self.assert_month_detail("February 2023", "-10.00%", "-29.04 USD", "Full month")

    def test_tap_flat_month_and_switch_to_index_portfolio(self):
        self.page = self.browser.new_page(viewport={"width": 375, "height": 812}, has_touch=True, offline=True)
        self.addCleanup(self.page.close)
        self.page.goto(self.url)
        self.page.locator('#scope [data-kind="strategy"]').tap()
        self.view("calendar")
        self.heat = self.page.locator(".heat")
        self.heat.get_by_role("button", name="Mar 2022", exact=False).tap()
        self.assert_month_detail("March 2022", "0.00%", "0.00 USD", "Full month")
        self.page.locator('#scope [data-kind="portfolio"]').tap()
        self.assert_month_detail("January 2020", "+150.00%", "15.00 index points", "Partial month")
        self.assertEqual(self.heat.locator('button[aria-pressed="true"]').count(), 1)
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 375)

    def test_overview_jump_opens_one_responsive_annual_history(self):
        self.assertEqual(self.page.locator("#annual-preview, #annual-chart").count(), 0)
        jump = self.page.get_by_role("button", name="View all years", exact=True)
        jump.press("Enter")
        self.assertEqual(self.page.locator(":focus").inner_text(), "Year-by-year performance")
        self.assertEqual(self.page.get_by_role("heading", name="Annual returns", exact=True).count(), 0)
        chart = self.page.locator("#annual-chart")
        self.assertEqual(chart.count(), 1)
        summaries = chart.locator("summary")
        expected = [
            ("2024", "+50.00%", "Partial year"), ("2023", "-1.00%", "Full year"),
            ("2022", "+120.00%", "Missing observations"), ("2021", "+20.00%", "Full year"),
            ("2020", "0.00%", "Full year"), ("2019", "0.00%", "Full year"),
            ("2018", "Unavailable", "No measured return"),
        ]
        for width in (320, 768, 1440):
            with self.subTest(width=width):
                self.page.set_viewport_size({"width": width, "height": 850})
                self.assertEqual(summaries.count(), len(expected))
                for summary, (year, value, coverage) in zip(summaries.all(), expected):
                    for label in (year, value, coverage):
                        item = summary.get_by_text(label, exact=True)
                        self.assertTrue(item.is_visible())
                        self.assertTrue(item.evaluate("""el => {
                            const box = el.getBoundingClientRect();
                            return box.left >= 0 && box.right <= innerWidth &&
                                el.scrollWidth <= el.clientWidth + 1 && el.scrollHeight <= el.clientHeight + 1;
                        }"""))
                self.assertLessEqual(chart.evaluate("el => el.scrollWidth - el.clientWidth"), 1)
        year = summaries.filter(has_text="2023")
        year.press("Space")
        details = chart.locator("details[open]")
        self.assertIn("Maximum drawdown", details.inner_text())
        self.assertIn("Sharpe ratio", details.inner_text())
        self.assertIn("-10.00%", details.get_by_role("row", name="Feb 2023 -10.00% Full month").inner_text())

    def test_long_history_keeps_data_gaps_and_small_returns_visible_on_a_phone(self):
        years = [year for year in range(2000, 2025) if year != 2007]
        series = {"id": "long", "name": "Long history", "kind": "portfolio", "currency": "USD",
                  "frequency": "monthly", "periodsPerYear": 12,
                  "times": [timestamp(date(year, 6, day)) for year in years for day in (1, 30)],
                  "equity": [value for year in years for value in (100, 100.003125)]}
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "annual.html"
            render_bundle({"version": 1, "title": "Long history", "series": [series]}, report)
            self.page.set_viewport_size({"width": 320, "height": 740})
            self.page.goto(report.as_uri())
            self.page.get_by_role("button", name="View all years", exact=True).click()
            chart = self.page.locator("#annual-chart")
            self.assertEqual(chart.locator(".year-label strong").all_inner_texts(),
                             [str(year) for year in range(2024, 1999, -1)])
            self.assertTrue(chart.get_by_label("2007, Unavailable, No measured return", exact=True).is_visible())
            first = chart.locator("summary").last
            self.assertIn("+0.003%", first.inner_text())
            first.press("Enter")
            details = chart.locator("details[open]")
            precise = details.get_by_text("Unrounded return", exact=True).locator("+ dd").inner_text()
            self.assertAlmostEqual(float(precise.removesuffix("%")), .003125, places=12)

    def test_full_history_and_overview_cutoff(self):
        for view in ("overview", "calendar"):
            with self.subTest(view=view):
                self.view(view)
                self.assert_structure(range(2024, 2020 if view == "overview" else 2018, -1))
                self.assert_year(2024, .5, "partial")
                if view == "calendar":
                    self.assert_year(2019, 0, "full", 0)
                self.assert_year(2022, 1.2, "gap", 144 if view == "calendar" else None)
                # January +10% followed by February -10% loses 1% for the year.
                self.assert_year(2023, -.01, "full", -2.64 if view == "calendar" else None)
                self.assertEqual(self.heat.locator('[data-month="2022-06"]').inner_text(), "—")
                self.assert_account_averages()

    def test_filtered_endpoints_keep_original_averages(self):
        self.page.locator('[data-range="Custom"]').click()
        self.page.locator("#date-from").fill("2023-02-01")
        self.page.locator("#date-to").fill("2023-02-28")
        self.page.get_by_role("button", name="Apply settings").click()
        for view in ("overview", "calendar"):
            with self.subTest(view=view):
                self.view(view)
                self.assert_structure([2023])
                self.assert_year(2023, -.1, "partial", -29.04 if view == "calendar" else None)
                if view == "calendar":
                    year = self.page.locator("#annual-chart summary")
                    self.assertEqual(year.count(), 1)
                    for label in ("2023", "-10.00%", "Partial year"):
                        self.assertTrue(year.get_by_text(label, exact=True).is_visible())
                self.assert_account_averages()

    def test_index_portfolio_and_empty_averages_on_a_small_screen(self):
        self.page.locator('#scope [data-kind="portfolio"]').click()
        self.page.set_viewport_size({"width": 320, "height": 740})
        self.view("calendar")
        self.assert_structure([2020])
        cell = self.assert_year(2020, 1.5, "partial", 15)
        self.assertIn("index points", cell.get_attribute("aria-label").lower())
        for month in range(1, 13):
            self.assert_average(f'[data-month-average="{month}"]', None, 0)
        self.assert_average("[data-year-average]", None, 0)
        cell.scroll_into_view_if_needed()
        bounds = cell.bounding_box()
        self.assertGreaterEqual(bounds["x"], -1)
        self.assertLessEqual(bounds["x"] + bounds["width"], 321)
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 321)
