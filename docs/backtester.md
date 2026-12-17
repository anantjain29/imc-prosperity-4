# Backtester

`tools/backtester.py` is a small local simulator for the traders and CSV
datasets in this repo. It needs nothing beyond the Python standard library.

## Usage

Run from the repo root:

```bash
python3 tools/backtester.py --trader round3/trader.py --dataset round3/datasets
```

| Flag | Default | Meaning |
| --- | --- | --- |
| `--trader PATH` | required | Python file that defines `Trader` with a `run(state)` method |
| `--dataset DIR` | required | Folder of `prices_round_R_day_D.csv` and matching `trades_round_R_day_D.csv` files |
| `--products {summary,full,off}` | `summary` | Per-product PnL: top 15, all, or none |
| `--fill-model {visible_book_crossing,market_trades}` | `visible_book_crossing` | See [Fill model](#fill-model) |
| `--jobs N` | `0` (auto) | Parallel day workers; auto uses one per day, up to the CPU count; `1` runs sequentially |
| `--json` | off | Print machine-readable results instead of the table (the tuners use this) |

Examples:

```bash
python3 tools/backtester.py --trader round5/trader.py --dataset round5/datasets --products full
python3 tools/backtester.py --trader round4/trader.py --dataset round4/datasets --fill-model market_trades
python3 tools/backtester.py --trader round3/trader.py --dataset round3/datasets --json
```

Each day file is replayed independently from a flat position with empty
`traderData`, so days can run in parallel.

## The `datamodel` module

Traders start with `from datamodel import ...`, the module the competition
provides at runtime. `tools/datamodel.py` is a local stand-in with the classes
these traders use (`Order`, `OrderDepth`, `TradingState`, `Trade`, ...). The
backtester makes it importable under the bare name `datamodel`, and
`pyproject.toml` points editors at `tools/` so the import resolves there too.

## Position limits

| Round | Limits |
| --- | --- |
| 3, 4 | `HYDROGEL_PACK` and `VELVETFRUIT_EXTRACT`: 200; every `VEV_*` voucher: 300 |
| 5 | every product: 10 |

Any product without a listed limit gets 10. Orders are clipped so the position
never passes the limit. The real exchange rejects the whole batch for that
product instead, so a trader that over-orders looks better here than it would
live.

## Fill model

Each timestamp in the price CSV becomes one `TradingState`. The trader's orders
are matched immediately, and `own_trades` on the next tick reports the fills.

The default `visible_book_crossing` model fills an order only when it crosses
visible book levels:

- buy orders fill against asks priced at or below the order price;
- sell orders fill against bids priced at or above the order price;
- fills consume visible volume level by level, at the book's price;
- orders are clipped to position limits first.

The `market_trades` model does all of that, then tries to fill whatever is left
of an order against that timestamp's market trades from the trades CSV. Resting
buys fill against trades at or below the order price, and resting sells against
trades at or above it. These fills happen at the order's own price and use up
the trade's volume.

## PnL

Cash changes as orders fill. At the end of each day, open positions are valued
at that day's last mid price:

```text
product_pnl = cash + position * last_mid_price
day_pnl     = sum of product_pnl
```

Per-product rows are sorted by absolute PnL, then by name, so the output is
the same on every run.

## Simplifications

The backtester is deliberately small and readable. It does not model hidden
liquidity, queue priority, latency, the exchange's exact matching rules beyond
visible levels, or conversions. Use it for fast iteration and sanity checks,
not as a forecast of exchange PnL.
