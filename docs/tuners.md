# Parameter tuners

Two tuners search near a trader's current parameter values:

| Tool | Search | Use it to |
| --- | --- | --- |
| `tools/directed_tuner.py` | Changes one constant at a time, sequentially | See which single parameter change helps |
| `tools/monte_carlo_tuner.py` | Randomly changes several constants at once, in parallel | Look for interactions around a good baseline |

Both rely on `tools/tuning.py`. They read the trader file and pick numeric
constants, write a patched copy of the file for each candidate, backtest each
copy in a fresh process, then rank the results.

## What counts as a parameter

A tunable parameter is a **class-level constant assigned a plain number**, with
four spaces of indent:

```python
class Trader:
    HYDROGEL_BUY_TH = 9992.0     # tunable (float)
    UNDERLYING_LOOKBACK = 5      # tunable (int: candidates stay whole numbers)
    BUY_TH = {"VEV_4000": 1225.0}   # not tunable: dict entries are skipped
```

A trailing comment on the line is fine, and patched copies keep it.

Pass `--params NAME ...` to choose parameters explicitly; unknown names are
reported and skipped. Without `--params`, both tools auto-pick up to
`--max-params` (default 12) constants whose names contain one of:

```text
TH, LIMIT, SPREAD, WIDTH, MULT, CAP, ALPHA, WEIGHT, QTY, DECAY
```

Integer constants (lookbacks, sizes, limits) only ever get integer values, so
the patched trader keeps working where the value is used as an index or a
length.

## Directed tuner

```bash
python3 tools/directed_tuner.py \
  --trader round4/trader.py \
  --dataset round4/datasets \
  --params HYDROGEL_BUY_TH HYDROGEL_SELL_TH
```

Candidates for each constant:

| Current value | Candidates |
| --- | --- |
| `>= 1000` | ±1, ±2, ±5 |
| `>= 100` | ±1, ±2 |
| smaller | ×0.90, ×0.95, ×1.05, ×1.10 |
| `0` | ±0.05, ±0.1 (ints: ±1, ±2) |

`--max-patches` (default 40) caps the total number of candidates.

Score:

```text
score = total_pnl - variance_penalty * daily_pnl_std     (--variance-penalty, default 0.5)
```

Raise the penalty to favour smoother day-to-day results; lower it to rank closer
to raw PnL.

## Monte Carlo tuner

```bash
python3 tools/monte_carlo_tuner.py \
  --trader round5/trader.py \
  --dataset round5/datasets \
  --trials 200 \
  --workers 8
```

Each trial changes a random subset of the chosen parameters. Each parameter is
included with probability `--mutation-rate` (default `0.35`), and every trial
changes at least one. The size of each change:

- values `>= 1000` move by up to ±5, and values `>= 100` by up to ±2;
- smaller values are scaled by up to ±10%;
- `--nudge-scale` widens (`2.0`) or narrows (`0.5`) every change.

The same `--seed` (default 1) always generates the same trials.

Every candidate reports total PnL, mean daily PnL, daily PnL standard deviation,
a Sharpe-like ratio (`mean / std * sqrt(days)`), max drawdown of cumulative
daily PnL, and worst day. `--score-mode` picks the ranking:

| Mode | Score |
| --- | --- |
| `mean_std` (default) | `mean_daily_pnl - std_penalty * daily_pnl_std` |
| `total_std` | `total_pnl - std_penalty * daily_pnl_std` |
| `sharpe` | Sharpe-like ratio |
| `std` | lowest daily standard deviation |
| `total` | raw total PnL |

`--std-penalty` defaults to `1.0`.

## Shared options and output

| Flag | Meaning |
| --- | --- |
| `--output PATH` | Ranked results CSV (default `directed_tuner_results.csv` / `monte_carlo_tuner_results.csv`) |
| `--materialize-best PATH` | Write the best-scoring patched trader to `PATH` (nothing is written if the baseline wins) |
| `--timeout SECONDS` | Per-candidate backtest timeout (default 180); a timeout is recorded as a failed candidate |
| `--backtester PATH` | Backtester to run (default `tools/backtester.py`) |

The CSV has one row per candidate, including the baseline. It lists the
parameter values tested and, for failed candidates, the error message. Result
CSVs and `*_best.py` files are git-ignored.

Keep in mind that tuning on three days of data overfits easily. A change worth
a few hundred PnL is well inside the noise.
