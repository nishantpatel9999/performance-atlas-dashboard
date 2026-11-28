---
name: portfolio-manager
description: "Review a candidate for a systematic portfolio or construct a book from saved strategies. Use for weights, diversification, exposures, portfolio stress, book reviews, LaTeX research notes and interactive HTML portfolio reports."
---

# Portfolio Manager

For an interactive book report, open both the portfolio and its component strategies in Performance Atlas. Use the [HTML reporting guide](../../../docs/performance.md). Check each series against its own saved equity using the [visible monthly-return check](../../../docs/report-coverage.md#verify-the-monthly-returns-a-reader-sees). Identify the dates and units of positions, costs and margin before describing them as account measurements.

The question is never "is this strategy good" (the Analyst answered it) but "is the book better with it, and at which weight". The book is `vault/4 Book/Book.md`. You do the reading; `lab/book_report.py` does every number and figure, so two candidates reviewed a month apart are judged the same way.

Two reports, pick by the question:
- **Candidate review**: a book exists (`Book.md` has strategies) and one strategy is proposed for it.
- **Book construction**: there is no book yet, or the user wants a book built from a set of strategies, from scratch.
A request to build an equal-weight portfolio belongs to Book construction even when `Book.md` already contains strategies. For other requests, clarify whether the customer wants a candidate review or a new book only if the scope is unclear.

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

For an explicitly named whole-contract capital-step budget study, use the [construction gate](../../../docs/portfolio-sizing.md#construct-an-equal-target-futures-portfolio) before handing off holdings or reporting a feasible book. The family-risk weights in the research PDF use a different denominator. Freeze the universe, common target dollars, each member's order requirement, rounding and admission policy. Compute the achieved shares, including zero and over-target members. Run the gate on a supported fixed-size replay, or reconcile the matching dated account replay for changing positions and cash flows. Keep a fixed rule, a constrained search and a fractional paper benchmark separately identified. Save the source, candidate decisions, reserve, dollar drawdown and same-time utilization checks. A blocked construction has no selected holdings or performance to publish as a feasible book. Use the remaining steps for the research review.

Treat “build an equal-weight portfolio” as a book construction request. Run `sizing-search` over the permitted quantities. Default to `equal_capital` and `maximize_assigned_equity`. Freeze the fixed baseline, dated member list, opening pool, permissible lots and constraints. Record the objective separately from the equality measure. Use `maximize_assigned_equity` to maximize deployed cash divided by the fixed opening pool. It supports any equality basis with dated equity records for every member. Use `maximize_mean_utilization` only if the customer explicitly asks to optimize margin use. For ordinary equal weight use `equal_capital`, `equal_weight` or the omitted basis. Reserve common cash and divide the rest equally. Fit sourced deployment amounts to each strategy's allowance and retain idle cash there. An explicit equal deployed equity study uses `equal_equity` and a tolerance around equal shares of total deployment. A capital-step or risk-based mandate needs its own explicit name. The search supports one declared equality basis. Check each member's signed share and the maximum drift from equal shares.

Apply the hard limits to every portfolio and baseline: maximum combined drawdown 20%, required margin / matched equity 75%, and cumulative gross external deposits USD $300,000 including opening. Preserve tighter limits. Withdrawals never restore deposit headroom. Trading gains may take equity above the deposit limit. Mark missing intraday, broker or inception-to-date funding evidence unverified. Withhold a full pass and report the dates and measures verified.

Run the [whole-contract search](../../../docs/portfolio-sizing.md#optimize-a-whole-contract-portfolio). Cite each member's permitted minimum, increments and caps. Search whole sizes through affordability with the documented constraints. An observed single lot supplies no maximum. Label a single permitted mix fixed-only. Verify per-security broker and statutory requirements, concurrent marked equity and margin, reserve, risk, drawdown and any separate leverage limit. Use the established hard limits directly. Supply optional `maxRiskBps` only for a separate volatility limit in the mandate. Retain the input, status, evaluated and feasible counts, quantities, limits and rejection reasons. Freeze the selected quantities for a matched held-out comparison with the baseline. Hand the original search input and reporting frequency to the report builder. Report a bounded result with its search coverage. An unsupported or infeasible mandate has no approved optimized book.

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
