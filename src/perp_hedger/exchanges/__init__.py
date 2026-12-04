"""Exchange connectors and the factory that builds them from configuration."""

from __future__ import annotations

from perp_hedger.exchanges.base import ExchangeClient, ExchangeError
from perp_hedger.exchanges.paper import PaperExchange, PaperMarket

__all__ = ["ExchangeClient", "ExchangeError", "PaperExchange", "PaperMarket", "connect_exchange"]


def connect_exchange(
    exchange_id: str, api_key: str | None = None, secret: str | None = None, sandbox: bool = True
) -> ExchangeClient:
    """Build a ccxt-backed client. Unknown exchange ids are rejected (no arbitrary imports)."""
    from perp_hedger.exchanges.ccxt_client import CcxtExchange

    if not (api_key and secret):
        raise ExchangeError(f"missing API credentials for '{exchange_id}' (set them in .env)")
    return CcxtExchange.create(exchange_id.lower(), api_key, secret, sandbox=sandbox)
