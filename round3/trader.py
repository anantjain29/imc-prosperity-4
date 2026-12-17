"""Round 3: threshold crossing on Hydrogel, Velvetfruit and the VEV vouchers.

Each tick the bot buys visible asks at or below a product's buy threshold and
sells visible bids at or above its sell threshold, up to the position limit. It
never quotes passively. Voucher thresholds are capped by a linear option model
of the Velvetfruit mid so they cannot go stale after a move in the underlying.
See README.md for the reasoning behind each piece.
"""

from typing import Dict, List, Optional

from datamodel import Order, OrderDepth, TradingState


class Trader:
    LIMITS = {
        "HYDROGEL_PACK": 200,
        "VELVETFRUIT_EXTRACT": 200,
        "VEV_4000": 300,
        "VEV_4500": 300,
        "VEV_5000": 300,
        "VEV_5100": 300,
        "VEV_5200": 300,
        "VEV_5300": 300,
        "VEV_5400": 300,
        "VEV_5500": 300,
    }

    # Crossing bands: buy at or below BUY_TH, sell at or above SELL_TH.
    BUY_TH = {
        "HYDROGEL_PACK": 9946,
        "VELVETFRUIT_EXTRACT": 5245,
        "VEV_4000": 1231,
        "VEV_4500": 728,
        "VEV_5000": 238,
        "VEV_5200": 86,
        "VEV_5300": 41,
        "VEV_5400": 12,
        "VEV_5500": 3,
    }

    SELL_TH = {
        "HYDROGEL_PACK": 10019,
        "VELVETFRUIT_EXTRACT": 5272,
        "VEV_4000": 1264,
        "VEV_4500": 767,
        "VEV_5000": 274,
        "VEV_5200": 99,
        "VEV_5300": 48,
        "VEV_5400": 15,
        "VEV_5500": 5,
    }

    # Voucher fair value = a + b * (underlying_mid - VOUCHER_REF_UNDER), as (a, b).
    VOUCHER_REF_UNDER = 5250.0
    VOUCHER_MODEL = {
        "VEV_4000": (1250.005, 1.0000),
        "VEV_4500": (750.015, 1.0000),
        "VEV_5000": (251.85, 0.968),
        "VEV_5200": (86.25, 0.691),
        "VEV_5300": (38.79, 0.413),
        "VEV_5400": (9.73, 0.177),
        "VEV_5500": (3.21, 0.060),
    }

    # How far a voucher's thresholds may sit from its model fair value.
    FAIR_GUARD = {
        "VEV_4000": 20.0,
        "VEV_4500": 20.0,
        "VEV_5000": 20.0,
        "VEV_5200": 20.0,
        "VEV_5300": 15.0,
        "VEV_5400": 10.0,
        "VEV_5500": 5.0,
    }

    # The models were fitted with the underlying mid inside this range. Outside
    # it, thresholds tighten on the side most exposed to further drift.
    UNDER_REGIME_LOW = 5200.0
    UNDER_REGIME_HIGH = 5305.0
    # Outside the range, Velvetfruit needs at least this much edge over its mid.
    UNDER_REGIME_EDGE = 3.0

    # VEV_5100 trades around its own fit instead of the threshold tables:
    # fair = V5100_BASE + V5100_DELTA * (underlying_mid - V5100_REF_UNDER).
    V5100_REF_UNDER = 5259.0
    V5100_BASE = 168.0
    V5100_DELTA = 0.50
    V5100_WIDTH = 2.0

    DELTA_ONE_PRODUCTS = ("HYDROGEL_PACK", "VELVETFRUIT_EXTRACT")
    # Every voucher with a model; VEV_6000 and VEV_6500 are not traded.
    GUARDED_VOUCHERS = tuple(VOUCHER_MODEL)

    def mid(self, depth: Optional[OrderDepth]) -> Optional[float]:
        if depth is None or not depth.buy_orders or not depth.sell_orders:
            return None
        return (max(depth.buy_orders.keys()) + min(depth.sell_orders.keys())) / 2.0

    def take_edges(
        self,
        product: str,
        depth: OrderDepth,
        buy_threshold: float,
        sell_threshold: float,
        position: int,
        limit: int,
    ) -> List[Order]:
        """Take every visible level that clears its threshold, best price first."""
        orders: List[Order] = []
        pos = position

        for ask_price, ask_volume in sorted(depth.sell_orders.items()):
            available = -ask_volume
            if available <= 0:
                continue
            if ask_price <= buy_threshold and pos < limit:
                qty = min(available, limit - pos)
                if qty > 0:
                    orders.append(Order(product, ask_price, qty))
                    pos += qty
            else:
                break

        for bid_price, bid_volume in sorted(depth.buy_orders.items(), reverse=True):
            available = bid_volume
            if available <= 0:
                continue
            if bid_price >= sell_threshold and pos > -limit:
                qty = min(available, pos + limit)
                if qty > 0:
                    orders.append(Order(product, bid_price, -qty))
                    pos -= qty
            else:
                break

        return orders

    def guarded_thresholds(self, product: str, base_buy: float, base_sell: float, under_mid: Optional[float]):
        """Cap static voucher thresholds to within FAIR_GUARD of the model fair value."""
        if under_mid is None:
            return base_buy, base_sell

        a, b = self.VOUCHER_MODEL[product]
        fair = a + b * (under_mid - self.VOUCHER_REF_UNDER)
        guard = self.FAIR_GUARD[product]

        buy_threshold = min(base_buy, fair + guard)
        sell_threshold = max(base_sell, fair - guard)

        # Outside the fitted range, halve the guard on the side most exposed to drift.
        if under_mid > self.UNDER_REGIME_HIGH:
            sell_threshold = max(sell_threshold, fair - guard / 2.0)
        elif under_mid < self.UNDER_REGIME_LOW:
            buy_threshold = min(buy_threshold, fair + guard / 2.0)

        return buy_threshold, sell_threshold

    def run(self, state: TradingState):
        result: Dict[str, List[Order]] = {}
        under_mid = self.mid(state.order_depths.get("VELVETFRUIT_EXTRACT"))

        for product in self.DELTA_ONE_PRODUCTS:
            depth = state.order_depths.get(product)
            if depth is None:
                continue

            buy_th = self.BUY_TH[product]
            sell_th = self.SELL_TH[product]

            if product == "VELVETFRUIT_EXTRACT" and under_mid is not None:
                if under_mid > self.UNDER_REGIME_HIGH:
                    sell_th = max(sell_th, under_mid + self.UNDER_REGIME_EDGE)
                elif under_mid < self.UNDER_REGIME_LOW:
                    buy_th = min(buy_th, under_mid - self.UNDER_REGIME_EDGE)

            orders = self.take_edges(
                product, depth, buy_th, sell_th, state.position.get(product, 0), self.LIMITS[product]
            )
            if orders:
                result[product] = orders

        for product in self.GUARDED_VOUCHERS:
            depth = state.order_depths.get(product)
            if depth is None:
                continue

            buy_th, sell_th = self.guarded_thresholds(product, self.BUY_TH[product], self.SELL_TH[product], under_mid)
            orders = self.take_edges(
                product, depth, buy_th, sell_th, state.position.get(product, 0), self.LIMITS[product]
            )
            if orders:
                result[product] = orders

        depth = state.order_depths.get("VEV_5100")
        if depth is not None and under_mid is not None:
            fair = self.V5100_BASE + self.V5100_DELTA * (under_mid - self.V5100_REF_UNDER)
            orders = self.take_edges(
                "VEV_5100",
                depth,
                fair - self.V5100_WIDTH,
                fair + self.V5100_WIDTH,
                state.position.get("VEV_5100", 0),
                self.LIMITS["VEV_5100"],
            )
            if orders:
                result["VEV_5100"] = orders

        # No conversions and no state to carry between ticks.
        return result, 0, ""
