---
name: performance-atlas-report
description: Build, audit, or update an interactive Performance Atlas HTML report for saved strategy and portfolio histories. Use for equity, calendar returns, drawdown, distributions, portfolio activity, or margin drill-down.
---

# Build and verify a performance report

## Select the release

If this operation already resolved a GitHub revision, open its immutable `skill_url`. If you are reading that copy now, use its revision as `FULL_SHA` and continue with the report. The next separate build starts a new lookup.

For a new build or rebuild without a pin for this operation, fetch the standalone launcher and resolve the current `main` head once. Start here even when using an installed skill or a saved project pin.

```sh
curl -fsSL https://raw.githubusercontent.com/nishantpatel9999/performance-atlas-dashboard/refs/heads/main/scripts/atlas_release.py -o atlas_release.py
python atlas_release.py resolve
```

Read the skill at the returned immutable `skill_url` and continue at **Report scope**. Use the resolved 40-character `revision` for `FULL_SHA` below and for all checks in this operation. Read linked guides at that revision. If GitHub is unavailable, report that latest could not be verified. Use a historical revision only for explicitly requested reproduction. Finished HTML remains readable offline.

Use project-relative or absolute paths. GitHub supplies only public release files. Process private inputs locally. Deliver the verified offline HTML. When private Tailscale hosting is available and configured, also serve the report and give the reader a verified private HTTPS link. An explicit offline-only request takes precedence.

## Report scope

- Put every requested portfolio from the same project in one report. Give each one an option in the same **Portfolio** dropdown. If the user requests hosting, give them one website address.
- For a request for links to each portfolio, use links to selections in the shared site when available. Create separate reports only if the user requests separate deliverables or access rules require them.
- Give each portfolio a unique ID. Reuse a strategy ID when the source history and measurements are identical. Use a distinct ID for a strategy version with different sizing, equity, trades or costs. Link each portfolio to its exact member histories and evidence.
- For a portfolio of futures strategies, state its funding model, capital step per contract and margin evidence, applying [the portfolio sizing guide](../../../docs/portfolio-sizing.md). Record the sizing inputs: dated margin source, per-contract drawdown and daily profit-and-loss variation. Record the source of each assumption and any tighter policy. A portfolio without sizing records is missing inputs; name what is missing and which results that affects.

