"""Exchange test environments (no real money): Binance and Bybit demo trading, Bybit testnet.

Safety: after switching ccxt to the test environment, every API base URL is checked. If any URL
does not point at a known test host, the connector refuses to start, so a ccxt change or a
misconfiguration cannot silently send orders to production.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any, Literal

import ccxt

from perp_hedger.data_types import Order, OrderProposal
from perp_hedger.exchanges.base import ExchangeError
from perp_hedger.exchanges.ccxt_client import CcxtExchange, _dec

log = logging.getLogger("perp_hedger.testnet")

Environment = Literal["demo", "testnet"]

# exchange id -> environment -> substring every API URL must contain
SUPPORTED: dict[str, dict[str, str]] = {
    "bybit": {"demo": "api-demo.", "testnet": "api-testnet."},
    "binance": {"demo": "demo-"},  # spot demo-api.binance.com, futures demo-fapi / demo-dapi
    "binanceusdm": {"demo": "demo-"},
}

# Extra fetch_order params. ccxt's Bybit fetch_order only searches the account's recent orders and
# raises ArgumentsRequired unless told that is fine; we only query orders placed moments ago.
FETCH_ORDER_PARAMS: dict[str, dict[str, Any]] = {"bybit": {"acknowledged": True}}

FINAL_STATUSES = {"closed", "canceled", "cancelled", "expired", "rejected"}


class TestnetSafetyError(ExchangeError):
    """The client is not provably pointed at a test environment."""

    __test__ = False  # not a pytest test class


def _api_urls(client: Any) -> list[str]:
    api = client.urls.get("api")
    if isinstance(api, dict):
        return [str(v) for v in api.values()]
    return [str(api)]


class TestnetExchange(CcxtExchange):
    __test__ = False  # not a pytest test class

    def __init__(
        self,
        client: Any,
        environment: Environment = "demo",
        order_poll_attempts: int = 5,
        order_poll_delay: float = 0.5,
        sleep: Callable[[float], None] = time.sleep,
        **kwargs: Any,
    ) -> None:
        super().__init__(client, sleep=sleep, **kwargs)
        self.environment = environment
        self.order_poll_attempts = order_poll_attempts
        self.order_poll_delay = order_poll_delay

        allowed = SUPPORTED.get(self.name, {})
        if environment not in allowed:
            options = ", ".join(f"{ex} ({'/'.join(envs)})" for ex, envs in SUPPORTED.items())
            raise TestnetSafetyError(
                f"'{self.name}' has no supported '{environment}' environment. Use: {options}"
            )
        try:
            if environment == "demo":
                client.enable_demo_trading(True)
            else:
                client.set_sandbox_mode(True)
        except ccxt.NotSupported as exc:
            raise TestnetSafetyError(f"{self.name}: {environment} not supported by ccxt: {exc}") from exc
        self.verify_endpoints()

    def verify_endpoints(self) -> list[str]:
        marker = SUPPORTED[self.name][self.environment]
        urls = _api_urls(self.client)
        production = [u for u in urls if marker not in u]
        if not urls or production:
            raise TestnetSafetyError(
                f"{self.name}: refusing to start, non-test endpoint(s) configured: {production[:3]}"
            )
        return sorted(set(urls))

    @classmethod
    def create(  # type: ignore[override]
        cls, exchange_id: str, api_key: str | None, secret: str | None, environment: Environment = "demo"
    ) -> TestnetExchange:
        if not (api_key and secret):
            raise ExchangeError(
                f"missing {environment} API credentials for '{exchange_id}' (set them in .env)"
            )
        return cls(cls.build_client(exchange_id, api_key, secret), environment=environment)

    def connect(self) -> None:
        """Load markets once so symbol errors surface at startup, not on the first order."""
        self._call("load_markets")
        log.info("%s %s connected: %d markets", self.name, self.environment, len(self.client.markets or {}))

    def place_order(self, symbol: str, proposal: OrderProposal) -> Order:
        order = super().place_order(symbol, proposal)
        log.info("%s %s order %s accepted, confirming status", self.name, self.environment, order.id)
        return self.confirm_order(order, symbol, proposal)

    def confirm_order(self, order: Order, symbol: str, proposal: OrderProposal) -> Order:
        """Poll the exchange until the order reaches a final state (market/IOC orders do quickly)."""
        params = FETCH_ORDER_PARAMS.get(self.name, {})
        for _ in range(self.order_poll_attempts):
            try:
                raw = self._call("fetch_order", order.id, symbol, params)
            except ExchangeError as exc:
                log.warning("could not fetch order %s yet: %s", order.id, exc)
                raw = None
            if raw and raw.get("status") in FINAL_STATUSES:
                confirmed = self._to_order(raw, symbol, proposal)
                log.info(
                    "order %s %s: filled %s/%s @ %s, fee %s",
                    confirmed.id,
                    raw["status"],
                    confirmed.size,
                    confirmed.amount,
                    confirmed.price,
                    confirmed.fee,
                )
                return confirmed
            self.sleep(self.order_poll_delay)
        log.warning(
            "order %s not final after %d checks; position is re-read next tick",
            order.id,
            self.order_poll_attempts,
        )
        return order

    def status_report(self, symbol: str, asset: str) -> dict[str, Any]:
        """Read-only snapshot for `perp-hedger --check`: never places or cancels orders."""
        market = self.client.market(symbol)
        book = self.get_orderbook(symbol)
        report: dict[str, Any] = {
            "exchange": f"{self.name} ({self.environment})",
            "endpoints": self.verify_endpoints(),
            "symbol": symbol,
            "market_type": market.get("type"),
            "min_amount": (market.get("limits") or {}).get("amount", {}).get("min"),
            "amount_precision": (market.get("precision") or {}).get("amount"),
            "best_bid": book.best_bid if book.bids else None,
            "best_ask": book.best_ask if book.asks else None,
            "open_orders": len(self._call("fetch_open_orders", symbol) or []),
        }
        if market.get("contract"):
            positions = self.fetch_positions(symbol)
            report["position"] = self.get_position(symbol)
            report["position_details"] = [
                {
                    k: p.get(k)
                    for k in ("side", "contracts", "entryPrice", "unrealizedPnl", "liquidationPrice")
                }
                for p in positions
            ]
        else:
            report[f"balance_{asset}"] = self.get_balance(asset)
        report["quote_balance"] = _dec(
            (self._call("fetch_balance").get("total") or {}).get(market.get("quote"))
        )
        return report
