"""Tiny fixture datasets and traders for the tests."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PRICE_HEADER = (
    "day;timestamp;product;bid_price_1;bid_volume_1;bid_price_2;bid_volume_2;bid_price_3;bid_volume_3;"
    "ask_price_1;ask_volume_1;ask_price_2;ask_volume_2;ask_price_3;ask_volume_3;mid_price;profit_and_loss"
)
TRADE_HEADER = "timestamp;buyer;seller;symbol;currency;price;quantity"

# Buys one unit of every product it sees, every tick, at the best ask.
BUY_ONE_TRADER = '''
from datamodel import Order

class Trader:
    def run(self, state):
        orders = {}
        for product, depth in state.order_depths.items():
            if depth.sell_orders:
                orders[product] = [Order(product, min(depth.sell_orders), 1)]
        return orders, 0, ""
'''


def write_dataset(directory: Path, round_no: int = 3, day: int = 0) -> Path:
    """Two timestamps, one product. Mid goes 100 -> 104."""
    directory.mkdir(parents=True, exist_ok=True)
    prices = [
        PRICE_HEADER,
        f"{day};0;WIDGET;99;5;98;5;;;101;5;102;5;;;100.0;0.0",
        f"{day};100;WIDGET;103;5;;;;;105;5;;;;;104.0;0.0",
    ]
    trades = [TRADE_HEADER, "100;A;B;WIDGET;XIRECS;104.0;3"]
    (directory / f"prices_round_{round_no}_day_{day}.csv").write_text("\n".join(prices) + "\n")
    (directory / f"trades_round_{round_no}_day_{day}.csv").write_text("\n".join(trades) + "\n")
    return directory


def write_trader(path: Path, source: str = BUY_ONE_TRADER) -> Path:
    path.write_text(source)
    return path