For an explicitly named capital-step budget benchmark, verify the [construction decision](../../../docs/portfolio-sizing.md#construct-an-equal-target-futures-portfolio) before reporting its weights. Reconcile 1/N targets and achieved sizing shares to the complete dated member list. Use each member's own order requirement, integer or fractional policy and costs. Reconcile shared funding, combined drawdown and the highest same-time margin/equity ratio. A fixed rule has no optimizer objective. For a search, name its objective, bounds and rejected candidates. Run the pinned launcher's `equal-target` command for a supported fixed-size construction and check the saved `evidence.equalTarget` against the receipt. For other replays use the dated source equivalent. Identify paper-only, blocked and missing results explicitly.

For every portfolio, check the hard 20% combined drawdown, 80% same-time required margin/equity and USD $300,000 cumulative external deposit limits, including opening funding. Withdrawals leave deposit headroom unchanged and trading gains can take equity above the limit on deposits. Apply any tighter limit. Identify actual breaches and mark missing intraday or broker evidence unverified, even if the settlement replay passes. Withhold a full pass while coverage is incomplete.

For book selection, follow the [ordered desk workflow](../../../docs/research-to-report.md#portfolio-selection-workflow) and [selection input guide](../../../docs/portfolio-selection-input.md). Run `python -m lab.portfolio_selection INPUT.json` from the pinned Atlas source root. Compare the precomputed group portfolio replays. Verify the funnel dispositions and dates, fit and longer replay windows, shortlist or generated search coverage, selected vector, gated alternatives and equal-capital control. Set `portfolioSelectionFile` to the original selection input or receipt. Reconcile the selected history to the source. Match funded allowances after reserve, whole quantities, deployed capital and unused cash. Check net growth, drawdown, smoothness, correlation and economic-family concentration against the receipt. Show the effect of removing or capping the dominant member or family. Check matched peak margin/equity separately from ranking preferences. Label the recommendation research-only. If no book qualifies, report the status and evidence gaps.

Use the following report path for an explicitly requested sizing study. The existing `sizing-search` utility ranks deployed cash or mean utilization under its chosen equality basis.

Build the selected portfolio from its source input. Follow [Run the search and activate it in a report](../../../docs/portfolio-sizing.md#run-the-search-and-activate-it-in-a-report). Set `sizingSearchFile` on the portfolio series to the original search input and set `periodsPerYear` explicitly. The builder runs the search and replays the selected quantities. Check its status, coverage, objective, equality basis, selected lots, marked equity and required margin against the source and CLI receipt. Check the dated sources for the permitted minimum, increment and cap of each member. Show a single permitted mix as fixed-only. Identify any separate volatility cap only if the mandate specifies one. For `maximize_assigned_equity`, reconcile deployed cash and the residual to the opening pool. For `maximize_mean_utilization`, reconcile the arithmetic mean of the matched settlement ratios. A nonselection fails the build. Report its CLI status and diagnostic. A fixed baseline can use `series.evidence.sizingNotice` to name its rule. For later observations, add `sizingHoldoutFile` alongside `sizingSearchFile`. Compare the frozen selection and baseline on matched held-out records, including any breaches. Label assigned equity, step budgets, standalone risk and combined drawdown with their units and denominators.

Follow the [research and portfolio acceptance guide](../../../docs/research-to-report.md) for native and imported histories. Record which evidence is available at each stage.

Before building, inspect portfolio admissions, budget and contract schedules, account funding,
and timestamped positions. Supply each portfolio's [capital and contracts](../../../docs/performance.md#capital-and-contracts)
from these records. Reconcile starting cash, cumulative deposits, member budgets, configured lots,
and peak simultaneous gross contracts separately. In Overview, check the amounts and the peak
date against the source. Repeat for another portfolio and a shorter date range. Use the available
evidence for each figure and identify missing observations.

## Build and check

For large reports, `python atlas_release.py --revision FULL_SHA batch STEPS.json` reuses one verified snapshot for all strategies and checks. The optional batch takes a local JSON array of argument lists. Each list starts with `"build"`, `"verify-calendar"`, `"evidence"` or `"equal-target"`.

1. Identify the source for each strategy, portfolio and benchmark. Record the funding mark, currency, session clock, date range, sampling frequency and cost basis. Keep account equity, paper allocations and price proxies identifiable throughout the report. Retain raw marks and evidence for each calculated figure.
2. Add all portfolio and linked strategy records to the same `series` array. Use actual portfolio equity or reconciled member contributions for each portfolio. Build with `python atlas_release.py --revision FULL_SHA build --config CONFIG --output HTML`. For native research-pipeline runs, load the pinned engine with the actual project's data root. Check the resolved vault and saved-run paths against the [reporting guide](../../../docs/performance.md#native-research-pipeline-runs).
3. Derive an independent reference from each source ledger. A monthly return uses the change relative to the opening equity. Link cash-flow-adjusted returns when the account has deposits or withdrawals. Check first funding, partial periods, missing observations and a true zero. Reconcile the Year return column to the year’s actual opening and closing equity. For each Average cell, verify the arithmetic mean, account-unit change and sample count across complete matching periods in the full series. Include measured zeroes. Exclude incomplete periods and gaps. Repeat with a date filter and on the four-year Overview preview.

For trade expectancy, supply each dated trade's net P&L and sourced return fraction or positive capital base. Verify the percentage on a filtered range. If only marked cash equity is available, follow the [account impact fallback](../../../docs/performance.md#trade-return-inputs) and check its source, entry-date coverage and units. An index, margin requirement or sizing budget cannot serve as cash account equity.
4. Run `python atlas_release.py --revision FULL_SHA verify-calendar --html HTML --expected CSV --receipt RECEIPT`. Use an independent CSV with columns `series_id,month,return_fraction`. This opens both monthly calendars for every interactive series. Check visible signed percentages, declared units and the calendar export. For a hosted report, add `--url` with its address to verify the delivered bytes. The [acceptance guide](../../../docs/report-coverage.md#verify-the-monthly-returns-a-reader-sees) includes a ready-to-run synthetic reference.
5. In Metric explorer, show every measure and source diagnostic together. Change the common rolling window. In a skewed distribution switch between linear and logarithmic count axes. Confirm the bar labels and exports preserve the original observations.
6. For a portfolio with activity data, zoom around a spike, select a region, and pin a date. Reconcile the named strategies, instruments, and intraday contributors with the underlying records. Compare the timestamped intraday line with the closing requirement in USD. Record broker measurements, dated schedule estimates and later-schedule scenarios with their own labels. Identify missing timestamps, contract expiries, or margin data wherever they affect the result.
7. Generate and check an evidence file for each strategy and portfolio. Use `python atlas_release.py --revision FULL_SHA evidence --html HTML --series ID --out FILE`, then repeat with `--check FILE` in place of `--out FILE`.
   Compare `provenance.report_build` in the evidence with **Build details** in the report. Check the full revision and `YYYY.MM.DD+<first 12 SHA>` version. The UTC committer date determines the release date. `built_utc` records report generation. The ledger dates determine data coverage. A legacy report without identity has an unknown release.
8. Select each requested portfolio in the same dropdown. Verify its equity, members, trades, evidence and any available margin details. On a phone, open the strategy picker and check its count against the available strategies. Swipe a list longer than the screen, select its last entry, and confirm the current view shows that history. Reopen and dismiss it without changing the selection. Repeat on the hosted site if applicable. Check a custom date range, keyboard navigation, and light and dark themes. Report the source coverage and any values that remain unknown.

## Deliver the client report

1. Review the first screen as the recipient. Show the selected portfolio or strategy, the time period and the result. Put the equity chart and the important loss in reach. Show material limits, such as a simulated history or a gap that changes the result, beside the figure they qualify. Keep source records and test settings in the research details.
2. Inspect a gain, a loss and a missing observation with a pointer, keyboard and touch. Change the selection and confirm the plotted point, date, units and reading agree. Verify that selecting a month or a trade direction updates the corresponding result. Repeat in a narrow viewport and both themes.
3. Check for an installed Tailscale CLI, then inspect `tailscale status --json` and `tailscale serve status --json`. Use the project's existing private HTTPS route when available. If the tailnet is connected and Serve is configured, serve the finished HTML even when the report was built from local inputs. For a new project, use a distinct unused route or port. Preserve existing sites and their bookmarks. On hosts that support file targets, serve only the report file. Where file targets are unavailable, serve only the report from a persistent loopback service. Use private Serve; keep Funnel disabled for the chosen endpoint.
4. Open the private URL as a reader and check the report title, release, portfolio and strategy selection. Verify the final HTML URL against the built HTML with `verify-calendar --url` or a streaming SHA-256 comparison. On a site with a landing page, also open the landing URL in a browser and follow its redirect. Include the working private link in the delivery message. Keep machine names, client reports and private URLs out of the public repository. If private serving is unavailable, give the verified local file and the specific reason.

For each portfolio and strategy, check the six Overview statistics in the built
HTML after changing the date range. Check the peak margin ratio against margin
and equity at the same mark. Show average closes per complete calendar month,
average drawdown across observed marks, mean complete calendar-year growth,
net closed-trade win rate, and mean net trade return in percent. Expand each
card to verify its denominator, coverage and source. Show missing trade capital
as unavailable. Keep dollar expectancy separate. Follow the input examples in
[Overview measures](../../../docs/performance.md#overview-measures).

When margin and equity are available, verify one combined Overview chart on desktop and mobile. Check the left percentage scale, the separate right account-currency scale, and the required margin amount at a pinned timestamp. Reconcile the percentage to margin divided by equity at that timestamp after zooming.

## Quarterly portfolio rebalancing

For a quarterly reinvestment mandate, run the [walk-forward quarterly replay](../../../docs/quarterly-rebalancing.md). Use the last known account equity and pre-decision evidence to set the next quarter’s whole-contract sizes. Reconcile holdings, costs, margin, drawdown and external funding across quarter boundaries. Use `quarterlyRebalanceFile` to show the verified schedule and compounded account history in Overview.
