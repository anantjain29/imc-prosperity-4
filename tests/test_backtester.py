from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import backtester
from datamodel import Order, OrderDepth, Trade

from .helpers import BUY_ONE_TRADER, write_dataset, write_trader


def book(bids=None, asks=None) -> OrderDepth:
    """Asks are given as positive volumes and stored negative, like the exchange."""
    return OrderDepth(
        buy_orders=dict(bids or {}),
        sell_orders={price: -volume for price, volume in (asks or {}).items()},
    )


class ExecuteOrdersTest(unittest.TestCase):
    def execute(
        self, orders, depth, position=None, limits=None, market_trades=None, fill_model="visible_book_crossing"
    ):
        position = dict(position or {})
        cash = {}
        own = backtester.execute_orders(
            orders,
            {"X": depth},
            position,
            cash,
            limits or {"X": 100},
            timestamp=0,
            market_trades=market_trades,
            fill_model=fill_model,
        )
        return own, position, cash

    def test_buy_walks_asks_up_to_limit_price(self):
        depth = book(asks={10: 2, 11: 3, 12: 5})
        own, position, cash = self.execute({"X": [Order("X", 11, 4)]}, depth)
        self.assertEqual(position["X"], 4)
        self.assertEqual(cash["X"], -(10 * 2 + 11 * 2))
        self.assertEqual([(t.price, t.quantity) for t in own["X"]], [(10, 2), (11, 2)])
        self.assertEqual(depth.sell_orders, {11: -1, 12: -5})

    def test_sell_walks_bids_down_to_limit_price(self):
        depth = book(bids={10: 2, 9: 3, 8: 5})
        _, position, cash = self.execute({"X": [Order("X", 9, -10)]}, depth)
        self.assertEqual(position["X"], -5)
        self.assertEqual(cash["X"], 10 * 2 + 9 * 3)

    def test_orders_are_clipped_to_position_limit(self):
        depth = book(asks={10: 50})
        _, position, _ = self.execute({"X": [Order("X", 10, 30)]}, depth, position={"X": 95})
        self.assertEqual(position["X"], 100)

    def test_passive_order_needs_market_trades_model(self):
        trades = {"X": [Trade("X", 9, 4)]}
        depth = book(asks={12: 5})
        _, position, _ = self.execute({"X": [Order("X", 10, 3)]}, depth, market_trades=trades)
        self.assertEqual(position.get("X", 0), 0)

        depth = book(asks={12: 5})
        _, position, cash = self.execute(
            {"X": [Order("X", 10, 3)]}, depth, market_trades=trades, fill_model="market_trades"
        )
        self.assertEqual(position["X"], 3)
        self.assertEqual(cash["X"], -30)  # fills at our price, not the trade price
        self.assertEqual(trades["X"][0].quantity, 1)  # market volume is consumed


class CsvLoadingTest(unittest.TestCase):
    def test_finds_days_and_matching_trade_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            dataset = write_dataset(Path(tmp), round_no=4, day=2)
            (dataset / "prices_round_4_day_3.csv").write_text("day;timestamp;product\n")
            files = backtester.csv_files(dataset)
        self.assertEqual([(r, d) for r, d, _, _ in files], [(4, 2), (4, 3)])
        self.assertIsNotNone(files[0][3])
        self.assertIsNone(files[1][3])

    def test_grouped_books_builds_depths_and_mids(self):
        with tempfile.TemporaryDirectory() as tmp:
            dataset = write_dataset(Path(tmp))
            ticks = list(backtester.grouped_books(dataset / "prices_round_3_day_0.csv"))
        self.assertEqual([ts for ts, _, _ in ticks], [0, 100])
        _, depths, mids = ticks[0]
        self.assertEqual(depths["WIDGET"].buy_orders, {99: 5, 98: 5})
        self.assertEqual(depths["WIDGET"].sell_orders, {101: -5, 102: -5})
        self.assertEqual(mids["WIDGET"], 100.0)

    def test_market_trades_are_grouped_by_timestamp_and_symbol(self):
        with tempfile.TemporaryDirectory() as tmp:
            dataset = write_dataset(Path(tmp))
            trades = backtester.load_market_trades(dataset / "trades_round_3_day_0.csv")
        (trade,) = trades[100]["WIDGET"]
        self.assertEqual((trade.price, trade.quantity, trade.buyer, trade.seller), (104, 3, "A", "B"))

    def test_missing_dataset_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(RuntimeError):
            backtester.csv_files(Path(tmp))


class LimitsTest(unittest.TestCase):
    def test_round_limits(self):
        self.assertEqual(backtester.limits_for(4, [])["VEV_6500"], 300)
        self.assertEqual(backtester.limits_for(3, [])["HYDROGEL_PACK"], 200)
        self.assertEqual(backtester.limits_for(5, ["A", "B"]), {"A": 10, "B": 10})

    def test_limits_are_copies(self):
        backtester.limits_for(3, [])["HYDROGEL_PACK"] = 1
        self.assertEqual(backtester.limits_for(4, [])["HYDROGEL_PACK"], 200)


class EndToEndTest(unittest.TestCase):
    def test_buy_one_trader_marks_to_final_mid(self):
        with tempfile.TemporaryDirectory() as tmp:
            dataset = write_dataset(Path(tmp) / "data")
            trader = write_trader(Path(tmp) / "trader.py")
            (result,) = backtester.run_backtest(trader, dataset, jobs=1)
        # Bought 1 @ 101 then 1 @ 105; marked at final mid 104.
        self.assertEqual((result.ticks, result.fills), (2, 2))
        self.assertEqual(result.pnl, -101 - 105 + 2 * 104)

    def test_json_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            dataset = write_dataset(Path(tmp) / "data")
            trader = write_trader(Path(tmp) / "trader.py")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                backtester.main(["--trader", str(trader), "--dataset", str(dataset), "--json", "--jobs", "1"])
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["total_pnl"], 2.0)
        self.assertEqual(payload["days"][0]["product_pnl"], {"WIDGET": 2.0})

    def test_trader_prints_do_not_leak_into_output(self):
        noisy = 'print("loading")\n' + BUY_ONE_TRADER.replace("orders = {}", 'print("tick"); orders = {}')
        with tempfile.TemporaryDirectory() as tmp:
            dataset = write_dataset(Path(tmp) / "data")
            trader = write_trader(Path(tmp) / "trader.py", noisy)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                backtester.main(["--trader", str(trader), "--dataset", str(dataset), "--json", "--jobs", "1"])
        json.loads(out.getvalue())  # raises if anything else was printed


if __name__ == "__main__":
    unittest.main()
