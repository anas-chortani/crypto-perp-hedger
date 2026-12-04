"""Adapter from the ccxt library (100+ exchanges) to the ExchangeClient interface."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import ccxt

from perp_hedger.data_types import Order, Orderbook, OrderProposal, OrderType, Side
from perp_hedger.exchanges.base import ExchangeClient, ExchangeError


def _dec(value: Any) -> Decimal:
    return Decimal("0") if value is None else Decimal(str(value))


class CcxtExchange(ExchangeClient):
    """Wraps a ccxt exchange instance. Sandbox/testnet mode is on unless explicitly disabled."""

    def __init__(self, client: Any, sandbox: bool = True) -> None:
        self.client = client
        self.name = getattr(client, "id", "ccxt")
        if sandbox:
            try:
                client.set_sandbox_mode(True)
            except ccxt.NotSupported as exc:
                raise ExchangeError(f"{self.name} has no sandbox/testnet in ccxt: {exc}") from exc

    @classmethod
    def create(
        cls, exchange_id: str, api_key: str | None, secret: str | None, sandbox: bool = True
    ) -> CcxtExchange:
        if exchange_id not in ccxt.exchanges:
            raise ExchangeError(f"unknown exchange '{exchange_id}'")
        options: dict[str, Any] = {"enableRateLimit": True}
        if api_key and secret:
            options.update(apiKey=api_key, secret=secret)
        return cls(getattr(ccxt, exchange_id)(options), sandbox=sandbox)

    def _call(self, method: str, *args: Any, **kwargs: Any) -> Any:
        try:
            return getattr(self.client, method)(*args, **kwargs)
        except ccxt.BaseError as exc:
            raise ExchangeError(f"{self.name}.{method} failed: {type(exc).__name__}: {exc}") from exc

    def get_orderbook(self, symbol: str) -> Orderbook:
        raw = self._call("fetch_order_book", symbol, 5)
        return Orderbook(
            bids=[[_dec(p), _dec(q)] for p, q, *_ in raw.get("bids", [])],
            asks=[[_dec(p), _dec(q)] for p, q, *_ in raw.get("asks", [])],
        )

    def get_balance(self, asset: str) -> Decimal:
        raw = self._call("fetch_balance")
        return _dec(raw.get("total", {}).get(asset))

    def get_position(self, symbol: str) -> Decimal:
        positions = self._call("fetch_positions", [symbol])
        total = Decimal("0")
        for pos in positions or []:
            if pos.get("symbol") != symbol:
                continue
            size = _dec(pos.get("contracts")) * _dec(pos.get("contractSize") or 1)
            total += -size if pos.get("side") == "short" else size
        return total

    def place_order(self, symbol: str, proposal: OrderProposal) -> Order:
        params: dict[str, Any] = {}
        if proposal.type is OrderType.MARKET:
            order_type, price = "market", None
        elif proposal.type is OrderType.IOC:
            order_type, price, params["timeInForce"] = "limit", float(proposal.price), "IOC"
        else:
            raise ExchangeError(f"unsupported order type {proposal.type.value}")
        raw = self._call(
            "create_order", symbol, order_type, proposal.side.value, float(proposal.amount), price, params
        )
        fee = raw.get("fee") or {}
        return Order(
            timestamp=int(raw.get("timestamp") or 0),
            id=str(raw.get("id")),
            exchange=self.name,
            market=symbol,
            price=_dec(raw.get("average") or raw.get("price") or proposal.price),
            amount=_dec(raw.get("amount") or proposal.amount),
            size=_dec(raw.get("filled")),
            side=Side(raw.get("side", proposal.side.value)),
            type=proposal.type,
            fee=_dec(fee.get("cost")),
        )
