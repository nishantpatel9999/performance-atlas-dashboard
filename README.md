# Performance Atlas Dashboard

Performance Atlas is a systematic trading research and reporting toolkit. It takes a strategy idea through data checks, backtesting, review, and portfolio construction. It also turns saved results from other backtest engines into interactive reports.

[Open the demo](https://raw.githack.com/nishantpatel9999/performance-atlas-dashboard/main/examples/performance/report.html) · [Build a report](#build-a-report) · [Copy the AI agent prompt](#create-a-report-with-an-ai-agent) · [Research a strategy](#research-a-strategy) · [Size a portfolio](#construct-and-size-a-portfolio)

![Portfolio overview with an equity curve, return, risk, and capital details](docs/performance-preview.png)

## Start here

| What you have | Where to start |
| --- | --- |
| You want to see the dashboard | [Explore the synthetic demo](#explore-the-dashboard). |
| You have saved backtest, paper, or live results | [Build a report](#build-a-report) or [give the task to an AI agent](#create-a-report-with-an-ai-agent). |
| You have a strategy idea to test | [Follow the research workflow](#research-a-strategy). |
| You have tested strategies to combine | [Construct and size a portfolio](#construct-and-size-a-portfolio). |
| Someone sent you a report | Open the HTML file in your browser. Check **Evidence and methods** for data sources and **Build details** for the report version. |

## Explore the dashboard

Choose **Portfolio** or **Strategy**, select a name, and set the date range. Open **Find** (Ctrl+K or Command+K) to jump to a chart on the current page, another report page, or a named strategy. Overview shows the equity curve beside the performance summary. Portfolio limits use the full history. Open Evidence and methods for the policy records. On a phone, use the navigation menu to change views. The [demo](https://raw.githack.com/nishantpatel9999/performance-atlas-dashboard/main/examples/performance/report.html) uses synthetic results for four strategies, a funded portfolio, and a benchmark. For offline viewing, download the [standalone HTML](https://raw.githubusercontent.com/nishantpatel9999/performance-atlas-dashboard/main/examples/performance/report.html).

| View | What you can see |
| --- | --- |
| **Overview** | Equity, total return, compound annual growth rate (CAGR), Sharpe, and maximum drawdown. For portfolios with the necessary records, review funding, strategy budgets, contract counts, and margin utilization alongside account equity. |
| **Drawdowns and rolling metrics** | Losses from prior peaks, recovery times, and trailing return, volatility, Sharpe, Sortino, Calmar, and maximum drawdown. |
| **Calendar returns** | Signed monthly returns, a compounded return for each year, and an average for each calendar month across complete matching periods. |
| **Trades and costs** | Win rate, expectancy, profit factor, streaks, holding times, concentration, and recorded costs. |
| **Activity and margin** | Strategy counts and, when supplied, intraday and overnight margin. Zoom and select a date or timestamp to inspect the strategies and contracts contributing to a spike. |
| **Metric explorer** | Measures, source diagnostics, and distributions on one page. Change the shared rolling window or use a logarithmic count scale for skewed distributions. |
| **Comparisons** | Benchmarks, correlations with matched observation counts, construction weights, and member contributions. |
| **Evidence and methods** | Data sources, gaps, accounting assumptions, and research-test coverage. |

In **Capital and contracts**, a strategy's sizing budget sets its permitted size. In a shared cash pool, several strategies can use the same funds at different times. Compare planned contracts with the number open at one time. Try the [capital and contracts example](https://raw.githack.com/nishantpatel9999/performance-atlas-dashboard/main/examples/performance/capital-and-contracts.html).

The dashboard supports system, light, and dark themes, keyboard navigation, and a searchable glossary. Select an underlined term to see its definition. Use the page's export control to download the displayed data.

<details>
<summary>Calendar, drawdown, and activity screenshots</summary>

| Calendar returns | Drawdowns |
| --- | --- |
| ![Monthly and yearly returns with calendar-month averages](docs/calendar-preview.png) | ![Drawdown depth, duration, and recovery](docs/drawdowns-preview.png) |

![Strategy counts and margin requirements with a date drill-down](docs/margin-preview.png)

</details>

## Build a report

The portable builder uses the Python 3.12+ standard library. Use the research environment for native backtest runs. Both paths produce the same standalone HTML format. [Inputs and native runs](docs/performance.md)

1. Download the [example manifest](examples/performance/report.json) and its referenced files from the [example folder](examples/performance/). Adapt the manifest to your records. Give each portfolio, strategy, and benchmark a unique ID. Specify currency, sampling frequency, and periods per year.
2. Supply equity or dated net profit and loss records. For a portfolio, use actual portfolio equity or reconcile the member contributions. Include cash flows where applicable. Add trades, benchmarks, sizing, positions, and margin files where you have records. Remove references to optional files you do not supply.
3. Download the standalone launcher in your project directory. Resolve the current release once for this build.

   ```sh
   curl -fsSL https://raw.githubusercontent.com/nishantpatel9999/performance-atlas-dashboard/refs/heads/main/scripts/atlas_release.py -o atlas_release.py
   python atlas_release.py resolve
   ```

4. Replace `FULL_SHA` with the 40-character `revision` returned by the launcher. Replace `CONFIG.json` with your manifest path. Build and open the HTML.

   ```sh
   python atlas_release.py --revision FULL_SHA build --config CONFIG.json --output results/performance-atlas/report.html
   ```

   To generate the synthetic demo yourself, use `build --demo --output results/performance-atlas/demo.html` with the same launcher and revision.

5. Check ending equity and maximum drawdown against the source records. Verify the visible calendar against independently calculated monthly returns. Generate and check an evidence file for each portfolio and strategy. [Verification commands and acceptance checks](docs/report-coverage.md)

**Build identity.** Each report records the full Git revision, the UTC build time, and a version in the form `YYYY.MM.DD+<first 12 SHA characters>`. Find them in **Build details** and the evidence manifest. Use the recorded revision to reproduce a saved report.

**Delivery.** The HTML contains the underlying data and source metadata. Share only approved reports. When the project has private Tailscale Serve configured, verify the hosted copy and include its private HTTPS link. [Private delivery](docs/performance.md#deliver-a-private-report-with-tailscale)

<a name="the-research-pipeline"></a>

## Quarterly portfolio rebalancing

For a quarterly reinvestment mandate, run the [walk-forward quarterly replay](docs/quarterly-rebalancing.md). Use the last known account equity and pre-decision evidence to set the next quarter’s whole-contract sizes. Reconcile holdings, costs, margin, drawdown and external funding across quarter boundaries. Use `quarterlyRebalanceFile` to show the verified schedule and compounded account history in Overview.

## Research a strategy

Performance Atlas is a fork of [Quantreo/ai-quant-pod](https://github.com/Quantreo/ai-quant-pod). It retains Quantreo's research workflow. The roles and procedures live under `.claude/`. The [research vault](vault/README.md) holds the notes, decisions, and run history.

1. **Read and propose.** The scout and reader turn sources into technique cards. The ideator and economist turn a theme into a testable strategy. Write the expected behavior and the first set of rules before coding.
2. **Check data and run the backtest.** Check the inputs. Implement the rules and run the training and validation stages. Save and log every trial, including failed ones.
3. **Review and test.** The analyst and red team challenge the result. Freeze the rules and wait for user approval before opening the sealed out-of-sample test. Run the approved test once.
4. **Report and decide.** Publish the findings and evidence. The portfolio manager reviews fit, correlations, exposures, and stress results. The owner decides entries, exits, and weights in the monthly review.

[Research roles and house rules](CLAUDE.md) · [Worked case studies](case-studies/README.md) · [Research-to-report acceptance](docs/research-to-report.md)

<a name="portfolio-construction-and-sizing"></a>

## Construct and size a portfolio

1. Trace each strategy from its hypothesis through its disposition. Record why it is eligible, paper-only, or excluded. Freeze the portfolio mandate, economic families, permitted quantities, fit window, and final selection cutoff before comparing groups. Keep the holdout sealed.
2. Replay competing groups on the same funded account. Include an equal-capital comparator. Divide opening cash after the common reserve equally among its named strategies. Fit whole orders within each allowance and retain the unused cash. Challenge a concentrated proposal by removing the dominant member or family and replaying a diversified alternative.
3. Run the selection command below from the Atlas source root. To generate combinations, set `"search": {"maxEvaluations": 80}` (or another positive budget) and omit `candidates`. The search can omit a member or use one of its documented quantities. Alternatively, supply an explicit `candidates` shortlist. Compare precomputed group portfolio replays on matched assumptions and dates.
4. Apply the limits below to each combined book over the fit window and the longer pre-holdout replay. Rank feasible candidates on net growth, drawdown, smoothness, correlation and family concentration with the declared weights. Report coverage, rejections and differences from equal capital. Peak margin utilization tests a ceiling. High average utilization or cash deployment alone establishes no growth advantage.
5. Give the owner a research comparison. A later evaluation uses frozen membership and quantities. The owner decides which book, if any, to fund in the monthly review.

```sh
python -m lab.portfolio_selection INPUT.json
```

For a first run, generate a synthetic input with `python examples/performance/make_selection_example.py > INPUT.json` before running the command. For a project review, use the dated project records. The [input guide and executable example](docs/portfolio-selection-input.md) describe the records. The [desk workflow](docs/research-to-report.md#portfolio-selection-workflow) identifies who supplies them.

For account-level selection, apply the tighter portfolio profile on both the sizing window and the longer historical replay. Cap portfolio drawdown at 15% and peak required margin at 40% of opening cash. Also check concurrent margin against 80% of marked equity, gross deposits against $300,000, pooled reserves and positive portfolio profit after doubling trading costs. A stricter mandate takes precedence. Use individual strategy metrics as inputs and diagnostics. A standalone drawdown can exceed the portfolio limit while its contribution reduces combined risk.

Rank surviving mixes by compound annual growth (or mean complete-calendar-year return when specified), smaller drawdowns, lower variability of portfolio returns, lower correlation of strategy results, and lower concentration by economic market. The default gives each preference equal weight. State the chosen trade-off and show the equal-capital control on the same dates.

| Portfolio limit | Hard maximum |
| --- | ---: |
| Peak-to-trough drawdown on combined equity adjusted for cash flows | 20% |
| Required margin divided by account equity at the same time | 80% |
| Cumulative external deposits, including starting funding | USD $300,000 |

The published example reports and their evidence files record the earlier 75% firm policy. Use the dated source inputs for a new assessment under the 80% policy. Apply any tighter operating limits. Withdrawals leave deposit headroom unchanged. Trading gains can take account equity above $300,000. Check applicable broker and regulatory requirements. Mark missing evidence as **unverified**. Settlement observations establish results only at the times they cover.

For an explicit deployment or margin study, `sizing-search` ranks allocations by `maximize_assigned_equity` or `maximize_mean_utilization`. Its receipt measures the requested sizing objective. A fixed capital-step budget is a separate benchmark.

[Interactive sizing example](https://raw.githack.com/nishantpatel9999/performance-atlas-dashboard/main/examples/performance/sizing-report.html) · [Sizing inputs](examples/performance/sizing-search.json) · [Whole-contract search](docs/portfolio-sizing.md#optimize-a-whole-contract-portfolio) · [Capital-step benchmark](docs/portfolio-sizing.md#construct-an-equal-target-futures-portfolio)

## Create a report with an AI agent

Copy the prompt into an agent that can read your files and run commands. Replace the bracketed fields with your paths.

```text
Build an interactive Performance Atlas report from [project folder or saved
results]. Save it to [output folder, default results/performance-atlas/].

1. Resolve one release for this build.
   curl -fsSL https://raw.githubusercontent.com/nishantpatel9999/performance-atlas-dashboard/refs/heads/main/scripts/atlas_release.py -o atlas_release.py
   python atlas_release.py resolve

   Use the returned 40-character revision as FULL_SHA. Read the immutable
   skill_url and these files at that same GitHub revision:
   docs/performance.md, docs/report-coverage.md, docs/research-to-report.md,
   and docs/portfolio-sizing.md. Start a new lookup for each separate build.
   If lookup fails, report that the latest release is unverified. Use a
   historical pin only if I ask to reproduce an earlier report.

2. Verify the inputs.
   Identify every portfolio, member, benchmark, date range, account currency,
   funding flow, session clock, sampling frequency, and cost basis.
   Distinguish live, paper, and backtest records. Label training, validation,
   and out-of-sample dates. Keep unopened tests sealed.
   Use actual portfolio equity or reconcile the member contributions.
   For native research runs, also read CLAUDE.md and vault/README.md.
   Use the pinned engine with my project's data root and saved runs.
   Follow the data-check, analyze-backtest, strategy-report, and
   portfolio-manager procedures when applicable.
   List the specific missing files or columns and show only supported results.

3. Apply the portfolio sizing rules.
   Check the full history against the 20% portfolio drawdown, 80% required
   margin/equity, and $300,000 gross external deposit limits. Count opening
   cash and positive external deposits. Do not credit withdrawals against
   the cap. Apply tighter limits. Verify broker and regulatory requirements.
   Mark missing intraday, broker, or funding coverage unverified.

   For portfolio selection, use the pinned Atlas source and follow
   docs/portfolio-selection-input.md. Trace the hypothesis, data check,
   backtest, analyst review, red team, rule freeze, test authorization, test
   result and disposition in order.
   Record paper imports and exclusions. Freeze the mandate before comparison.
   Run python -m lab.portfolio_selection INPUT.json on the group replays.
   Generate combinations with search.maxEvaluations or compare an explicit
   candidates shortlist. Compare the fit window and longer pre-holdout replay.
   Include the equal-capital control after reserve and whole-order rounding.
   Compare member and family shares, common exposures and removal challenges.
   Show the objective weights, binding limits, missing evidence, coverage,
   rejected groups and differences from the control. High utilization uses
   collateral headroom. Rank feasible groups by the stated preferences.
   Preserve the receipt. Set portfolioSelectionFile on a research portfolio
   series and reconcile its equity, selected quantities and margin with the
   receipt. Present the result for owner review.

   If I request a cash deployment or margin utilization study, use sizing-search
   with that objective. Use sizingSearchFile and an explicit periodsPerYear
   for that study, and sizingHoldoutFile for a later frozen sizing replay.

4. Build the report.
   python atlas_release.py --revision FULL_SHA build --config CONFIG --output HTML

   Include all portfolios in one selector. Show strategy and portfolio equity,
   returns, CAGR, mean return across complete calendar years, signed monthly
   and yearly returns, drawdown and recovery, six-month rolling drawdown,
   rolling Sharpe, Sortino, Calmar and volatility, trade win rate, expectancy,
   profit factor and costs, compatible benchmarks, and correlations with
   matched observation counts.
   Keep a shared window selector in Metric Explorer and preserve raw histogram
   counts. Include light and dark themes and definitions for technical terms.
   Show daily strategy activity, intraday and overnight margin where available,
   and an Overview chart with separate utilization and account-equity axes.
   Let readers zoom and inspect contributors at recorded timestamps.
   Label broker records, dated estimates, and later-rate scenarios separately.
   Show gaps in the source data.

5. Verify the HTML and deliver it.
   Check ending equity and maximum drawdown against source ledgers. Compute
   monthly returns independently for every strategy and portfolio. Save a CSV
   with columns series_id,month,return_fraction.

   python atlas_release.py --revision FULL_SHA verify-calendar --html HTML --expected CSV --receipt RECEIPT
   python atlas_release.py --revision FULL_SHA evidence --html HTML --series ID --out FILE
   python atlas_release.py --revision FULL_SHA evidence --html HTML --series ID --check FILE

   Use Python 3.12+, Node.js, and Playwright with Chromium for verification.
   Use a separate evidence file for every ID. Test selectors, date filters,
   chart zoom and drill-down, values, units, and export on phone and desktop.
   Compare Build details with provenance.report_build in the evidence.
   Return the HTML, evidence files, version, full SHA, UTC build time,
   rebuild command, and a short summary of results and data gaps.
   If private Tailscale Serve is configured and available, verify the hosted
   report on the project's private route and give me its HTTPS link. If private
   hosting is unavailable, return the local HTML and explain why. Keep private
   inputs local and share the report only with the requested recipients.
```

Use Node.js and Playwright with Chromium for browser verification. For larger reports, [batch multiple operations against one pinned release](docs/performance.md#report-build-identity).

## Repository and guides

| Path | What it contains |
| --- | --- |
| [`lab/`](lab/) and [`strategies/`](strategies/) | The Python backtester, analysis, sizing, report builder, and strategy examples. |
| [`vault/`](vault/) and [`case-studies/`](case-studies/) | Research notes, operating policies, and worked examples. |
| [`.claude/`](.claude/) and [`.agents/skills/`](.agents/skills/) | Research roles and procedures, plus the report-building skill for coding agents. |
| [`data/`](data/) | Download scripts for market data. |
| [`examples/performance/`](examples/performance/) | Synthetic reports, input records, and evidence examples. |
| [`scripts/atlas_release.py`](scripts/atlas_release.py) | Resolves, verifies, and runs a pinned release. |

[Reporting guide](docs/performance.md) · [Portfolio sizing](docs/portfolio-sizing.md) · [Report evidence](docs/report-coverage.md) · [Research evidence](docs/research-evidence.md)

AI coding assistant: **Kiro, Kiro Crew** (LLM: **Opus 5.5**).
