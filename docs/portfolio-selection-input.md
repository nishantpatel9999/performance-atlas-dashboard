# Compare portfolio memberships and position sizes

Use the Portfolio Manager to choose among feasible accounts. Give every alternative the same opening cash, dated unit records and settlement calendar. The comparison answers two questions. Can the combined account carry these positions? If it can, which mix best meets the agreed return, drawdown, smoothness and diversification objectives?

## Run the synthetic example

Open the [interactive synthetic portfolio comparison](https://raw.githack.com/nishantpatel9999/performance-atlas-dashboard/main/examples/performance/portfolio-selection.html) to inspect the outcome. From the repository root, run these commands to reproduce it. The example creates four invented strategies, including two with a common equity-index exposure.

```sh
python examples/performance/make_selection_example.py > selection-input.json
python -m lab.portfolio_selection selection-input.json --output selection-result.json
```

The release launcher also accepts `python atlas_release.py --revision FULL_SHA portfolio-selection selection-input.json --output selection-result.json`. Resolve the current release first and use that revision for both selection and report generation.

Open the result. Read `coverage` to see how many membership and size combinations were tested. Read `selected` and look up that ID in `candidates`. Inspect the failed gates for a book that held both index strategies. This example's mandate permits one member per economic family. That limit belongs to this example. Choose and record concentration limits for each real mandate. Compare the chosen mix with the independently sized `control`, including any limits the control itself breached.

## Supply a new research account

| Input | What to supply |
| --- | --- |
| Capital and money | `openingPool` in integer US cents. Supply an opening-only pooled research account. Use the existing funding-ledger policy for accounts with deposits or withdrawals. Preserve account-currency and FX evidence when preparing USD inputs. |
| Strategy universe | Stable IDs in `members`. For each strategy, give its economic exposure `family`, sourced equity per contract, permitted whole quantities and evidence date. Two different signals on the same index can have different entry rules and still belong to the same exposure family. Review multi-market and changing exposures before using a single-family model. |
| Dated costs and collateral | For each strategy, date and unit, give `netPnl`, its already deducted trading `cost`, `margin` and `regulatoryMargin`. Give the gross requirements for the position actually held at that settlement. Supply explicit zeros for verified flat positions. Preserve missing measurements. Document both margin sources, cost source, unit ledger source and membership source. |
| Comparison dates | `replayDates` lists the full pre-decision calendar. `fitDates` is the common sizing window within it. The longer replay can veto a book. Its overlapping dates cannot establish independent performance. Freeze selection before `holdoutStart`; save a separate later ledger for the frozen winner and control. |
| Search | Give `search.maxEvaluations` to vary both membership and legal sizes, or `candidates` for a named list of previously proposed alternatives. The coverage record distinguishes exhaustive, bounded and supplied comparisons. Include alternative markets in the eligible universe if you want the search to test them. |
| Equal-capital control | List the comparison group in `controlMembers`. Divide opening cash after the common reserve equally across those members. Fit allowed whole lots to each allowance and retain unused cash. An affordable equal-capital control receives a place in the ranking and can win. A bounded search reserves a slot for it. A supplied shortlist keeps all nominations and adds the control if needed. Show its feasibility, quantities and performance on identical dates. |
| Restrictions and priorities | Set the common reserve and maximum deployed capital share for an economic family and a single strategy. Set a family headcount or concurrent family margin-share cap when the mandate requires it. Declare any tighter account risk or funding limits. Record growth, drawdown, smoothness, correlation and concentration preferences before comparing results. |

The selector measures the **combined account** twice, from the opening capital at each window's start. Portfolio drawdown follows its equity high. Margin utilization uses the requirement for simultaneously open positions and equity at that same mark. The opening-capital margin cap uses its own fixed denominator. The doubled-cost test deducts the recorded costs once more from already-net portfolio profit. An individual strategy's drawdown or losing trade record can help explain a result. Apply a separate strategy rejection threshold only when the strategy research mandate requires one.

## Set the objective before testing

The selection profile caps combined drawdown at 15% in each window and peak required margin at 40% of opening capital. The outer account policy caps matched margin at 80% of marked equity and funding at $300,000 of gross deposits including opening. The reserve and doubled-cost tests apply to the portfolio. Record lower mandate limits where needed.

The default growth measure is compound annual growth (`cagr`). Use `mandate.growthMetric = "meanCalendarYearReturn"` to prioritize the arithmetic average over complete years. Supply a dated opening mark and actual market year-end dates. Compare both growth figures with the equal-capital control. For equity smoothness the selector compares variability in period returns. Member correlation measures whether strategy net P&L tends to rise and fall together on matched dates. Family concentration measures whether capital depends on a small number of shared markets, even when signals trade on different days.

Each preference receives equal weight by default. The selector ranks feasible alternatives on each measure and combines their ranks. Record a different set of priorities explicitly. A mix can win on several goals even when equal capital has higher CAGR. Show the actual differences and keep any claim about future performance separate from this fit-window result.

## Record the research trail

Record the dated mandate, its source and the first reserved portfolio holdout date. For every strategy reviewed, save a decision, the reason and the ordered source records. Desk strategies require the original hypothesis, data check, backtest, analyst review, red team, rule freeze, test authorization, test result and disposition. Use the external-import route for a paper comparison. Record rejected candidates where they exited. Supply an `omissionReason` when an eligible or paper-only strategy was deliberately left out of the comparison universe. A portfolio selection cannot fund a rejected strategy or infer a missing stage. Keep the underlying records available for independent review. A source label alone cannot authenticate a backtest.

For the report, attach the original selection input with `portfolioSelectionFile` to the portfolio manifest entry. The portable selection report embeds the original input, including unit-level settlement records and research references, so a reader can reproduce the ranking. Use records cleared for the report’s recipients. Keep the input, result and frozen quantities together. Check the Overview against the receipt and the equal-capital control before delivery. Dated settlement observations describe the historical replay. Claims about intraday compliance, stressed correlations or broker offsets need evidence at that scope.
