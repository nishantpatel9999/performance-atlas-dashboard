"""Check the scope, policy limits and layout of the offline Overview."""
import os
from pathlib import Path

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


@pytest.fixture(scope="module")
def public_demo(tmp_path_factory):
    # CI checks the exact HTML it will publish.
    path = os.getenv("ATLAS_PUBLIC_DEMO")
    if path:
        return Path(path).resolve()
    return render_bundle(demo_bundle(), tmp_path_factory.mktemp("demo") / "index.html")


@pytest.mark.parametrize("width,theme", [(1440, "light"), (820, "dark"), (320, "dark")])
def test_published_overview_layout(browser, public_demo, width, theme):
    page = browser.new_page(viewport={"width": width, "height": 900}, color_scheme=theme, offline=True)
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    try:
        page.goto(public_demo.as_uri())
        for kind in ("portfolio", "strategy"):
            page.locator(f'#scope [data-kind="{kind}"]').click()
            page.locator('#ranges [data-range="1Y"]').click()
            curve = page.locator("#equity-chart").locator("xpath=ancestor::section[1]")
            summary = page.get_by_role("region", name="Performance summary")
            assert summary.count() == 1
            assert page.locator("[data-reader-summary], [data-portfolio-policy]").count() == 0
            assert not page.locator(".history-context").is_visible()
            assert not page.locator("#report-notes").is_visible()
            expected = ["totalReturn", "cagr", "maxDrawdown", "sharpe", "margin"]
            if kind == "portfolio":
                expected.append("deposits")
            assert summary.locator("[data-metric]").evaluate_all("els => els.map(el => el.dataset.metric)") == expected
            assert summary.locator(".summary-limit").count() == (3 if kind == "portfolio" else 0)
            chart, box = curve.bounding_box(), summary.bounding_box()
            if width > 760:
                assert chart["x"] + chart["width"] <= box["x"] + 1
                assert abs(chart["y"] - box["y"]) <= 1
            else:
                assert chart["y"] + chart["height"] <= box["y"] + 1
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors
    finally:
        page.close()


def test_filtered_risk_and_full_history_limits(browser, tmp_path):
    day = 86_400_000
    times = [i * day for i in range(4)]
    source = dict(id="p", name="Test book", kind="portfolio", currency="USD",
                  frequency="daily", periodsPerYear=252, times=times, equity=[100, 60, 80, 100],
                  evidence=dict(policyHistory=dict(equityBasis="flow_adjusted", limits=dict(maxDrawdownBps=1500, utilizationCapBps=5500))),
                  marginUtilization=dict(marginDiagnostic="Margin", equityDiagnostic="Cash equity",
                                         basis="broker_requirement", sampling="Broker close"),
                  diagnostics=[dict(name="Margin", unit="USD", times=times, values=[70, 59, 20, 18]),
                               dict(name="Cash equity", unit="USD", times=times, values=[100, 60, 80, 100])])
    report = render_bundle(dict(version=1, title="Selected risk", series=[source]), tmp_path / "risk.html")
    page = browser.new_page()
    try:
        page.goto(report.as_uri() + "#overview?portfolio=p&range=Custom&from=1970-01-03&to=1970-01-04")
        summary = page.locator("[data-overview-summary]")
        drawdown = summary.locator('[data-metric="maxDrawdown"]')
        assert drawdown.locator(".kpi-value").inner_text() == "0.00%"
        assert drawdown.locator(".summary-limit").inner_text() == "Full history · 40% / 15% limit · Failed"
        margin = summary.locator('[data-metric="margin"]')
        assert margin.locator(".kpi-value").inner_text() == "25.00%"
        assert margin.locator(".summary-limit").inner_text() == "Full history · 98.3333% / 55% limit · Failed"
        assert summary.locator('[data-metric="deposits"] .kpi-value').inner_text() == "—"
        page.locator('#ranges [data-range="All"]').click()
        assert drawdown.locator(".kpi-value").inner_text() == "-40.00%"
        assert margin.locator(".kpi-value").inner_text() == "98.33%"
        assert "Failed" in margin.locator(".summary-limit").inner_text()
    finally:
        page.close()
