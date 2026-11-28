# Research to report acceptance

Start with the portfolio the owner wants to inspect. Record its identity, decision date, approved membership, current funded allocations, cash and paper risk targets. Give a candidate study its own portfolio ID. Preserve multiple portfolios in one report when requested.

1. Trace each research decision to its original hypothesis, scoring frequency, rejection threshold, data receipt and trial log. Identify changes made after the first result. Include adverse stress runs and their selection-count classification.
2. Identify the approved test run and compare its code, input history, timing, costs, margin and liquidation settings with the frozen settings. Preserve a configuration mismatch and any prior opening of the test. If a locked ledger is unavailable, identify the missing file. A saved narrative can establish the recorded decision only.
3. Reconcile current weights to dated owner decisions. Distinguish risk budgets, scaled exposure, allocated dollars and contracts. Reconcile each dated member contribution and cash to the account change. Test that adding later data leaves earlier simulated holdings intact. Trace the entry chart and admission verdict to the same weights.
4. Check opening drawdown, lagged fills, missing prices, liquidity, trading costs and contract sizing. For futures show all three capital floors and their dates. Verify funding changes, whole contracts, dated offsets and simultaneous margin. Keep reported, modeled and hypothetical capital distinct.
5. Verify each portfolio identity and effective date in HTML, PDF and exported evidence where those outputs are requested. For an unavailable input, state which decision or measurement remains unknown. For an imported backtest record its original engine.
6. On mobile and desktop, open peak intraday and closing margin from the summary. Check timestamps and available position evidence. Reconcile the page-specific downloads to the selected scope. Verify the common rolling window, section navigation, session alignment, heatmap totals, themes and touch and keyboard controls.

Apply the 20% maximum combined drawdown, 75% maximum required margin/equity and USD $300,000 gross external deposit cap to every portfolio. Count opening funding and every later external deposit. Withdrawals never restore headroom, and trading gains may raise marked equity above $300,000. Apply tighter limits. Withhold a full pass if broker, intraday or funding coverage is unverified. For a request to build an equal-weight portfolio, verify the `sizing-search` receipt with `equal_capital` and the default `maximize_assigned_equity` objective. Expect `maximize_mean_utilization` only when the customer explicitly requests margin optimization. Reconcile equal funded starting allowances after common reserve, sourced deployments and idle cash by member. Use the [portfolio policy and evidence rules](portfolio-sizing.md#hard-limits-for-every-portfolio).

## Reader acceptance

1. Open the delivered HTML from disk as a recipient. Identify the portfolio, scope, currency, dates and build version. Check the same journey at phone width using the visible menu and series picker.
2. Starting on Portfolio overview, answer how much cash funded the account, how much each strategy was budgeted, and how many contracts were configured and actually open. Reconcile numbers to dated source records. In a shared pool, keep strategy budgets distinct from deposits. For a simultaneous peak, compare quantities observed together. State the coverage when records are incomplete.
3. Visit every available page using its navigation control. Change the date range, switch strategy, inspect a calendar month and open a margin spike. Check that the reader can use wide tables on the phone without horizontal scrolling across the whole page.
4. Download selected records using the visible export button. Match names, dates, units and sampled values against the source. Reopen the HTML in a fresh offline browser context and verify the report identity. Include the selected scope and dates in the handoff.

## Release verification

The public demo uses only synthetic data. The release workflow builds the rendered index and offline download from the same bytes. It compares the embedded revision with the trigger commit and records the HTML digest. The checkout in this workflow runs on GitHub's runner.

The README renders the committed sample through raw.githack.com and links its original bytes on GitHub. Pages is an optional mirror. To publish the mirror, enable Pages with GitHub Actions as its source. Then manually run the Performance Atlas demo workflow on `main`. The deployment environment returns the public URL. After deployment the workflow downloads both public files and compares their bytes with the built report. A failed check requires investigation before declaring publication complete.

The source commit and the artifact refresh commit have separate identities. After integrating a source change, use the release launcher pinned to that integrated SHA to refresh examples/performance/report.html and examples/performance/research_tests/manifest.json together. Use SOURCE_DATE_EPOCH equal to the source commit time for a repeatable build. Review and commit only these generated outputs for the refresh. Artifact-only refreshes do not require another source release. Record the source SHA, public URL and verification result in the release handoff.

Run the historical outcome checks against the recorded desk example. These establish the five decisions and their ledger links. They do not reproduce historical returns. Run the synthetic ledger test and browser calendar verifier to check the report independently of the historical decisions.
