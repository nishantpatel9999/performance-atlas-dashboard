"""Verify the interpretation against synthetic source records in the offline report."""
import os
from datetime import date

import pytest

from lab.performance import render_bundle
from lab.performance.demo import demo_bundle

playwright = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as api:
        instance = api.chromium.launch(executable_path=os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"))
        yield instance
        instance.close()


@pytest.fixture
def page(browser):
    tab = browser.new_page()
    errors = []
    tab.on("pageerror", lambda exc: errors.append(str(exc)))
    yield tab
    tab.close()
    assert not errors


def read(page):
    return page.locator("[data-reader-summary]").inner_text()


def test_all_routes_link_to_evidence_without_losing_selection(page, tmp_path):
    bundle = demo_bundle()
    report = tmp_path / "reader.html"
    render_bundle(bundle, report)
    for kind in ("portfolio", "strategy"):
        series = next(s for s in bundle["series"] if s["kind"] == kind)
        routes = ["drawdowns", "rolling", "calendar", "trades", "explorer", "compare", "evidence"]
        if kind == "portfolio":
            routes.append("activity")
        for route in routes:
            url = f"{report.as_uri()}#{route}?{kind}={series['id']}&range=1Y"
            page.goto(url)
            box = page.locator(f'[data-reader-summary="{route}"]')
            assert series["name"] in box.locator(".reader-scope").inner_text()
            assert len(box.locator(".reader-observation").inner_text()) > 12
            assert box.locator(".reader-disclosure").inner_text()
            button = box.locator("[data-reader-target]")
            selector = button.get_attribute("data-reader-target")
            button.click()
            assert page.locator(selector).first.evaluate("el => el === document.activeElement")
            assert page.url == url


def test_endpoints_index_cash_drawdown_and_trade_filters(page, tmp_path):
    day = 86_400_000
    first = (date(2024, 1, 1) - date(1970, 1, 1)).days * day
    marks = [first + n * day for n in (0, 1, 2, 5)]
    common = dict(currency="USD", frequency="daily", periodsPerYear=365, times=marks)
    portfolio = dict(common, id="p", name="Funded book", kind="portfolio", equity=[100, 200, 150, 180],
                     allocation=dict(version=1, currency="USD", cashModel="pooled", fundingDate="2024-01-01",
                                     startingFunding=100, snapshots=[
                                         dict(date="2024-01-01", cumulativeDeposits=100),
                                         dict(date="2024-01-02", cumulativeDeposits=200),
                                         dict(date="2024-01-06", cumulativeDeposits=900)]))
    strategy = dict(common, id="s", name="Index <A>", kind="strategy", currency="INDEX",
                    equity=[100, 110, 99, 90], trades=[
                        dict(time=marks[1], side="long", pnl=12),
                        dict(time=marks[2], side="short", pnl=-3)],
                    evidence={"tradeCoverage": "partial"})
    report = tmp_path / "cash.html"
    render_bundle(dict(version=1, title="Scope checks", series=[portfolio, strategy]), report)
    scope = "?portfolio=p&range=Custom&from=2024-01-02&to=2024-01-03"
    page.goto(report.as_uri() + "#overview" + scope)
    summary = page.locator("[data-overview-summary]")
    assert summary.locator('[data-metric="totalReturn"] .kpi-value').inner_text() == "+50.00%"
    deposits = summary.locator('[data-metric="deposits"]')
    assert deposits.locator(".kpi-value").inner_text() == "200.00 USD"
    assert "2024-01-02" in deposits.locator(".summary-note").inner_text()
    assert "Full history · $900 /" in deposits.locator(".summary-limit").inner_text()
    page.goto(report.as_uri() + "#drawdowns" + scope)
    value = read(page)
    assert "25.00%" in value and "02 Jan 2024 to 03 Jan 2024" in value
    assert "still below" in value
    page.goto(report.as_uri() + "#overview?strategy=s")
    assert summary.locator('[data-metric="totalReturn"] .kpi-value').inner_text() == "-10.00%"
    assert summary.locator(".summary-limit").count() == 0
    page.goto(report.as_uri() + "#trades?strategy=s")
    assert "9.00 index points" in read(page) and "partial" in read(page)
    page.locator('[data-trade-direction="short"]').click()
    assert "1 dated short close shows -3.00 index points" in read(page)
    page.goto(report.as_uri() + "#calendar?strategy=s")
    assert "no complete month" in read(page)
    page.goto(report.as_uri() + "#rolling?strategy=s")
    assert "No 6-month return" in read(page)
    page.locator("#rolling-window").select_option("3")
    assert "No 3-month return" in read(page)
    page.goto(report.as_uri() + "#explorer?strategy=s")
    assert "-10.00% at the 03 Jan 2024 close" in read(page)
    page.goto(report.as_uri() + "#compare" + scope)
    assert "changed -25.00%" in read(page) and "changed -10.00%" in read(page)
    page.goto(report.as_uri() + "#evidence?strategy=s")
    assert "4 selected equity marks provide 2 valid return observations" in read(page)
    assert "1 missing interval was excluded" in read(page)
    page.goto(report.as_uri() + "#activity" + scope)
    assert "no supplied activity ledger" in read(page)
    page.goto(report.as_uri() + "#overview?strategy=s&range=Custom&from=2024-01-04&to=2024-01-04")
    assert "no equity marks" in read(page)
    assert "%" not in read(page)
    page.goto(report.as_uri() + "#overview?strategy=s&range=Custom&from=2024-01-01&to=2024-01-01")
    assert summary.locator('[data-metric="totalReturn"] .kpi-value').inner_text() == "—"
    page.goto(report.as_uri() + "#overview?strategy=s&range=Custom&from=2024-01-04&to=2024-01-04")
    page.locator("[data-reader-summary]").get_by_role("button", name="Show full history").click()
    assert summary.locator('[data-metric="totalReturn"] .kpi-value').inner_text() == "-10.00%"
