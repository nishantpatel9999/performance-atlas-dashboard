# data

Scripts that download the market data of the pod. The data itself is never committed: each user builds it on their own machine, from the original public sources, for their own research.

```
poetry run python data/get_crypto_daily.py           # Binance USDT perps, daily, 2019-09 to 2026-09 -> data/crypto/
poetry run python data/get_fx_daily.py               # 9 FX majors against USD, daily (FRED H.10, noon NY), 2008-01 to 2026-09 -> data/fx/
poetry run python data/get_rates.py                  # G10 rates, T-bill, policy rates, CPI, US curve (FRED) -> data/rates/
poetry run python data/get_etf_daily.py              # about 220 ETFs (indexes, sectors, countries, bonds of every maturity, commodities...), daily, 2005-01 to 2026-09 (Yahoo Finance) -> data/etf/
```

Each script writes a quality report next to its files: read it once.

Raw data is read only. The test period is sealed by `lab.data.load` until a human opens it.

Each dataset has a data card in `vault/Toolbox/Data/`: source, licence, period, known gaps. The Data seat reads it before every check.


### Execution evidence for a new strategy

Set the signal availability and eligible fill before training. The engine indexes bars by
opening time. Use `execution="next_close"` for completed-close signals and price them at
the following observed market bar close. Use `preclose` for targets already known before
that close. Supply executable quotes when available. A mark or fallback last price is a
modeled fill. Unquoted orders expire, held exposure carries through gaps and terminal
marks can stay stale. Inspect stale and missed-order counts. Supply a documented
settlement price in the bar panel for an actual delisting settlement.

For carry-sensitive runs supply verified bar/symbol funding coverage, including evidenced
no-print intervals. An explicitly uncovered held interval stops the run. With print-only
data, the receipt counts unverified intervals. A known liquidation timestamp excludes
funding at and after liquidation. With ambiguous within-bar ordering the engine chooses
the worst feasible funding prefix and counts the ambiguity. Liquidation triggers remain
modeled threshold fills subject to available high/low marks.

The frozen example projects default to legacy close fills, last-mark exits, and
full-bar funding. Preserve their verdicts. On unsealed data run the ETF and crypto
strategies with `--execution next_close` and compare the net results with their legacy
runs. SPY Volatility Managed uses the previous month's signal and the first close
of the next month. Its timing control is `--delay 1`. For Crypto Thin Losers also run
`python strategies/crypto_thin_losers.py --period validation --capacity-usd 100000
--participation 0.01 --quote-usd 1` (one command). This last argument is a modeled
USD per USDT rate. The capacity test clips each order to a declared share of bar
turnover, expires the residual, doubles costs and tests ten times the initial capital.
It models available volume at the close. Only order-book or fill evidence establishes
actual depth at that price. Record the stress run IDs and effects on admission.
