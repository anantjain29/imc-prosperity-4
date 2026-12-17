from __future__ import annotations

import contextlib
import io
import math
import tempfile
import unittest
from pathlib import Path

import directed_tuner
import monte_carlo_tuner
import tuning

from .helpers import write_dataset, write_trader

SOURCE = """
class Trader:
    LOOKBACK = 180
    BUY_TH = 9992.0
    SKEW_MULT = 0.75
    LIMITS = {
        "A": 200,
    }
        NOT_CLASS_LEVEL = 5
"""


class ConstantDiscoveryTest(unittest.TestCase):
    def test_finds_class_level_numeric_constants(self):
        constants = tuning.numeric_constants(SOURCE)
        self.assertEqual(set(constants), {"LOOKBACK", "BUY_TH", "SKEW_MULT"})
        self.assertTrue(constants["LOOKBACK"].is_int)
        self.assertFalse(constants["BUY_TH"].is_int)

    def test_auto_choice_uses_param_keys(self):
        constants = tuning.numeric_constants(SOURCE)
        chosen = tuning.choose_constants(constants, [], max_params=12)
        self.assertEqual([c.name for c in chosen], ["BUY_TH", "SKEW_MULT"])

    def test_named_choice_skips_unknown(self):
        constants = tuning.numeric_constants(SOURCE)
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            chosen = tuning.choose_constants(constants, ["LOOKBACK", "NOPE"], max_params=12)
        self.assertEqual([c.name for c in chosen], ["LOOKBACK"])
        self.assertIn("NOPE", stderr.getvalue())


class PatchSourceTest(unittest.TestCase):
    def test_int_constants_stay_int_literals(self):
        constants = tuning.numeric_constants(SOURCE)
        patched = tuning.patch_source(SOURCE, tuning.Patch("p", {"LOOKBACK": 179.0, "BUY_TH": 9990.5}), constants)
        self.assertIn("    LOOKBACK = 179\n", patched)
        self.assertIn("    BUY_TH = 9990.5\n", patched)
        self.assertIn('"A": 200', patched)

    def test_only_the_value_changes(self):
        source = "class T:\n    A_TH = 1.0\n\n    B_TH = 2\n\n    def run(self):\n        pass\n"
        constants = tuning.numeric_constants(source)
        patched = tuning.patch_source(source, tuning.Patch("p", {"A_TH": 1.5, "B_TH": 3.0}), constants)
        self.assertEqual(patched, source.replace("1.0", "1.5").replace("= 2", "= 3"))

    def test_trailing_comment_is_kept(self):
        source = "class T:\n    MAX_SPREAD = 28  # wider: reduce-only\n    NOT_A_CONST = 5 if True else 3\n"
        constants = tuning.numeric_constants(source)
        self.assertEqual(set(constants), {"MAX_SPREAD"})
        patched = tuning.patch_source(source, tuning.Patch("p", {"MAX_SPREAD": 30.0}), constants)
        self.assertEqual(patched, source.replace("= 28", "= 30"))

    def test_unknown_constant_raises(self):
        constants = {"MISSING": tuning.Constant("MISSING", 1.0, False)}
        with self.assertRaises(RuntimeError):
            tuning.patch_source(SOURCE, tuning.Patch("p", {"MISSING": 2.0}), constants)


class CandidateGenerationTest(unittest.TestCase):
    def test_directed_int_candidates_are_whole_numbers(self):
        values = directed_tuner.nearby_values(tuning.Constant("LIMIT", 10.0, True))
        self.assertEqual(values, [9.0, 11.0])
        values = directed_tuner.nearby_values(tuning.Constant("KEEP", 180.0, True))
        self.assertEqual(values, [178.0, 179.0, 181.0, 182.0])

    def test_directed_float_candidates(self):
        values = directed_tuner.nearby_values(tuning.Constant("MULT", 0.75, False))
        self.assertEqual(values, [0.675, 0.7125, 0.7875, 0.825])
        self.assertNotIn(9992.0, directed_tuner.nearby_values(tuning.Constant("TH", 9992.0, False)))

    def test_monte_carlo_is_seeded_and_keeps_ints(self):
        constants = list(tuning.numeric_constants(SOURCE).values())
        first = monte_carlo_tuner.generate_patches(constants, trials=20, seed=7, mutation_rate=0.5, nudge_scale=1.0)
        again = monte_carlo_tuner.generate_patches(constants, trials=20, seed=7, mutation_rate=0.5, nudge_scale=1.0)
        self.assertEqual(first, again)
        for patch in first:
            self.assertTrue(patch.updates)
            if "LOOKBACK" in patch.updates:
                self.assertEqual(patch.updates["LOOKBACK"], int(patch.updates["LOOKBACK"]))


class MetricsTest(unittest.TestCase):
    def test_max_drawdown(self):
        self.assertEqual(tuning.max_drawdown([10, -4, -3, 8, -20]), 20)
        self.assertEqual(tuning.max_drawdown([1, 2, 3]), 0)

    def test_sharpe(self):
        self.assertAlmostEqual(tuning.sharpe_ratio([1.0, 3.0]), 2.0 * math.sqrt(2))
        self.assertEqual(tuning.sharpe_ratio([5.0, 5.0]), float("inf"))


class RunBacktesterTest(unittest.TestCase):
    def test_reads_daily_pnl_from_backtester(self):
        with tempfile.TemporaryDirectory() as tmp:
            dataset = write_dataset(Path(tmp) / "data")
            trader = write_trader(Path(tmp) / "trader.py")
            run = tuning.run_backtester(tuning.DEFAULT_BACKTESTER, trader, dataset, timeout=60, jobs=1)
        self.assertTrue(run.ok, run.error)
        self.assertEqual(run.days, [2.0])

    def test_broken_trader_is_reported_not_raised(self):
        with tempfile.TemporaryDirectory() as tmp:
            dataset = write_dataset(Path(tmp) / "data")
            trader = write_trader(Path(tmp) / "trader.py", "class Trader:\n    def run(self, state):\n        1 / 0\n")
            run = tuning.run_backtester(tuning.DEFAULT_BACKTESTER, trader, dataset, timeout=60, jobs=1)
            result = tuning.make_result("bad", trader, {}, run, lambda r: r.total_pnl)
        self.assertFalse(result.ok)
        self.assertIn("ZeroDivisionError", result.error)
        self.assertEqual(result.score, float("-inf"))


if __name__ == "__main__":
    unittest.main()
