"""Local stand-in for the IMC Prosperity ``datamodel`` module.

Submitted traders start with ``from datamodel import ...``. The competition
provides that module at runtime; this file provides the subset the traders in
this repo use, so they can be imported, type-checked and backtested locally.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from json import JSONEncoder
from typing import Any, Dict, List

Symbol = str
Product = str
Position = int


@dataclass
class Listing:
    symbol: Symbol
    product: Product
    denomination: str = "SEASHELLS"


@dataclass
class Order:
    symbol: Symbol
    price: int
    quantity: int


@dataclass
class OrderDepth:
    buy_orders: Dict[int, int] = field(default_factory=dict)
    sell_orders: Dict[int, int] = field(default_factory=dict)


@dataclass
class Trade:
    symbol: Symbol
    price: int
    quantity: int
    buyer: str = ""
    seller: str = ""
    timestamp: int = 0


@dataclass
class ConversionObservation:
    bidPrice: float = 0.0
    askPrice: float = 0.0
    transportFees: float = 0.0
    exportTariff: float = 0.0
    importTariff: float = 0.0
    sunlight: float = 0.0
    humidity: float = 0.0


@dataclass
class Observation:
    plainValueObservations: Dict[str, float] = field(default_factory=dict)
    conversionObservations: Dict[str, ConversionObservation] = field(default_factory=dict)


@dataclass
class TradingState:
    traderData: str
    timestamp: int
    listings: Dict[Symbol, Listing]
    order_depths: Dict[Symbol, OrderDepth]
    own_trades: Dict[Symbol, List[Trade]]
    market_trades: Dict[Symbol, List[Trade]]
    position: Dict[Product, Position]
    observations: Observation


class ProsperityEncoder(JSONEncoder):
    def default(self, obj: Any) -> Any:
        if hasattr(obj, "__dict__"):
            return obj.__dict__
        return super().default(obj)
