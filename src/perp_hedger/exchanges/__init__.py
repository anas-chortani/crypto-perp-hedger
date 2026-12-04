"""Exchange connectors and the factory that builds them from configuration."""

from __future__ import annotations

from perp_hedger.exchanges.base import ExchangeClient, ExchangeError
from perp_hedger.exchanges.paper import PaperExchange, PaperMarket

__all__ = ["ExchangeClient", "ExchangeError", "PaperExchange", "PaperMarket", "connect_exchange"]


def connect_exchange(
    exchange_id: str,
    api_key: str | None = None,
    secret: str | None = None,
    mode: str = "testnet",
    environment: str = "demo",
) -> ExchangeClient:
    """Build a connector for `testnet` (demo/testnet endpoints, verified) or `live` mode.

    Unknown exchange ids are rejected (no arbitrary imports). Paper mode does not use this function.
    """
    from perp_hedger.exchanges.ccxt_client import CcxtExchange
    from perp_hedger.exchanges.testnet import TestnetExchange

    if not (api_key and secret):
        raise ExchangeError(f"missing API credentials for '{exchange_id}' (set them in .env)")
    exchange_id = exchange_id.lower()
    if mode == "testnet":
        client = TestnetExchange.create(exchange_id, api_key, secret, environment=environment)  # type: ignore[arg-type]
        client.connect()
        return client
    if mode == "live":
        return CcxtExchange.create(exchange_id, api_key, secret)
    raise ExchangeError(f"connect_exchange does not handle mode '{mode}'")
