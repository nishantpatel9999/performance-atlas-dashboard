# Reinvest account equity at quarterly reviews

Use quarterly rebalancing when the mandate allows contract quantities and weights to change over time. Start with one funded account and the approved selection inputs. At each quarterly decision, the Portfolio Manager selects whole-contract positions using the latest equity and only observations available by the decision date. Gains can fund more contracts and losses can reduce size. The legal contract sizes, strategy universe, and mandate remain those documented at inception.

## Prepare the replay

| Input | Purpose |
| --- | --- |
| `selectionInput` | The original [portfolio selection input](portfolio-selection-input.md). Freeze the universe, economic families, legal sizes, objectives, evidence trail and risk limits before the first holding quarter. |
| `knownAsOf` | Date by which the full initial input was available. Record the real availability of the data at the time, including revisions. |
| `holdingDates` | The full, ordered settlement calendar for the subsequent holding quarters. Use the market calendar applicable to the input series. |
| `holdingSessions` | For every date, supply `date`, `knownAsOf` and matched `members` in the selection ledger format. Each unit carries net profit or loss, already charged costs, and the required broker and regulatory margin. |
| `quarterCloses` | Set the calendar in advance with `asOf`, `source` and `dates` (the scheduled final settlement per holding quarter). A partial quarter does not trigger the quarter-end cost test. |
| `rebalanceCosts` | A dated `asOf`, `source`, and `perContractCents` map for incremental transition costs. Supply a sourced zero if no incremental cost applies. Avoid charging trading costs already present in the unit histories twice. |

The first decision uses the initial fit window. Later decisions roll that window through the preceding close and extend the longer risk replay with known observations. Each decision applies to the following holding quarter. The simulation deducts the cost of changing the old quantities to the new ones. It carries forward the account equity, original deposits and running equity high. New profits do not consume deposit headroom. A blocked replay reports the date, reason and available history.

## Run and inspect

```sh
python -m lab.quarterly_rebalance quarterly-input.json --output quarterly-result.json
```

The release launcher provides the same `quarterly-rebalance` command. Pin one release for the replay and its report. The receipt records decision dates, input windows, quantities, weights, transition costs, measured account history and any breach. A weight is the strategy's documented capital per contract multiplied by its selected quantity and divided by opening equity for that quarter. Unassigned equity stays in the pool. Assess margin utilization separately against matched equity.

To display a replay with recorded holding marks, add this entry to the report manifest's `series` array.

```json
{"id":"quarterly","name":"Quarterly portfolio","periodsPerYear":252,"quarterlyRebalanceFile":"quarterly-input.json"}
```

Overview shows the compounded equity history and a **Quarterly rebalancing** table. Each row opens the quarter's contract quantities and capital weights. A selected date range shows decisions effective within that range, including the decision already in force on the first date. The exportable report embeds its replay inputs. Use records suitable for the report's recipients.

For acceptance, change later holding returns and rerun. Earlier choices must be identical. Reconcile each new quarter's opening equity, external deposits, changed contract sizes and costs to the prior close. A quarterly replay supports a research decision only at the observation frequency supplied.
