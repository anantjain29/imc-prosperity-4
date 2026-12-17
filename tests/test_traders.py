"""Regression check: each round's trader reproduces the PnL quoted in its README.

These replay the full datasets (a few seconds per round). If a number here
changes on purpose, update the round README and the top-level README too.
"""

from __future__ import annotations

import unittest

import backtester

from .helpers import ROOT

# round -> [(day, fills, final_pnl), ...] as documented in roundN/README.md
EXPECTED = {
    3: [(0, 1228, 276_841.50), (1, 1556, 292_859.00), (2, 1471, 256_481.00)],
    4: [(0, 1306, 233_592.00), (1, 1936, 301_066.00), (2, 1936, 296_075.00)],
    5: [(2, 495, 408_877.00), (3, 474, 297_738.00), (4, 494, 366_813.00)],
}


class TraderRegressionTest(unittest.TestCase):
    def test_rounds_match_documented_pnl(self):
        for round_no, expected in EXPECTED.items():
            with self.subTest(round=round_no):
                results = backtester.run_backtest(
                    ROOT / f"round{round_no}" / "trader.py",
                    ROOT / f"round{round_no}" / "datasets",
                    jobs=0,  # one process per day
                )
                actual = [(r.day, r.fills, round(r.pnl, 2)) for r in results]
                self.assertEqual(actual, expected)


if __name__ == "__main__":
    unittest.main()
