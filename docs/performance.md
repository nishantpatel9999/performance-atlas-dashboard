# Performance Atlas Dashboard reporting guide

One HTML file holds the data, calculations and charts. It opens from disk and works without a server. Include the requested portfolios from one project in the same report. The **Portfolio** dropdown selects each portfolio. If you host the report, use one website address. Make separate files when the user requests them or when access rules require separate deliverables. A recipient can read all embedded records, including trade histories and source metadata. The synthetic example includes a [reproducible evidence manifest](../examples/performance/research_tests/manifest.json).

## Explore the client dashboard

| What would you like to know? | Where to look |
| --- | --- |
| How did the account change? | Open Overview. Inspect a point on the equity curve, then pin it. Drag across the part you want to examine. Related timelines follow the same date. |
| How much did a particular month gain or lose? | Select the month in Calendar returns or the Overview preview. The detail gives the percentage, the change in account units and the marks used. |
| How did a position or trade affect the result? | Select a date on Activity and margin for its contributors, or choose a direction on Trades and costs to see the trade results and matching export. |
| What limits the conclusion? | Open Evidence and methods. Read how the history was built, its main limitations and any findings backed by the source. Open the research details for the underlying records. |

On a touch screen, tap to inspect. On a keyboard, focus a timeline and use the arrow keys to move between observations. Distribution bars also have a table for selecting a range of values.

## Report build identity

Open **Build details** in the report footer. The release version `YYYY.MM.DD+<first 12 SHA>` uses the UTC committer date and revision from `nishantpatel9999/performance-atlas-dashboard`, channel `main`. Tags and manual version bumps are unnecessary. The report build time (`built_utc`) and the dates covered by each series have separate meanings.

Read the machine-readable stamp from `script#atlas-build[type="application/json"]`. For a channel release it contains schema `1`, skill `performance-atlas-report`, repository, channel, full 40-character `revision`, `revision_utc`, `version` and `built_utc`. Both timestamps use UTC with a trailing `Z`. Compare it with `provenance.report_build` in the report evidence. A legacy report with no identity has an unknown release.

The low-level builder also works offline. It identifies a downloaded package verified against its Git revision or a clean known checkout. Otherwise it records a local source fingerprint. A fingerprint alone cannot confirm the current channel head. To reproduce an original build clock when explicitly needed, set `SOURCE_DATE_EPOCH` to the original build time in Unix seconds.

## Choose a view

| View | Questions it answers |
| --- | --- |
| Overview | How did capital grow? Read CAGR, maximum drawdown and Sharpe together. Inspect the full equity path in source units or indexed to 100. |
| Drawdowns | How deep was each loss? When did it start, bottom, and recover? Read its depth in percent and source units, and compare net gains with the largest cash loss using recovery factor. Compare underwater drawdown, maximum drawdown to date and the worst loss inside a rolling window. |
| Rolling metrics | Did performance persist? Explore trailing return, volatility, Sharpe, Sortino, Calmar and maximum drawdown. The default is six calendar months. Compare the share of profitable 6-, 12- and 18-month windows with the number eligible at each horizon. |
| Activity and margin | How many strategies held risk during each session? How many remained open at the close? Inspect their counts beside the overnight USD requirement. Select a date to see its source or calculation. |
| Calendar returns | Which years and months contributed? Compare each year's return, maximum drawdown and Sharpe. Read the mean of complete years separately from full-period CAGR. The monthly heatmap also shows changes in account units. |
| Trades and costs | Inspect trade P&L, win rate, profit factor, payoff, expectancy, win and loss streaks, holding time, chronological trade results and recorded costs. Compare counts, gross profit and loss, expectancy, and winner or loser concentration for all, long and short trades. |
| Metric explorer | See each measure’s history, distribution and observations on one page. One window selector controls all rolling measures. Add your own measured series, such as net exposure or turnover. |
| Comparisons | Filter the strategy scorecard by name, family or asset class. Compare two indexed capital paths on a common window. Inspect correlation, beta, alpha, tracking error, information ratio, capture and rolling correlation. Open the strategy correlation matrix from either scope. Choose a focus strategy to see its coefficients and matched return counts. **Show all strategies** displays the full comparison group. A portfolio can also show construction weights and reconciled contributions. |
| Evidence and methods | Check the capital basis, cost assumptions, timestamps, sample size, gaps, calculation conventions and research-test coverage. |

