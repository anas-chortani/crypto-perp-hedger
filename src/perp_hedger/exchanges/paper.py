"""In-memory paper exchange and market simulator. No network access, no real money."""

from __future__ import annotations

import itertools
import random
import time
from decimal import ROUND_DOWN, Decimal

from perp_hedger.data_types import Order, Orderbook, OrderProposal, OrderType, Side
from perp_hedger.exchanges.base import ExchangeClient, ExchangeError

BPS = Decimal("0.0001")


class PaperMarket:
    """Random-walk price process shared by the paper venues, plus simulated spot inventory flow.

    `inventory_flow` simulates the spot balance changing between ticks (for example fills from a
    market-making or treasury activity happening elsewhere), so the hedger has something to react to.
    """

    def __init__(
        self,
        start_price: Decimal,
        volatility: Decimal,
        spread_bps: Decimal,
        inventory_flow: Decimal = Decimal("0"),
        seed: int | None = None,
    ) -> None:
        self.price = start_price
        self.volatility = volatility
        self.spread_bps = spread_bps
        self.inventory_flow = inventory_flow
        self._rng = random.Random(seed)
        self.spot_venue: PaperExchange | None = None

    def step(self) -> None:
        shock = Decimal(str(self._rng.gauss(0, 1))) * self.volatility
        self.price = (self.price * (1 + shock)).quantize(Decimal("0.01"))
        if self.spot_venue is not None and self.inventory_flow > 0:
            change = Decimal(str(self._rng.uniform(-1, 1))) * self.inventory_flow
            for asset in list(self.spot_venue.balances):
                if asset != self.spot_venue.quote_asset:
                    new = self.spot_venue.balances[asset] + change
                    self.spot_venue.balances[asset] = max(Decimal("0"), new).quantize(
                        Decimal("0.00000001"), rounding=ROUND_DOWN
                    )

    def orderbook(self) -> Orderbook:
        half = self.price * self.spread_bps * BPS / 2
        bid, ask = (
            (self.price - half).quantize(Decimal("0.01")),
            (self.price + half).quantize(Decimal("0.01")),
        )
        return Orderbook(bids=[[bid, Decimal("1000")]], asks=[[ask, Decimal("1000")]])


class PaperExchange(ExchangeClient):
    """Simulated venue. Market orders fill at the touch; IOC orders fill only if they cross."""

    _ids = itertools.count(1)

    def __init__(
        self,
        market: PaperMarket,
        name: str = "paper",
        balances: dict[str, Decimal] | None = None,
        positions: dict[str, Decimal] | None = None,
        fee_bps: Decimal = Decimal("0"),
        quote_asset: str = "USDT",
    ) -> None:
        self.name = name
        self.market = market
        self.balances = dict(balances or {})
        self.positions = dict(positions or {})
        self.fee_bps = fee_bps
        self.quote_asset = quote_asset
        self.fees_paid = Decimal("0")
        self.orders: list[Order] = []

    def get_orderbook(self, symbol: str) -> Orderbook:
        return self.market.orderbook()

    def get_balance(self, asset: str) -> Decimal:
        return self.balances.get(asset, Decimal("0"))

    def get_position(self, symbol: str) -> Decimal:
        return self.positions.get(symbol, Decimal("0"))

    def place_order(self, symbol: str, proposal: OrderProposal) -> Order:
        if proposal.amount <= 0:
            raise ExchangeError(f"order amount must be positive, got {proposal.amount}")
        book = self.market.orderbook()
        touch = book.best_ask if proposal.side is Side.BUY else book.best_bid

        if proposal.type is OrderType.MARKET:
            filled, fill_price = proposal.amount, touch
        elif proposal.type is OrderType.IOC:
            if proposal.price is None:
                raise ExchangeError("IOC order requires a price")
            crosses = proposal.price >= touch if proposal.side is Side.BUY else proposal.price <= touch
            filled, fill_price = (proposal.amount, touch) if crosses else (Decimal("0"), proposal.price)
        else:
            raise ExchangeError(f"paper exchange does not support {proposal.type.value} orders")

        fee = (filled * fill_price * self.fee_bps * BPS).quantize(Decimal("0.00000001"))
        signed = filled if proposal.side is Side.BUY else -filled
        self.positions[symbol] = self.positions.get(symbol, Decimal("0")) + signed
        self.fees_paid += fee

        order = Order(
            timestamp=int(time.time() * 1000),
            id=f"paper-{next(self._ids)}",
            exchange=self.name,
            market=symbol,
            price=fill_price,
            amount=proposal.amount,
            size=filled,
            side=proposal.side,
            type=proposal.type,
            fee=fee,
        )
        self.orders.append(order)
        return order
