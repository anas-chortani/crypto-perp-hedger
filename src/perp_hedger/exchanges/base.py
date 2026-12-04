"""Exchange interface used by the strategy. Every connector implements these methods."""

from __future__ import annotations

from abc import ABC, abstractmethod
from decimal import Decimal

from perp_hedger.data_types import Order, Orderbook, OrderProposal


class ExchangeError(Exception):
    """Any failure talking to an exchange (network, auth, rejected order, bad data)."""


class ExchangeClient(ABC):
    name: str

    @abstractmethod
    def get_orderbook(self, symbol: str) -> Orderbook: ...

    @abstractmethod
    def get_balance(self, asset: str) -> Decimal:
        """Total balance of `asset` on a spot account."""

    @abstractmethod
    def get_position(self, symbol: str) -> Decimal:
        """Signed perpetual position in base units: positive = long, negative = short."""

    @abstractmethod
    def place_order(self, symbol: str, proposal: OrderProposal) -> Order: ...