The **System** appearance follows the operating system. Choose **Light** or **Dark** in the header to override it. The browser remembers the choice when it permits local storage. Hover, focus or tap a marked term for a plain-language definition. **Glossary** searches the terms in the offline HTML, including descriptions supplied with custom metrics. A report may also supply a top-level `glossary` object that maps a custom term to its definition.

Use **Settings** to change the date range, rolling window, annual risk-free rate or downside target. Use a chart's pointer or left and right arrow keys to inspect individual marks. **Export data** downloads the selected equity and drawdown series. In Metric explorer it downloads every displayed measure with its unit, timestamp and rolling window. In Activity and margin it downloads dated counts, the dollar requirement, and its basis. Source totals retain their original dates.

**Interpreting the additional statistics.** The gain-to-pain ratio divides the sum of signed period returns by the absolute sum of negative returns. Cumulative log return is the natural logarithm of ending equity divided by opening equity. Both equity values must be positive. In the trade table, the largest winner’s share of gross profit and largest loser’s share of gross loss show whether a few trades dominate the result. The rolling success percentages use overlapping historical windows. The table gives the eligible count and exclusions for each horizon.

Both the Overview and Calendar heatmaps show a **Year return** column after December. It uses the opening and closing equity for the displayed part of each year. A dagger (†) marks a partial period. A double dagger (‡) marks a gap. The **Average** row uses the entire history of the selected strategy or portfolio, including years outside the current date filter. Each month has equal weight across years with complete observations. A measured 0% counts. Missing, partial and gapped periods are excluded. The last cell averages complete calendar years. The Calendar view also shows the change in account currency, currency per unit, or index points. Each average amount uses the same periods as its percentage. Hover or focus an average to read its sample count. **Export data** on Calendar saves the selected monthly observations. [Verify a new report against its source ledger](report-coverage.md#verify-the-monthly-returns-a-reader-sees)

### Select a strategy on a phone

Open the strategy or portfolio field. The picker shows the current selection and the number of available choices. Swipe the list to reach either end. Tap a name to update the current report view, or tap Close to keep your selection. In a report that loads portfolios separately, the strategy count applies to the loaded portfolio.

When verifying a report, use a list longer than the phone screen. Swipe to the last item, select it and check the displayed history. Reopen the picker and check that the selected item is visible. Repeat in landscape and check that the desktop selector still works.

## Connect a project

Start with [the example manifest](../examples/performance/report.json), [its monthly CSV](../examples/performance/monthly-marks.csv), and [its optional activity file](../examples/performance/overnight.json). For every new build or rebuild, follow the [release selection and build commands](../README.md#create-a-report-with-an-ai-agent), even from `main` or an installed skill. Read the returned immutable skill and run the build, evidence and calendar checks at that revision. If resolution fails, report that latest is unverified.

A standalone `python atlas_release.py build --config CONFIG --output HTML` resolves a fresh channel head when no revision is supplied. Read the resulting full SHA from **Build details** and pin any follow-up checks to it. Use a historical SHA only for a requested reproduction.

Each series has a unique `id`, a display `name`, a `kind` of `strategy`, `portfolio` or `benchmark`, a `currency`, a sampling `frequency` and `periodsPerYear`. Set `currency` to `INDEX` for dimensionless capital. A currency-denominated benchmark can represent 100 units of that currency invested at its opening mark.

Add one `kind: "portfolio"` entry per portfolio in the same `series` array. Each entry's `name` appears in the Portfolio dropdown. For example, add “All strategies” and “Risk-weighted selection” with different IDs and equity histories. Use the correct strategy IDs in each portfolio’s holdings, attribution and activity. A strategy can share one ID across portfolios if its records are identical. Give different strategy histories distinct IDs and display names. Verify each selection with its own evidence.

| Input mode | Supply | Equity calculation |
| --- | --- | --- |
| `equity` | Dated equity or unitized net asset values, including the funded opening mark | Use the recorded values. |
| `returns` | Dated net simple returns, opening capital and opening date | Multiply each prior balance by one plus the net return. |
| `contributions` | Dated net P&L as a fraction of initial capital, opening capital and opening date | Add each contribution times the original capital. |

Set `csv` to a path relative to the manifest. CSV headers default to `date,equity` for equity and `date,net` for returns or contributions. Use `dateColumn` and `valueColumn` to select different fields. Return modes require `openingCapital` and `openingDate`. Use decimals for returns, such as `-0.012` for a 1.2% loss. Supply unitized equity or an equivalent time-weighted return history when the account has external deposits or withdrawals.

UTC dates such as `2025-01-31` describe daily marks. Use a timestamp with an explicit offset for intraday marks. Mark times must be strictly increasing. The first mark has positive capital. A capital path ends at its first nonpositive mark. A terminal loss can exceed 100% if the source records negative equity.

**Mark frequency and trade frequency are separate.** The report uses every supplied mark for equity and drawdown. It uses UTC period closes for return ratios. Set `frequency` to `daily`, `weekly`, `monthly` or `annual`, and set the matching annualization factor for that series. An intraday strategy can supply minute marks with daily return sampling. A monthly strategy can supply daily marks if the account was valued each day. Set `sessionDates` to a sorted array of ISO session dates for a specific exchange's daily calendar. Without a supplied calendar, the methods panel describes the gap rules.

**Currency conversion.** Combine funded positions in a common currency. To convert a CSV equity path, specify `sourceCurrency`, output `currency` and `fxColumn`. Each FX value is units of output currency per unit of source currency at that mark. Return streams also require `openingFxRate`. Supply trade P&L and costs in the output currency, with units recorded. Factor and market benchmark comparisons need compatible intervals and return bases.

A Python producer can write a canonical JSON bundle for the launcher. Here `times` contains integer Unix milliseconds in UTC and `equity` contains the corresponding values.

```python
import json
from pathlib import Path

bundle = {
    "version": 1,
    "title": "Research account",
    "series": [{
        "id": "book", "name": "Combined portfolio", "kind": "portfolio",
        "currency": "USD", "frequency": "monthly", "periodsPerYear": 12,
        "times": [1735603200000, 1738281600000, 1740700800000],
        "equity": [100000, 101200, 100600],
    }],
}
Path("report.json").write_text(json.dumps(bundle), encoding="utf-8")
```

With the resolved Atlas package on the Python import path, a producer can also pass the same bundle directly to the builder.

```python
from lab.performance import render_bundle
render_bundle(bundle, "results/portfolio.html")
```

Custom shell producers using the pinned package must replace the template’s `<!--REPORT_BUILD-->` slot with the trusted HTML returned by `provenance.render_stamp(provenance.make_stamp(revision, revision_utc, built_utc=built_utc))`. Use the resolved commit and its UTC committer timestamp. Omit the optional `built_utc` argument to use the build clock. Keep this stamp when assembling the final HTML.

## Overview measures

The summary beside the equity curve shows return, CAGR, drawdown, Sharpe and peak matched margin use for the selected dates. Portfolio rows also show full-history limits and their status. Deposits include opening funding. A dated funding snapshot shows its source date and currency. A full-history funding receipt retains its scope when the date filter changes. Evidence and methods lists the policy sources.

Portfolio and strategy Overview cards use the selected series and date range. Expand a card for its definition, observation counts, source limits and related report view.

- **Peak margin utilization** divides each observed requirement by positive account equity at the same timestamp. The highest matched ratio determines the peak. Its date, margin, equity, currency, sampling and basis appear together. The activity fallback uses USD account marks and gives broker requirements priority over estimates and later-schedule scenarios. A daily UTC account can match a date-only activity close to the final equity mark of the same session. Intraday requirements need an exact equity timestamp.
- **Average closed trades per month** divides the exits in complete calendar months by the number of those months. Count covered zero-exit months. Exclude partial or gapped months and series with only annual sampling. The calendar uses the supplied session dates or its documented frequency convention.
- **Average sampled drawdown** averages signed percentage declines from the running high across selected equity marks. Include zero at a high. The previous opening mark sets the initial high in a filtered range. Irregularly spaced marks each carry equal weight.
- **Average annual growth** is the arithmetic mean of complete calendar-year returns. Include zeros and exclude partial or gapped years. The separate CAGR measures compound growth over elapsed time.
- **Closed-trade win rate** divides positive net outcomes by all dated exits, including flat trades.
- **Trade expectancy (%)** averages per-trade net return fractions. Each selected close needs its own return and all trades carry equal weight. An empty ledger has undefined win rate and expectancy.

Trade statistics require a complete dated ledger. Set `evidence.tradeCoverage` to `complete` or supply a matching full-history count in `tradeSummary.closedTrades`. Supply `trades: []` for a verified empty ledger. Mark partial exports as `partial`. Partial declarations and conflicting counts take precedence. The cards show observed coverage when they cannot compute the full result.

### Trade return inputs

Inline trades and `tradesCsv` accept either `netReturnFraction` (0.02 means 2% after all costs) or `capitalBase` (finite and positive). Use the same trade, execution size and net P&L unit for the numerator and denominator. Supply `series.tradeReturnBasis` to document the positive capital base and its source. Leave missing fields absent or CSV cells blank. For example, net P&L of 12 on documented entry capital of 600 gives a return of 0.02. Preserve the native trade P&L field. A portfolio requires its own matched trades and capital records.

Use `tradeColumns` with `tradesCsv` to map canonical trade fields to source column names. For example, `{"time":"exit_time","entryTime":"entry_time","pnl":"net_pnl","netReturnPercent":"after_costs_pct"}` imports a closed-trade ledger with percentage-point returns. A value of 2 in that percent column means 2%. The canonical `netReturnFraction` for the same return is 0.02. Every mapped header must exist. Blank optional cells remain missing. Date filters use the exit timestamp, including both endpoints.

When a complete ledger lacks a documented per-trade capital base, Atlas can show **Average trade impact on account (%)**. For each selected close, it divides net trade P&L by the last recorded positive account equity strictly before entry. It gives each trade equal weight. This estimate uses the whole account. Trade expectancy on the trade's own capital base keeps priority, and the two bases are never mixed.

Use `entryTime` in dated trade rows and the trade CSV when available. Atlas can infer entry from the exit time and `holdingHours`. The expanded measure shows how many entries were inferred and the longest interval from a prior equity mark to an entry. For an indexed report, set `tradeAccountEquityDiagnostic` to a documented cash account equity history in the same currency as the trade P&L. Atlas can also use the cash equity diagnostic named in `marginUtilization.equityDiagnostic`. For a native cash equity series, declare `tradeAccountEquityBasis: "marked_account"`. Select these sources only when they measure the same account as the trade ledger. Supply `tradeSummary.currency` when the portfolio chart uses index points and its trades use cash.

If neither percentage has full coverage, Atlas displays average net P&L in its original unit for a complete, nonempty dated ledger. A measured zero remains visible. A missing or nonpositive prior equity mark prevents the estimate. A filtered report matches each trade against the full source equity history, including entries before the selected dates.

### Matched margin inputs

For either series kind, declare `marginUtilization` to select the margin and equity histories explicitly. Set `basis` to `broker_requirement`, `required_equity`, `schedule_estimate` or `schedule_scenario`. Both diagnostic names refer to entries in the series' `diagnostics` array. Supply amounts in the same three-letter currency unit and document the account scope, basis and schedule date in the descriptions. Omit `equityDiagnostic` only when the series itself records that account equity in the same currency. For an INDEX curve, supply a separate cash account equity diagnostic. Existing diagnostics keep their native values and units.

```json
{"marginUtilization":{"marginDiagnostic":"Gross required margin","equityDiagnostic":"Marked account equity","basis":"schedule_scenario","sampling":"Intraday observed marks"}}
```

A producer can retain both amounts at each UTC day's true peak ratio if it documents that sampling and supplies the original timestamp. This preserves peaks for whole-day filters. A ratio to fixed opening capital describes a different measurement. Missing margin, nonpositive equity and timestamp mismatches reduce coverage. The drill-down counts these exceptions among the supplied observations.

## Add evidence and measurements

| Input | Use |
| --- | --- |
| `assetClass`, `family`, `accounting`, `status`, `costModel`, `source`, `notes` | Describe instruments, capital, simulated or live history, fees and evidence quality. |
| `benchmarkId` | Reference a benchmark history in the same manifest. Choose a benchmark appropriate to the strategy or portfolio. |
| `tradesCsv` | CSV with `time,pnl` for each closed trade. Optional `side` and `holdingHours` columns enable side and holding-time analysis. An inline `trades` array uses epoch milliseconds. |
| `tradeSummary`, `costs`, `sourceMetrics` | Full-history source figures. Include cost currency and identify the costs covered by each total. The date filter applies to dated observations. |
| `holdings` | A list of `{"id":"strategy-id","weight":0.30}` objects. State the date and meaning of the snapshot in `evidence.holdingsBasis`, such as ending net equity or target risk budget. |

For futures contract portfolios, size positions and capital with [the portfolio sizing guide](portfolio-sizing.md). It defines the capital step per contract, pooled or siloed funding, margin stress scenarios and the sizing evidence a report must show.
| `evidence.attribution` | For funded sleeves, set `{"basis":"funded_equity","members":["trend","carry"]}` and supply their equity histories. For an additive paper book, set `{"basis":"paper_additive"}` and supply daily member P&L. |
| `evidence.paperContributions` | For a paper book, supply UTC close `dates`, a `byMember` object with one numeric array per member ID, and `unit: "fraction of opening paper index"`. Each value is the member’s already-sized daily P&L divided by the book’s original opening capital. |
| `diagnostics` | Additional dated measurements for each strategy or portfolio. Each record has `name`, `unit`, optional `description`, and `times` and `values` arrays or a relative CSV. Unit `%` takes fractions. Missing values appear as gaps. |
| `evidence` | Attach run version, rules, time splits, cost assumptions, capacity estimates and completed research tests. [Evidence manifest and coverage](report-coverage.md) |

For example, this diagnostic reads two columns from a local CSV. Use the same pattern for gross or net exposure, turnover, leverage, margin, costs, fill rate or option sensitivities. Keep the actual unit on each measurement. Each custom measure appears beside the built-in charts.

```json
{"name":"Gross exposure","unit":"%","csv":"exposure.csv","dateColumn":"date","valueColumn":"gross","description":"Absolute market value divided by net asset value."}
```

Some measures need additional evidence before they have a clear interpretation. Liquidity and capacity need order size, market volume and a cost or impact model. Trade excursions need prices while each trade was open. Portfolio contribution needs reconciled component histories. Walk-forward, cost stress, parameter sensitivity and resampling need actual test runs. Use the coverage view to see which records the source supplies.

### Additive paper attribution

Supply one opening equity mark, then one close per contribution date in increasing UTC date order. The opening and first close can share a date. A recorded zero means the member had zero P&L. A missing observation leaves attribution unavailable. If `evidence.attribution` also supplies `start`, `end`, or a `members` object with full-history `returnContribution` values, those declarations must agree with the daily records. The unit string also accepts “fraction of the opening paper index.”

Comparisons checks the sum of member P&L against each equity change and the full book change, in fractions of original capital. For the selected dates it sums each member’s fractions, multiplies by original capital, and divides by the portfolio equity at the selected opening mark. The resulting percentages add to the selected portfolio return. All three reconciliations use an absolute tolerance of `1e-10` in their respective return units. For example, daily member fractions totaling 0.06 on a book that opened at 100 contribute 5.45 percentage points to a window that opened at 110. The rule also applies to USD-valued paper books. The saved fractions already include position sizing.

Risk shares use the report’s sampled portfolio returns within the selection. For each usable interval the analyzer sums each member’s P&L between the same two equity marks and divides it by that interval’s opening equity. Each share equals the covariance of those member and portfolio returns divided by portfolio return variance. Shares can be negative. The panel shows the interval count when shares are available. It keeps reconciled return contributions when fewer than two intervals qualify, portfolio variance is effectively zero, or the measured shares fail to sum to one within `1e-8`. Construction risk budgets and source-reported rolling variance shares remain separate measures.

## Historical activity and overnight margin

![Daily activity and overnight requirements in the dark theme](activity-preview.png)

Attach an `activityFile` to each portfolio. It accepts a CSV of daily totals or a JSON file with positions, rules, exchange rates and broker totals. Use the trading date assigned by the broker. Instruments that trade across midnight can have a different trading date from their UTC close date. The portfolio may have daily, intraday or monthly equity marks.

| Daily CSV field | Meaning |
| --- | --- |
| `date` | Broker session date in YYYY-MM-DD format. Include one row per expected trading day, or give the JSON file a `sessionDates` list. |
| `active` | Distinct strategies that held a position at any time during the day, including a position closed during that session. |
| `overnight` | Distinct strategies with a nonzero position at the close. Two strategies on opposite sides of one contract can both count. |
| `marginUsd` | Total overnight margin or required equity for the account scope, in US dollars. A blank means the value is unknown. Zero records a confirmed zero requirement. |
| `marginBasis` | Use `broker_requirement` for a reported overnight margin amount, `required_equity` for a broker equity requirement, or `schedule_estimate` for a documented historical model. Use `unknown` for an unrecorded amount. |

Broker buying power, interest paid on a margin loan, account equity, and the overnight capital requirement are different fields. Use the applicable dated overnight requirement. For a book with several accounts, declare `accountIds` and supply their dated `accountTotals` on the same basis. Complex options, spreads, portfolio margin, house minimums and cross-product credits need an account-level amount or a separately validated calculation. TradeStation describes separate rules for stock accounts, options positions and overnight futures contracts. [Equities margin](https://www.tradestation.com/accounts/margin-trading/) · [Options margin](https://www.tradestation.com/pricing/options-margin-requirements/) · [Futures margin](https://www.tradestation.com/pricing/futures-margin-requirements/)

**To calculate an estimate**, supply signed closing quantities per account, strategy and exact instrument. Set `heldDuring` for positions that opened and closed in one session. Declare the coverage of the intraday and closing ledgers. For a simple additive model use `marginModel: "simple_net"`. A dated rule must cover the session, instrument or product, and closing side. Per-contract rules multiply the absolute net contract count by the applicable amount. Notional rules also use the closing price, contract multiplier and rate. A non-USD rule needs the same session’s USD exchange rate. Enter the actual rule inputs for each instrument, including currency futures, spot FX or commodity contracts. Symbols with distinct expirations or option terms need distinct identifiers.

The five-session example shows a modeled USD 318 requirement on December 22, a missing FX rate on December 26, an account-level options amount on December 27, required equity on December 28, and an intraday exit with zero overnight margin on December 29. All figures are synthetic. Click a date to see the inputs behind a calculation. The seven-year standalone demo uses actual simulated positions, with explicitly illustrative long and short rates. [Worked example](../examples/performance/overnight.json)

### Inspect a margin spike

Scroll over a point to zoom the aligned activity and USD charts. Drag over a date range to inspect a region. Click a date to pin its details. **Selected session** focuses on that trading day. **Reset zoom** restores the current date range. The detail table lists the supplied strategy IDs, instruments, closing quantities and attributed margin. An account-level requirement can include offsets across trades. Supply a per-position amount only when the source attributes that amount.

Each session can include `intradayMargin`, an ordered array of observations with `time`, `marginUsd` and `marginBasis`. Give the timestamp an explicit offset or use UTC epoch milliseconds. Keep the source’s trading date for sessions that cross midnight. Intraday and overnight values share the USD axis. A missing observation breaks the line. An observed zero is a valid amount. An optional `activePositions` list identifies strategies and instruments, including those that went flat before the close.

A session can carry `overnightScenarioUsd` alongside its historical closing amount. An intraday observation can carry `contributors` with `strategyId`, `symbol`, signed `quantity` and attributed `marginUsd`. Selecting the observation displays those contributions at the recorded instant. Label any ranked subset and state how many positions the total covers.

Use `schedule_scenario` for a later or hypothetical schedule applied to historical positions. Identify the rate date, capital and sizing assumptions. A scenario must be visible as such in the chart, export and drill-down. A historical close alone supplies no intraday observations.

### Read skewed distributions

Each Metric explorer card keeps the original value intervals and observation counts. Concentrated distributions start with a logarithmic count axis. The height uses `log(1 + count)` so zero remains zero. Click the axis label to switch between linear and logarithmic heights. The horizontal values and the counts shown on hover or keyboard focus stay in their original units.

## Native research-pipeline runs

Use the strategy HTML or book construction HTML entry point from the pinned release in the project's research-pipeline environment. Bind its data root to the actual project containing the vault, saved runs and market data. Confirm the resolved paths and output destination before running. Changing the shell directory alone can leave a native adapter reading data relative to its module. If the adapter cannot bind the project root, export the project's saved marks to the portable manifest and use the pinned launcher. Keep sealed tests closed. With the engine and project paths confirmed, use the existing native commands.

```sh
python3 -m lab.strategy_report "My strategy" html --output results/strategy.html
python3 -m lab.book_report construct "Research book" html \
  --strategy "Strategy A" --strategy "Strategy B" --currency USD \
  --output results/book.html
```

Add `--activity path/to/overnight.json` or `--activity path/to/sessions.csv` to the book command to supply historical overnight capital and session activity. When eligible saved strategy runs include complete held-position records, the book can count active strategies on its UTC sessions. Overnight positions and broker capital requirements need separate recorded evidence.

Native HTML exports infer a Monday–Friday calendar when marks span at least 14 days, cover all five weekdays and contain no weekends. Use `--calendar weekday` to select 252 periods per year, or `--calendar daily` to select seven-day sampling at 365. For exchange holidays and other schedules, use `--session-dates sessions.json` with an object containing `sessionDates` and `periodsPerYear`. The report records the source of its calendar assumption and counts missing expected sessions. Native book sizing retains the desk's 365-period convention.

Native P&L is recorded as a contribution to initial capital. The HTML report also computes account-level returns from the resulting equity marks. The native desk's annual mean contribution and an equity CAGR answer different questions. Its target risk weights describe construction, while cash portfolio weights require actual funded positions. Use the generic CSV route to display a separately generated portfolio or historical allocation decision.

## Calculation references

The Sharpe calculation uses excess returns and the sample standard deviation. The Sortino calculation uses the full sample's root mean square shortfall below the chosen target. The report shows the annualization factor, calendar, and active rates with the source data. [William F. Sharpe, The Sharpe Ratio](https://web.stanford.edu/~wfsharpe/art/sr/sr.htm) · [CFA Institute, The Sortino Ratio](https://rpc.cfainstitute.org/-/media/documents/code/gips/the-sortino-ratio.pdf)


## Capital and contracts

The portfolio Overview shows funding and each member's sizing instructions. In a shared cash pool, several strategies can use the same cash at different times. Their budgets can therefore add up to more than the deposits. Configured contracts describe order size. Actual open contracts require simultaneous position observations.

Supply an `allocation` object on a portfolio or an `allocationFile` path relative to the report manifest. The example below uses synthetic USD amounts. All member budgets and account amounts use the allocation currency, even if the report plots a return index.

```json
{
  "version": 1,
  "currency": "USD",
  "cashModel": "pooled",
  "fundingDate": "2024-01-02",
  "startingFunding": 10000,
  "snapshots": [{
    "date": "2024-01-03",
    "cumulativeDeposits": 11000,
    "accountEquity": 11500,
    "members": [
      {"strategyId": "trend", "sizingBudget": 7000, "configuredContracts": 2},
      {"strategyId": "carry", "sizingBudget": 5000, "configuredContracts": 1}
    ]
  }],
  "observations": [{
    "date": "2024-01-03",
    "time": "2024-01-03T17:12:00Z",
    "grossContracts": 2,
    "byStrategy": {"trend": 2, "carry": 0}
  }]
}
```

Use the source trading-session date and the timestamp of each observation. Snapshots replace prior snapshots. Include the complete member list at each change and at each account valuation you wish to display. Use `separate` for independently funded accounts or `unknown` when the funding arrangement is undocumented. Cumulative deposits include initial funding and subsequent deposits. Marked equity includes trading gains and losses. Omit unsupported values or use null. A measured zero means flat or zero funding.

A contracts observation sums the absolute quantities of contract instruments at one instant. Use a complete timestamped position ledger for portfolio totals. Record explicit zeros for verified flat strategies. Individual peak quantities can occur at different times. Label the source and coverage in the portfolio evidence. Equity shares, currency units, margin dollars and active-strategy counts cannot establish a contract count.

For an existing sizing CSV, set `"allocationCsv": "weights-and-contracts.csv"` on the portfolio. The file path is relative to the manifest. The importer matches the `portfolio` column to each portfolio ID or name. It reads `strategy_id`, `capital_budget_usd`, `new_contracts`, and `admitted_timestamp_utc`. It ignores prior weights, older contract counts and unrelated columns. Each selected strategy has one dated admission. Supply a canonical allocation file for changing sizes or exits. Use explicit `allocationCsv`, `allocationPortfolio`, and `allocationStrategyIds` on the portfolio for another relative filename, portfolio label, or source-to-report ID mapping. Supply one allocation source per portfolio.

For projects with account and position ledgers, use an explicit `allocationFile` per portfolio. Read deposits from confirmed cash flows, marked equity from account valuations, and membership from dated admissions. A generic capital-commitment diagnostic or an indexed equity curve cannot establish deposits. Missing or null snapshot membership means coverage is unknown. An explicit empty list means confirmed empty. Set `observationBasis` to `modeled`, `broker`, or `unknown` (default). Reconcile the displayed dates and amounts to the underlying ledgers.


The [two-sleeve example](../examples/performance/report.json) includes a [complete sample allocation file](../examples/performance/allocation.json). Its separate accounts start with USD 60,000 and USD 40,000. The example records closing positions at 4 p.m. New York time on five sessions. At the December 22 close, the trend sleeve holds two contracts. The other sleeve holds ten shares. The portfolio contract count is two. Use the final observation to see a measured flat position.

## Deliver a private report with Tailscale

A report recipient on the same tailnet can open a private HTTPS link on a phone or computer. Inspect the active Serve configuration first. Reuse the existing project route. For a new project choose an unused HTTPS port on a connected host. Serve the single HTML file, or proxy a persistent localhost service dedicated to that report. Keep research inputs outside the served directory. Record the route in the private project so a rebuild can update the same address.

For example, on a host with file serving, assign PORT to the unused port and REPORT_HTML to the absolute report path, then run:

```sh
tailscale serve --bg --https="$PORT" "$REPORT_HTML"
tailscale serve status
```

Open the HTTPS URL printed by Serve, check the selected portfolio and compare the downloaded HTML with the built file. Retain the offline HTML and include the verified private address in the handoff. Use the final HTML endpoint for the hosted calendar check if a reader link redirects there. [Tailscale Serve documentation](https://tailscale.com/docs/reference/tailscale-cli/serve)

### Check portfolio limits and equal-weight labels

For every portfolio report combined drawdown against 20%, same-time required margin/equity against 80%, and cumulative external deposits including the opening deposit against USD $300,000. Apply any stricter effective caps. Withdrawals do not restore deposit headroom. Trading gains may lift equity above $300,000. Show measured breaches at their actual timestamps. Label missing broker or intraday coverage unverified and withhold a full pass. Check [the complete evidence requirements](portfolio-sizing.md#hard-limits-for-every-portfolio).

For a portfolio selection, follow the [input guide](portfolio-selection-input.md) and run `python -m lab.portfolio_selection INPUT.json` from the Atlas source root. Give the proposed group and equal-capital comparator separate identities. Match the dated allocations, funded allowances after reserve, deployed amounts, idle cash and whole quantities to their replays. Report the fit and longer pre-holdout results, concentration challenges, blocked candidates, tested coverage and gaps. Reconcile the report to the exact selected vector. Identify an empty selection and its reasons. The owner decides whether to fund a proposal.

Set `portfolioSelectionFile` on a dedicated portfolio series to the selection input or receipt. With a selected book, supply its `id`, `name` and `periodsPerYear` so the builder can create the marked equity and margin series. A nonselection has no selected equity path. Use an identified reference history if the report must show that comparison.

For a requested cash-deployment or margin-use study, apply the sizing-search configuration below. For equal deployed shares, label the `equal_equity` denominator as total deployed equity.

### Build a portfolio series from a sizing search

Use a dedicated portfolio series with `sizingSearchFile` pointing to the original local search input and an explicit `periodsPerYear`. For equal capital, the input may omit the default objective. `maximize_assigned_equity` ranks feasible books by sourced assigned cash divided by the fixed opening pool. `maximize_mean_utilization` ranks them by average required margin divided by marked equity across settlements. The builder evaluates the input and generates the equity and required margin histories from the selected replay. Retain the CLI receipt for verification. If no vector is selected, read the build diagnostic and report the CLI status. Pair `sizingHoldoutFile` with `sizingSearchFile` on the same series to replay the frozen lots on later settlements. For an existing baseline series, use `series.evidence.sizingNotice` to identify its sizing rule. See the [configuration and commands](portfolio-sizing.md#run-the-search-and-activate-it-in-a-report).

### Show the target and the assigned strategy budgets

For an explicitly named capital-step budget benchmark, supply a dated construction record under
`series.evidence.equalTarget`. Include every member, even one assigned zero
contracts. The Overview compares each assigned share with the equal target.
For example, two strategies each have a $100 target. Capital steps of $40
and $30 allow two and three whole contracts. Their assigned budgets are $80
and $90. Their shares of the $170 assigned are 47.06% and 52.94%. Cash
deposits and margin used come from the separate account and position ledgers.

```json
{"asOf":"2024-01-02","mode":"whole_contract","currency":"USD","targetPerMember":100,
 "policy":"Round each strategy down to the nearest whole contract.",
 "members":[{"id":"alpha","quantity":2,"budget":80},{"id":"beta","quantity":3,"budget":90}]}
```

Use the date when the sizing inputs and selection were available. Use
`fractional_benchmark` for a research comparison that permits fractional
contracts. Supply `reservePolicy` when the source specifies how much cash the
account keeps for simultaneous margin requirements and losses.

On Overview, the margin chart uses the left scale for utilization and the right scale for account equity in the recorded currency. Select a timestamp for the required margin, account equity and utilization together. Both lines use the same time window and the same matched records as the margin statistic.
