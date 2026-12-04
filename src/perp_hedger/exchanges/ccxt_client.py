"""Adapter from the ccxt library (100+ exchanges) to the ExchangeClient interface.

This class talks to whatever endpoints the ccxt client is configured with. For exchange test
environments use `TestnetExchange` (testnet.py), which switches and verifies the endpoints first.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import ccxt

from perp_hedger.data_types import Order, Orderbook, OrderProposal, OrderType, Side
from perp_hedger.exchanges.base import ExchangeClient, ExchangeError

log = logging.getLogger("perp_hedger.exchange")

# Errors worth retrying for read-only calls: the request may simply not have arrived.
RETRYABLE = (ccxt.NetworkError, ccxt.RateLimitExceeded, ccxt.ExchangeNotAvailable)
# Never retried automatically: a timed-out order may have been accepted, and resending it could
# double the hedge. The strategy re-reads the position on the next tick instead.
NO_RETRY_METHODS = {"create_order", "cancel_order"}


def _dec(value: Any) -> Decimal:
    return Decimal("0") if value is None else Decimal(str(value))


class CcxtExchange(ExchangeClient):
    """Wraps a configured ccxt exchange instance, with retries for read-only calls."""

    def __init__(
        self,
        client: Any,
        max_retries: int = 3,
        retry_delay: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.client = client
        self.name = getattr(client, "id", "ccxt")
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.sleep = sleep

    @staticmethod
    def build_client(exchange_id: str, api_key: str | None, secret: str | None) -> Any:
        if exchange_id not in ccxt.exchanges:
            raise ExchangeError(f"unknown exchange '{exchange_id}'")
        options: dict[str, Any] = {"enableRateLimit": True}
        if api_key and secret:
            options.update(apiKey=api_key, secret=secret)
        return getattr(ccxt, exchange_id)(options)

    @classmethod
    def create(cls, exchange_id: str, api_key: str | None, secret: str | None) -> CcxtExchange:
        """Production endpoints. Only reachable through the live-trading guard in app.py."""
        return cls(cls.build_client(exchange_id, api_key, secret))

    def _call(self, method: str, *args: Any, **kwargs: Any) -> Any:
        attempts = 1 if method in NO_RETRY_METHODS else self.max_retries + 1
        for attempt in range(1, attempts + 1):
            try:
                return getattr(self.client, method)(*args, **kwargs)
            except RETRYABLE as exc:
                if attempt >= attempts:
                    raise ExchangeError(
                        f"{self.name}.{method} failed after {attempt} attempt(s): {type(exc).__name__}: {exc}"
                    ) from exc
                delay = self.retry_delay * 2 ** (attempt - 1)
                log.warning(
                    "%s.%s: %s, retrying in %.1fs (%d/%d)",
                    self.name,
                    method,
                    type(exc).__name__,
                    delay,
                    attempt,
                    attempts - 1,
                )
                self.sleep(delay)
            except ccxt.BaseError as exc:
                raise ExchangeError(f"{self.name}.{method} failed: {type(exc).__name__}: {exc}") from exc
        raise ExchangeError(f"{self.name}.{method} failed")  # pragma: no cover

    def get_orderbook(self, symbol: str) -> Orderbook:
        raw = self._call("fetch_order_book", symbol, 5)
        return Orderbook(
            bids=[[_dec(p), _dec(q)] for p, q, *_ in raw.get("bids", [])],
            asks=[[_dec(p), _dec(q)] for p, q, *_ in raw.get("asks", [])],
        )

    def get_balance(self, asset: str) -> Decimal:
        raw = self._call("fetch_balance")
        return _dec(raw.get("total", {}).get(asset))

    def fetch_positions(self, symbol: str) -> list[dict]:
        return [p for p in (self._call("fetch_positions", [symbol]) or []) if p.get("symbol") == symbol]

    def get_position(self, symbol: str) -> Decimal:
        total = Decimal("0")
        for pos in self.fetch_positions(symbol):
            size = _dec(pos.get("contracts")) * _dec(pos.get("contractSize") or 1)
            total += -size if pos.get("side") == "short" else size
        return total

    def _to_order(self, raw: dict, symbol: str, proposal: OrderProposal) -> Order:
        fee = raw.get("fee") or {}
        return Order(
            timestamp=int(raw.get("timestamp") or 0),
            id=str(raw.get("id")),
            exchange=self.name,
            market=symbol,
            price=_dec(raw.get("average") or raw.get("price") or proposal.price),
            amount=_dec(raw.get("amount") or proposal.amount),
            size=_dec(raw.get("filled")),
            side=Side(raw.get("side") or proposal.side.value),
            type=proposal.type,
            fee=_dec(fee.get("cost")),
        )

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
        return self._to_order(raw, symbol, proposal)
