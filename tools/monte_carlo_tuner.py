#!/usr/bin/env python3
"""Parallel Monte Carlo parameter tuner.

Randomly nudges several class constants at once near their current values,
backtests the candidates in parallel and ranks them by a risk-adjusted score.
See docs/tuners.md.
"""

from __future__ import annotations

import argparse
import os
import random
import tempfile
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Sequence

from tuning import (
    DEFAULT_BACKTESTER,
    Constant,
    Patch,
    Result,
    choose_constants,
    make_result,
    numeric_constants,
    patch_source,
    run_backtester,
    write_results,
)

SCORE_MODES = ("mean_std", "total_std", "sharpe", "std", "total")
CSV_COLUMNS = (
    "name",
    "ok",
    "score",
    "total_pnl",
    "mean_daily_pnl",
    "daily_std",
    "sharpe",
    "max_drawdown",
    "min_day",
    "updates",
    "trader_path",
    "error",
)


def rounded_value(value: float, is_int: bool) -> float:
    if is_int:
        return float(int(round(value)))
    if abs(value) >= 100:
        return round(value, 1)
    if abs(value) >= 10:
        return round(value, 2)
    if abs(value) >= 1:
        return round(value, 3)
    return round(value, 5)


def perturb_constant(constant: Constant, rng: random.Random, nudge_scale: float) -> float:
    base = constant.value
    scale = max(0.0, nudge_scale)

    if base == 0:
        value = rng.uniform(-0.1, 0.1) * scale
    elif abs(base) >= 1000:
        value = base + rng.uniform(-5.0, 5.0) * scale
    elif abs(base) >= 100:
        value = base + rng.uniform(-2.0, 2.0) * scale
    else:
        # Small constants usually behave more naturally under relative nudges.
        width = 0.10 * scale
        value = base * (1.0 + rng.uniform(-width, width))

    value = rounded_value(value, constant.is_int)
    if value == base:
        step = 1.0 if constant.is_int else max(abs(base) * 0.01, 0.0001)
        value = rounded_value(base + rng.choice((-step, step)), constant.is_int)
    return value


def generate_patches(
    constants: Sequence[Constant],
    trials: int,
    seed: int,
    mutation_rate: float,
    nudge_scale: float,
) -> List[Patch]:
    rng = random.Random(seed)
    mutation_rate = min(1.0, max(0.0, mutation_rate))
    patches: List[Patch] = []

    for trial in range(1, trials + 1):
        updates: Dict[str, float] = {}
        for constant in constants:
            if rng.random() <= mutation_rate:
                updates[constant.name] = perturb_constant(constant, rng, nudge_scale)

        if not updates and constants:
            constant = rng.choice(list(constants))
            updates[constant.name] = perturb_constant(constant, rng, nudge_scale)

        patches.append(Patch(name=f"trial_{trial:04d}", updates=updates))

    return patches


def score(result: Result, score_mode: str, std_penalty: float) -> float:
    if score_mode == "mean_std":
        return result.mean_daily_pnl - std_penalty * result.daily_std
    if score_mode == "total_std":
        return result.total_pnl - std_penalty * result.daily_std
    if score_mode == "sharpe":
        return result.sharpe
    if score_mode == "std":
        return -result.daily_std
    if score_mode == "total":
        return result.total_pnl
    raise ValueError(f"Unknown score mode: {score_mode}")


def evaluate_candidate(
    name: str,
    trader_path: Path,
    updates: Dict[str, float],
    backtester: Path,
    dataset: Path,
    timeout: int,
    score_mode: str,
    std_penalty: float,
) -> Result:
    # Candidates already run in parallel, so each backtest uses one process.
    run = run_backtester(backtester, trader_path, dataset, timeout, jobs=1)
    return make_result(name, trader_path, updates, run, lambda r: score(r, score_mode, std_penalty))


def print_table(results: Sequence[Result], limit: int) -> None:
    print("NAME             OK        SCORE      TOTAL_PNL       MEAN       STD    SHARPE    MAX_DD    MIN_DAY")
    for result in results[:limit]:
        print(
            f"{result.name[:15]:<15} {str(result.ok):>3} "
            f"{result.score:>12.2f} {result.total_pnl:>14.2f} {result.mean_daily_pnl:>10.2f} "
            f"{result.daily_std:>9.2f} {result.sharpe:>9.3f} {result.max_drawdown:>9.2f} {result.min_day:>10.2f}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Parallel Monte Carlo tuner for nearby IMC trader constants")
    parser.add_argument("--trader", required=True, type=Path)
    parser.add_argument("--dataset", required=True, type=Path)
    parser.add_argument("--backtester", type=Path, default=DEFAULT_BACKTESTER)
    parser.add_argument("--output", type=Path, default=Path("monte_carlo_tuner_results.csv"))
    parser.add_argument("--materialize-best", type=Path)
    parser.add_argument("--params", nargs="*", default=[], help="Specific class constants to tune")
    parser.add_argument("--max-params", type=int, default=12, help="Maximum auto-detected params to perturb")
    parser.add_argument("--trials", type=int, default=100)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--nudge-scale", type=float, default=1.0)
    parser.add_argument("--mutation-rate", type=float, default=0.35)
    parser.add_argument("--std-penalty", type=float, default=1.0)
    parser.add_argument(
        "--score-mode",
        choices=SCORE_MODES,
        default="mean_std",
        help="Ranking metric; mean_std is mean_daily_pnl - std_penalty * daily_std",
    )
    parser.add_argument("--top", type=int, default=10, help="Rows to print after sorting")
    args = parser.parse_args()

    source = args.trader.read_text()
    constants = numeric_constants(source)
    chosen = choose_constants(constants, args.params, args.max_params)
    if not chosen:
        raise SystemExit("No tunable constants found. Pass --params with class-level numeric constant names.")
    print("Tuning params: " + ", ".join(constant.name for constant in chosen))

    patches = generate_patches(
        constants=chosen,
        trials=max(0, args.trials),
        seed=args.seed,
        mutation_rate=args.mutation_rate,
        nudge_scale=args.nudge_scale,
    )

    common = (args.backtester, args.dataset, args.timeout, args.score_mode, args.std_penalty)
    results: List[Result] = [evaluate_candidate("baseline", args.trader, {}, *common)]

    with tempfile.TemporaryDirectory(prefix="imc_mc_tune_") as tmp:
        jobs = []
        for index, patch in enumerate(patches, 1):
            candidate = Path(tmp) / f"candidate_{index:04d}.py"
            candidate.write_text(patch_source(source, patch, constants))
            jobs.append((patch, candidate))

        with ProcessPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futures = [
                pool.submit(evaluate_candidate, patch.name, candidate, patch.updates, *common)
                for patch, candidate in jobs
            ]
            for future in as_completed(futures):
                results.append(future.result())

    results.sort(key=lambda result: result.score, reverse=True)
    write_results(args.output, results, CSV_COLUMNS)
    print_table(results, args.top)

    best = results[0]
    if args.materialize_best:
        if best.updates:
            args.materialize_best.write_text(patch_source(source, Patch(best.name, best.updates), constants))
            print(f"\nBest patched trader written to {args.materialize_best}")
        else:
            print("\nBaseline ranked best; no patched trader written.")

    print(f"\nFull results written to {args.output}")


if __name__ == "__main__":
    main()
