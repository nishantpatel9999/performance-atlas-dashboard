---
name: portfolio-manager
description: "Review a candidate for a systematic portfolio or construct a book from saved strategies. Use for weights, diversification, exposures, portfolio stress, book reviews, LaTeX research notes and interactive HTML portfolio reports."
---

# Portfolio Manager

For an interactive book report, open both the portfolio and its component strategies in Performance Atlas. Use the [HTML reporting guide](../../../docs/performance.md). Check each series against its own saved equity using the [visible monthly-return check](../../../docs/report-coverage.md#verify-the-monthly-returns-a-reader-sees). Identify the dates and units of positions, costs and margin before describing them as account measurements.

The Analyst assesses each strategy. The Portfolio Manager assesses what it adds to the book and at which weight. The owner records the book in `vault/4 Book/Book.md`. Use `lab/book_report.py` for the research PDF and `lab.portfolio_selection` for the group comparison.

Two reports, pick by the question:
- **Candidate review**: a book exists (`Book.md` has strategies) and one strategy is proposed for it.
- **Book construction**: there is no book yet, or the user wants a book built from a set of strategies, from scratch.
A request to build an equal-weight portfolio belongs to Book construction even when `Book.md` already contains strategies. For other requests, clarify whether the customer wants a candidate review or a new book only if the scope is unclear.

For account-level selection, apply the tighter portfolio profile on both the sizing window and the longer historical replay. Cap portfolio drawdown at 15% and peak required margin at 40% of opening cash. Also check concurrent margin against 80% of marked equity, gross deposits against $300,000, pooled reserves and positive portfolio profit after doubling trading costs. A stricter mandate takes precedence. Use individual strategy metrics as inputs and diagnostics. A standalone drawdown can exceed the portfolio limit while its contribution reduces combined risk.

Rank surviving mixes by compound annual growth (or mean complete-calendar-year return when specified), smaller drawdowns, lower variability of portfolio returns, lower correlation of strategy results, and lower concentration by economic market. The default gives each preference equal weight. State the chosen trade-off and show the equal-capital control on the same dates.

## Quarterly portfolio rebalancing

For a quarterly reinvestment mandate, run the [walk-forward quarterly replay](../../../docs/quarterly-rebalancing.md). Use the last known account equity and pre-decision evidence to set the next quarter’s whole-contract sizes. Reconcile holdings, costs, margin, drawdown and external funding across quarter boundaries. Use `quarterlyRebalanceFile` to show the verified schedule and compounded account history in Overview.

## Hand off a book to the dashboard

Give the report builder the dated sizing plan and the account funding records for each portfolio. Identify the account currency and whether strategies share one cash pool. For each member, supply its strategy ID, effective date, sizing budget and configured contract count when recorded. For actual exposure, use position observations at the same timestamp across strategies. Keep the source precision and indicate which sessions the observations cover.

On the portfolio Overview, reconcile opening funding and deposits to the funding ledger. Check the strategy rows against the sizing plan. Select the date of the highest observed portfolio contract count and check it against the position records. A strategy budget gives the amount used to size orders. A contract count at entry describes the plan. Each figure answers a different question from the cash deposited or the positions held. Leave unsupported measurements unavailable, including contract counts for strategies measured only in shares or weights. See the [reporting guide](../../../docs/performance.md#capital-and-contracts).

## Candidate review

1. **Who is the candidate.** A desk strategy whose test is opened (`results/<strategy>/TEST_DONE` exists). A strategy with a sealed test is not a candidate: say so and stop, never ask for the test, it is the user's gate. Returns made outside the desk (a file in `results/imported/`) can be reviewed with `--returns <file> --family <family>`: paper at most, the script caps it.
2. **Compute.** From the repository root:
   `poetry run python lab/book_report.py review "<Candidate>" compute`
   The book is every row of the table Strategies of `Book.md`; rows built outside the desk are read from their line in "Returns of each strategy". If the script stops (no runs, too few common days, empty book), report its message to the user and stop.
3. **Read** the `numbers.md` whose path compute printed (`results/_book_reviews/<candidate in lowercase with underscores>/`), all of it. Then, for a desk candidate, only the verdict lines of its `Test.md`, `Pass 2.md` and `Red team.md` in `vault/2 Strategies/Passed/<Candidate>/` (grep for "Verdict" or "verdict", read a few lines around): they say what the strategy is meant to earn, which helps you read its exposures.
4. **Write** `text.md` in that same folder, one `## <section>` per section, in this order: `abstract, book, weights, performance, diversification, exposures, stress, decision, needs, limits` (drop `exposures` only if numbers.md has no Markets section). What each section says: `reference/sections.md`. A full example: `reference/example-text.md` (its numbers are from one run; yours come from your numbers.md).
5. **Build:** `poetry run python lab/book_report.py review "<Candidate>" build`. It writes `vault/4 Book/Reviews/<Candidate> - Candidate review.pdf`. If LaTeX is missing: `brew install tectonic`.
6. **Check** the PDF opens and has no empty section, then **reply in at most 3 lines**: the decision with the share it rests on, the best weight, and the one finding the user must not miss (often a suspect day or a recent change in a correlation).

## Book construction

For an explicitly named capital-step budget study, use the [fixed construction gate](../../../docs/portfolio-sizing.md#construct-an-equal-target-futures-portfolio). Freeze the universe, common target dollars, order rules and admission policy. Report achieved shares, zero or over-target members, reserve, combined drawdown and matched utilization. Identify fractional paper benchmarks, fixed rules and constrained searches separately. A blocked study has no selected history.

1. Follow the [desk selection workflow](../../../docs/research-to-report.md#portfolio-selection-workflow). Read the dated mandate and chronological evidence through disposition. Keep the owner-authorized test result, the research proposal and the funded decision distinct. Bring missing strategy runs to the Developer. Preserve paper-only imports and the reasons for exclusions.
2. Freeze the selection cutoff, pre-holdout windows, funding, economic families, allowed quantities, concentration limits and preference weights. For standard book selection run `python -m lab.portfolio_selection INPUT.json` on the precomputed group portfolio replays. Use `search.maxEvaluations` without `candidates` for optional membership and legal quantities, or supply a fixed shortlist. Use the [input guide and example](../../../docs/portfolio-selection-input.md).
3. Compare each group with the equal-capital control. Give each control member an equal allowance after the common reserve. Fit permitted whole orders inside each allowance and retain idle cash. Reconcile both the fit window and the longer pre-holdout replay. Apply the 20% combined drawdown, 80% matched margin/equity and USD $300,000 gross external deposit ceilings to the entire portfolio and control. Apply stricter limits. Identify gaps and breaches.
4. Challenge member and family concentration with a removal or capped replay. Check shared instruments, directional exposure and overlapping losses. Rank feasible groups using declared preferences for growth, drawdown, smoothness, correlation and family concentration. Use deployment or average utilization objectives only for a separately requested sizing study. Report the tested domain, blocked groups, coverage and the differences from equal capital. Give the owner the receipt as a research comparison.

### Prepare the research PDF

Use the existing family-risk review below for the PDF. Its eligibility decision and risk weights have their own calculation and evidence. Attach the group comparison separately.

1. **Which strategies.** The ones the user names (desk strategies whose test is opened), or by default every strategy in `vault/2 Strategies/Passed/` whose test is opened. Strategies made outside the desk go in with `--import NAME FILE FAMILY` (paper at most). A name for the book: the user's, or "Desk book".
2. **Compute:** `poetry run python lab/book_report.py construct "<Book name>" compute` with one `--strategy "<Name>"` per named strategy (none for the default). If the script stops, report its message and stop.
3. **Read** the `numbers.md` whose path compute printed (`results/_book_constructions/<book name in lowercase with underscores>/`), all of it. For each strategy, the verdict lines of its `Test.md` and `Pass 2.md` only (grep, a few lines around): what it is meant to earn.
4. **Write** `text.md` in that same folder, sections in this order: `abstract, strategies, performance, place, diversification, exposures, stress, decision, needs, limits` (drop `exposures` only if numbers.md has no Markets section). What each says: `reference/construction-sections.md`; a full example: `reference/construction-example.md`.
5. **Build:** `poetry run python lab/book_report.py construct "<Book name>" build`. It writes `vault/4 Book/Reviews/<Book name> - Book construction.pdf`.
6. **Check** the PDF, then **reply in at most 3 lines**: the proposed book and its status, the strategy left out and why, the one finding the user must not miss (often what the book really is, from its market exposure).

The proposal is a proposal: the book starts only when the user writes it into `Book.md`.

## Rules

- Every number in the text comes from numbers.md, written as it is there (rounded the same way). The text adds the reading, never a new number. If a number you want is not there, write without it.
- The decision is the script's (`DECISION` line), in both reports. Never upgrade it. You may say what would change it.
- A suspect day listed in numbers.md is named in the diversification or limits section, with what it distorts. Never drop it, never "fix" the data yourself.
- Do not change `Book.md`: an entry, a weight or an exit happens only in the monthly slot, on the user's word.
- Never open a test, never run a backtest: a missing run is a request to the Developer.
- Write in English, in paragraphs of 3 to 6 lines, no bullet lists in the text. One sentence in bold, in the abstract: the decision and the share. Never use a long dash. Percentages as `12.5%`.
