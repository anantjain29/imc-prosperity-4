# IMC Prosperity 2026 Trading Bots

Final Python traders for IMC Prosperity 4 rounds 3, 4 and 5, the market data
released for each round, and a small toolkit for replaying and tuning them
locally: a backtester and two parameter tuners.

## Competition Result

Secured **Global Rank 340** and **India Rank 46** among **18,803 teams** from
**1,549 universities** across **117 countries** in **IMC Prosperity 4**.

## Repository Layout

```text
round3/                  Hydrogel, Velvetfruit and VEV voucher threshold strategy
  trader.py              the bot (single file, Trader.run(state) entrypoint)
  README.md              strategy notes and local backtest result
  datasets/              price and trade CSVs, days 0-2
round4/                  same products + flow skew, synthetic underlying, maker quotes, risk rooms
round5/                  50-product pair-spread / lead-lag strategy (datasets: days 2-4)

tools/
  backtester.py          replays a dataset through a trader and reports PnL
  datamodel.py           local stand-in for the competition's `datamodel` module
  directed_tuner.py      one-parameter-at-a-time tuner
  monte_carlo_tuner.py   parallel random search over several parameters
  tuning.py              code shared by the two tuners

docs/
  backtester.md          fill model, limits, PnL, flags
  tuners.md              how both tuners pick, change and score parameters

tests/                   unit tests plus a check that every round reproduces its documented PnL
```

Each `roundN/trader.py` is one self-contained file that only imports `datamodel`
and the standard library, ready to upload. They were tidied after the competition
(clearer names, comments, dead settings removed). A tick-by-tick replay of every
day confirmed they send exactly the same orders as the uploaded versions.

## Quickstart

You need Python 3.9 or newer. Nothing else: everything uses the standard
library. Run from the repo root:

```bash
python3 tools/backtester.py --trader round4/trader.py --dataset round4/datasets
```

Add `--products full` for every product's PnL, or `--products off` for daily
totals only. [docs/backtester.md](docs/backtester.md) covers all the flags.

If you have `make`, there are shortcuts:

```bash
make backtest ROUND=4   # one round
make backtest-all       # rounds 3, 4 and 5
make test               # unit tests + PnL regression check
```

## Strategy Summary

| Round | Products | Main idea |
| --- | --- | --- |
| [3](round3/README.md) | `HYDROGEL_PACK`, `VELVETFRUIT_EXTRACT`, `VEV_4000` through `VEV_5500` | Cross visible book levels only when static or model-guarded thresholds show enough edge. |
| [4](round4/README.md) | Same core products plus zero-bid handling for `VEV_6000` and `VEV_6500` | Adds Hydrogel flow skew, synthetic-underlying voucher checks, passive maker quotes, cooldowns, and spread/volume risk rooms. |
| [5](round5/README.md) | 50-product universe | Combines pair-spread, momentum/reversion, leader/follower, and Microchip lag votes into target positions of `+10` or `-10`. |

Each round's README covers the mechanics, limits, datasets and per-day
backtest results for that bot.

## Local Backtest Results

Totals from `tools/backtester.py` on the CSVs in this repo, using the default
fill model. That model only fills against visible order-book levels and values
open positions at each day's final mid price.

| Round | Days | Total PnL |
| --- | --- | ---: |
| 3 | 0, 1, 2 | 826,181.50 |
| 4 | 0, 1, 2 | 830,733.00 |
| 5 | 2, 3, 4 | 1,073,428.00 |

`tests/test_traders.py` checks these exact numbers, so they stay accurate.

## Tuning

Both tuners find a trader's class-level numeric constants (thresholds, spreads,
multipliers, ...), backtest patched copies, and rank them by risk-adjusted PnL.
See [docs/tuners.md](docs/tuners.md).

```bash
# Change one constant at a time
python3 tools/directed_tuner.py --trader round4/trader.py --dataset round4/datasets \
  --params HYDROGEL_BUY_TH HYDROGEL_SELL_TH

# Randomly change several constants at once, 8 candidates in parallel
python3 tools/monte_carlo_tuner.py --trader round5/trader.py --dataset round5/datasets \
  --trials 200 --workers 8
```

## Development

```bash
python3 -m unittest     # or: python3 -m pytest
ruff check .            # optional linter, configured in pyproject.toml
```

The tests take a few seconds. Along with unit tests for the backtester and
tuners, they replay every round and compare against the PnL in the round
READMEs. If you change a trader or the fill model on purpose, update
`EXPECTED` in `tests/test_traders.py` and the README tables together. GitHub
Actions runs the tests on Python 3.9 and 3.13, plus ruff, on every push to
`main` and every pull request.

## Notes

- The backtester is a local approximation, not the official competition engine.
  It does not model queue priority, hidden liquidity, latency, or all exchange
  edge cases.
- Only the final trader for each round is here, not the research history.
- Rounds 3 and 4 use the same price CSVs (git stores each file once). Their
  trade CSVs differ: round 4's name the buyer and seller, which the round 4
  Hydrogel flow signal relies on.
- Round 4 here has days 0-2 only. The backtester reads every
  `prices_round_*_day_*.csv` in the dataset folder, so a day 3 file added under
  the same naming pattern is picked up automatically.
