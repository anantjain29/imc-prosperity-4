#!/usr/bin/env python3
"""One-constant-at-a-time parameter tuner.

Nudges each selected class constant on its own, backtests every candidate and
ranks them by ``total_pnl - variance_penalty * daily_pnl_std``.
See docs/tuners.md.
"""

from __future__ import annotations

import argparse
import tempfile
from pathlib import Path
from typing import Dict, List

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

CSV_COLUMNS = ("name", "ok", "score", "total_pnl", "daily_std", "min_day", "updates", "trader_path", "error")


def nearby_values(constant: Constant) -> List[float]:
    """Candidate values close to ``constant``, excluding its current value."""
    value = constant.value
    if value == 0:
        values = [1.0, -1.0, 2.0, -2.0] if constant.is_int else [0.05, -0.05, 0.1, -0.1]
    elif abs(value) >= 1000:
        values = [round(value + delta, 1) for delta in (-5.0, -2.0, -1.0, 1.0, 2.0, 5.0)]
    elif abs(value) >= 100:
        values = [round(value + delta, 1) for delta in (-2.0, -1.0, 1.0, 2.0)]
    else:
        scaled = [value * m for m in (0.9, 0.95, 1.05, 1.1)]
        digits = 1 if abs(value) >= 10 else 2 if abs(value) >= 1 else 4
        values = [round(v, digits) for v in scaled]

    if constant.is_int:
        # Integer constants (lookbacks, sizes, limits) must stay integers.
        values = [float(round(v)) for v in values]
        if all(v == value for v in values):
            values = [value - 1.0, value + 1.0]

    out: List[float] = []
    for v in values:
        if v != value and v not in out:
            out.append(v)
    return out


def generate_patches(constants: List[Constant], max_patches: int) -> List[Patch]:
    patches: List[Patch] = []
    for constant in constants:
        for value in nearby_values(constant):
            patches.append(Patch(f"{constant.name}={value:g}", {constant.name: value}))
            if len(patches) >= max_patches:
                return patches
    return patches


def evaluate(
    name: str,
    trader_path: Path,
    updates: Dict[str, float],
    args: argparse.Namespace,
) -> Result:
    run = run_backtester(args.backtester, trader_path, args.dataset, args.timeout)
    return make_result(
        name,
        trader_path,
        updates,
        run,
        lambda r: r.total_pnl - args.variance_penalty * r.daily_std,
    )


def print_table(results: List[Result], limit: int = 10) -> None:
    print("NAME                         OK       SCORE      TOTAL_PNL    DAILY_STD      MIN_DAY")
    for result in results[:limit]:
        print(
            f"{result.name[:28]:<28} {str(result.ok):>3} "
            f"{result.score:>11.2f} {result.total_pnl:>14.2f} {result.daily_std:>12.2f} {result.min_day:>12.2f}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Directed one-constant-at-a-time tuner for IMC trader constants")
    parser.add_argument("--trader", required=True, type=Path)
    parser.add_argument("--dataset", required=True, type=Path)
    parser.add_argument("--backtester", type=Path, default=DEFAULT_BACKTESTER)
    parser.add_argument("--output", type=Path, default=Path("directed_tuner_results.csv"))
    parser.add_argument("--materialize-best", type=Path)
    parser.add_argument("--params", nargs="*", default=[], help="Specific class constants to tune")
    parser.add_argument("--max-params", type=int, default=12, help="Maximum auto-detected params to tune")
    parser.add_argument("--max-patches", type=int, default=40)
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--variance-penalty", type=float, default=0.5)
    args = parser.parse_args()

    source = args.trader.read_text()
    constants = numeric_constants(source)
    chosen = choose_constants(constants, args.params, args.max_params)
    if not chosen:
        raise SystemExit("No tunable constants found. Pass --params with class-level numeric constant names.")
    print("Tuning params: " + ", ".join(constant.name for constant in chosen))
    patches = generate_patches(chosen, args.max_patches)

    results: List[Result] = [evaluate("baseline", args.trader, {}, args)]
    with tempfile.TemporaryDirectory(prefix="imc_tune_") as tmp:
        for index, patch in enumerate(patches, 1):
            candidate = Path(tmp) / f"candidate_{index:03d}.py"
            candidate.write_text(patch_source(source, patch, constants))
            results.append(evaluate(patch.name, candidate, patch.updates, args))

    results.sort(key=lambda r: r.score, reverse=True)
    write_results(args.output, results, CSV_COLUMNS)
    print_table(results)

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
