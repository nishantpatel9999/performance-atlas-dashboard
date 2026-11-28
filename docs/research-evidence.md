# Research evidence

Before looking at profit, save a JSON plan with hypothesis, mechanism, comparison, frequency,
costs, turnover_estimate, turnover_basis, rejection_rules, split, universe, execution, leverage,
liquidation and inputs. Explain any inapplicable fields. Estimate turnover from training signals.
Each inputs entry declares a project-relative path, source, retrieved date, coverage and omissions.
Include every file the strategy reads, including funding, rates and external settings. The receipt
fingerprints the declared files. It cannot discover an undeclared input.

1. Run `python -m lab.research_evidence plan "Strategy Name" plan.json`. Keep the returned
   revision. Record an amendment with the same command plus `--reason TEXT --counts yes|no`.
   Record both scores when daily and monthly readings disagree. Use the predeclared frequency.
2. Use `python -m lab.research_evidence run strategies/example.py train base 000001 attempt --counts yes`.
   Use validation or train+validation for the period and validation for the purpose when freezing
   the candidate. Supply strategy-specific settings with `--kwargs '{"delay": 1}'` when appropriate.
   The variant passed to the runner must match the variant recorded for the final run. Strategies
   that rename their variant or use another invocation need an adapter. Run comparisons and cost or
   delay stresses with the corresponding purpose and an explicit attempt decision.
3. The saver records each completed run and its receipt. Legacy direct callers record the inputs
   as unspecified unless supplied. Use `python lab/trials.py sync` after a ledger interruption.
   Use the existing trials add command to classify a legacy row. Include material adverse stress
   results, their run IDs, data coverage, and the raw and adjusted scores in each admission decision.
4. After validation, use `python lab/run_test.py strategies/example.py --variant base --approve VALIDATION_RUN`
   with the project-relative saved run directory. The approval freezes the validation invocation,
   strategy and engine fingerprints, declared data snapshots, and plan revision. Opening the final
   period remains a separate human decision. The existing batch and single commands verify the
   approved configuration before reserving each test.
5. A reservation consumes the holdout even if the process fails. Use `--recover` on the same runner
   to finalize a completed return without executing the strategy. A failure before the return
   checkpoint requires a recorded incomplete verdict. Keep its partial artifacts and use fresh
   evidence for a future test. Preserve old mismatches and sealed records. Historical results without
   receipts have unknown input identity.

Save the dated plan, amendments, approval, receipts, ledger and final verdict with the private project.
