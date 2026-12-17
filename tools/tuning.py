"""Shared plumbing for the parameter tuners.

Both tuners work the same way: find class-level numeric constants in a trader
file, write patched copies of the file with new values, backtest each copy in
a subprocess, and rank the results. Only the way candidates are generated
differs, and that lives in each tuner script.
"""

from __future__ import annotations

import csv
import json
import math
import re
import statistics
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

# A class-level constant: exactly four spaces of indent, UPPER_CASE name,
# plain numeric literal, optional trailing comment. Dicts, tuples and
# expressions are not tunable. Only spaces/tabs around the parts: `\s` would
# also match the newline and eat the following line break.
_TRAIL = r"(?P<trail>[ \t]*(?:#.*)?)$"
ASSIGN_RE = re.compile(
    r"^(?P<indent> {4})(?P<name>[A-Z][A-Z0-9_]+)[ \t]*=[ \t]*(?P<value>-?\d+(?:\.\d+)?)" + _TRAIL,
    re.MULTILINE,
)

# Name fragments that mark a constant as a likely strategy parameter when
# --params is not given.
PARAM_KEYS = ("TH", "LIMIT", "SPREAD", "WIDTH", "MULT", "CAP", "ALPHA", "WEIGHT", "QTY", "DECAY")

DEFAULT_BACKTESTER = Path(__file__).with_name("backtester.py")


@dataclass(frozen=True)
class Constant:
    name: str
    value: float
    is_int: bool


@dataclass(frozen=True)
class Patch:
    name: str
    updates: Dict[str, float]


@dataclass
class Result:
    name: str
    ok: bool
    score: float
    total_pnl: float
    mean_daily_pnl: float
    daily_std: float
    sharpe: float
    max_drawdown: float
    min_day: float
    trader_path: Path
    updates: Dict[str, float] = field(default_factory=dict)
    error: str = ""


# --- finding and patching constants -------------------------------------------------


def numeric_constants(source: str) -> Dict[str, Constant]:
    constants: Dict[str, Constant] = {}
    for match in ASSIGN_RE.finditer(source):
        raw = match.group("value")
        name = match.group("name")
        constants[name] = Constant(name=name, value=float(raw), is_int="." not in raw)
    return constants


def choose_constants(constants: Dict[str, Constant], names: Sequence[str], max_params: int) -> List[Constant]:
    """Return the constants named in ``names``, or auto-pick up to ``max_params``."""
    if names:
        missing = [name for name in names if name not in constants]
        if missing:
            print(f"Skipping unknown params: {', '.join(missing)}", file=sys.stderr)
        return [constants[name] for name in names if name in constants]

    picked = [c for name, c in constants.items() if any(key in name for key in PARAM_KEYS)]
    return picked[:max_params]


def format_literal(value: float, original: Constant) -> str:
    if original.is_int:
        return str(int(round(value)))
    return repr(float(value))


def patch_source(source: str, patch: Patch, constants: Dict[str, Constant]) -> str:
    updated = source
    for name, value in patch.updates.items():
        literal = format_literal(value, constants[name])
        pattern = rf"^(?P<indent> {{4}}){re.escape(name)}[ \t]*=[ \t]*-?\d+(?:\.\d+)?" + _TRAIL
        updated, count = re.subn(
            pattern,
            lambda m, n=name, v=literal: f"{m.group('indent')}{n} = {v}{m.group('trail')}",
            updated,
            count=1,
            flags=re.MULTILINE,
        )
        if count != 1:
            raise RuntimeError(f"Could not patch {name}")
    return updated


# --- running and scoring ------------------------------------------------------------


@dataclass
class BacktestRun:
    ok: bool
    days: List[float]
    error: str = ""


def run_backtester(
    backtester: Path,
    trader: Path,
    dataset: Path,
    timeout: int,
    jobs: Optional[int] = None,
) -> BacktestRun:
    """Backtest ``trader`` in a fresh interpreter and return its daily PnL."""
    cmd = [sys.executable, str(backtester), "--trader", str(trader), "--dataset", str(dataset), "--json"]
    if jobs is not None:
        cmd += ["--jobs", str(jobs)]
    try:
        proc = subprocess.run(cmd, text=True, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return BacktestRun(False, [], f"timed out after {timeout}s")

    if proc.returncode != 0:
        lines = (proc.stderr or proc.stdout).strip().splitlines()
        return BacktestRun(False, [], lines[-1] if lines else f"backtester exited with {proc.returncode}")
    try:
        payload = json.loads(proc.stdout)
        days = [float(day["pnl"]) for day in payload["days"]]
    except (ValueError, KeyError, TypeError) as exc:
        return BacktestRun(False, [], f"could not parse backtester output: {exc}")
    if not days:
        return BacktestRun(False, [], "backtester returned no days")
    return BacktestRun(True, days)


def max_drawdown(days: Sequence[float]) -> float:
    equity = 0.0
    peak = 0.0
    worst = 0.0
    for pnl in days:
        equity += pnl
        peak = max(peak, equity)
        worst = min(worst, equity - peak)
    return abs(worst)


def sharpe_ratio(days: Sequence[float]) -> float:
    """Mean over std of daily PnL, scaled by sqrt(number of days)."""
    mean = statistics.mean(days)
    std = statistics.pstdev(days) if len(days) > 1 else 0.0
    if std == 0:
        return math.copysign(float("inf"), mean) if mean != 0 else 0.0
    return (mean / std) * math.sqrt(len(days))


def make_result(name: str, trader_path: Path, updates: Dict[str, float], run: BacktestRun, score_fn) -> Result:
    """Build a Result from a backtest run; ``score_fn(result)`` sets the score."""
    if not run.ok:
        return Result(
            name=name,
            ok=False,
            score=float("-inf"),
            total_pnl=float("-inf"),
            mean_daily_pnl=float("-inf"),
            daily_std=float("inf"),
            sharpe=float("-inf"),
            max_drawdown=float("inf"),
            min_day=float("-inf"),
            trader_path=trader_path,
            updates=updates,
            error=run.error,
        )

    days = run.days
    result = Result(
        name=name,
        ok=True,
        score=0.0,
        total_pnl=float(sum(days)),
        mean_daily_pnl=statistics.mean(days),
        daily_std=statistics.pstdev(days) if len(days) > 1 else 0.0,
        sharpe=sharpe_ratio(days),
        max_drawdown=max_drawdown(days),
        min_day=min(days),
        trader_path=trader_path,
        updates=updates,
    )
    result.score = score_fn(result)
    return result


# --- output -------------------------------------------------------------------------


def format_number(value: float) -> str:
    if math.isinf(value):
        return "inf" if value > 0 else "-inf"
    if math.isnan(value):
        return "nan"
    return f"{value:.4f}"


def write_results(path: Path, results: Iterable[Result], columns: Sequence[str]) -> None:
    """Write ``results`` to CSV with the given Result attribute names as columns."""
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(columns))
        writer.writeheader()
        for result in results:
            row = {}
            for column in columns:
                value = getattr(result, column)
                if column == "ok":
                    value = int(value)
                elif isinstance(value, float):
                    value = format_number(value)
                elif isinstance(value, dict):
                    value = repr(value)
                else:
                    value = str(value)
                row[column] = value
            writer.writerow(row)
