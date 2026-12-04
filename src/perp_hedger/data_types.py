"""Core trading data model. All prices and quantities use Decimal to avoid float rounding."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum


class Side(Enum):
    BUY = "buy"
    SELL = "sell"


class OrderType(Enum):
    LIMIT = "limit"
    MARKET = "market"
    LIMIT_MAKER = "limit_maker"
    IOC = "ioc"
    FOK = "fok"


@dataclass
class OrderProposal:
    """An order the strategy wants to place, before it reaches an exchange."""

    price: Decimal | None
    amount: Decimal
    side: Side
    type: OrderType


@dataclass
class Order:
    """An order accepted by an exchange. `amount` is requested, `size` is filled."""

    timestamp: int
    id: str
    exchange: str
    market: str
    price: Decimal
    amount: Decimal
    size: Decimal
    side: Side
    type: OrderType
    fee: Decimal = Decimal("0")


@dataclass
class Trade:
    timestamp: int
    order_id: str
    order: Order
    price: Decimal
    fill: Decimal


@dataclass
class Orderbook:
    """Price levels as [price, quantity] pairs; bids sorted high to low, asks low to high."""

    bids: list[list[Decimal]] = field(default_factory=list)
    asks: list[list[Decimal]] = field(default_factory=list)

    @property
    def best_bid(self) -> Decimal:
        if not self.bids:
            raise ValueError("orderbook has no bids")
        return self.bids[0][0]

    @property
    def best_ask(self) -> Decimal:
        if not self.asks:
            raise ValueError("orderbook has no asks")
        return self.asks[0][0]

    @property
    def mid(self) -> Decimal:
        return (self.best_bid + self.best_ask) / 2
