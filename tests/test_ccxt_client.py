"""ccxt adapter tests against a mocked ccxt exchange object (no network)."""

from decimal import Decimal as D
from unittest.mock import MagicMock

import ccxt
import pytest

from perp_hedger.data_types import OrderProposal, OrderType, Side
from perp_hedger.exchanges import ExchangeError, connect_exchange
from perp_hedger.exchanges.ccxt_client import CcxtExchange

SYMBOL = "BTC/USDT:USDT"


@pytest.fixture
def client():
    c = MagicMock()
    c.id = "mockex"
    return c


def test_sandbox_enabled_by_default(client):
    CcxtExchange(client)
    client.set_sandbox_mode.assert_called_once_with(True)


def test_no_sandbox_support_raises(client):
    client.set_sandbox_mode.side_effect = ccxt.NotSupported("no testnet")
    with pytest.raises(ExchangeError, match="sandbox"):
        CcxtExchange(client)


def test_orderbook_parsed_to_decimal(client):
    client.fetch_order_book.return_value = {"bids": [[100.5, 2.0]], "asks": [[100.7, 1.0, 0]]}
    book = CcxtExchange(client).get_orderbook(SYMBOL)
    assert book.best_bid == D("100.5") and book.best_ask == D("100.7")


def test_balance_missing_asset_is_zero(client):
    client.fetch_balance.return_value = {"total": {"USDT": 50}}
    assert CcxtExchange(client).get_balance("BTC") == 0


def test_position_signed_and_contract_size(client):
    client.fetch_positions.return_value = [
        {"symbol": SYMBOL, "contracts": 3, "contractSize": 0.01, "side": "short"},
        {"symbol": "ETH/USDT:USDT", "contracts": 9, "contractSize": 1, "side": "long"},
    ]
    assert CcxtExchange(client).get_position(SYMBOL) == D("-0.03")


def test_market_order_mapped(client):
    client.create_order.return_value = {
        "id": "42",
        "timestamp": 1,
        "average": 100.1,
        "amount": 0.5,
        "filled": 0.5,
        "side": "sell",
        "fee": {"cost": 0.02},
    }
    order = CcxtExchange(client).place_order(
        SYMBOL, OrderProposal(None, D("0.5"), Side.SELL, OrderType.MARKET)
    )
    client.create_order.assert_called_once_with(SYMBOL, "market", "sell", 0.5, None, {})
    assert order.id == "42" and order.size == D("0.5") and order.fee == D("0.02")


def test_ioc_order_sends_time_in_force(client):
    client.create_order.return_value = {"id": "1", "filled": 0, "side": "buy"}
    CcxtExchange(client).place_order(SYMBOL, OrderProposal(D("101"), D("1"), Side.BUY, OrderType.IOC))
    client.create_order.assert_called_once_with(SYMBOL, "limit", "buy", 1.0, 101.0, {"timeInForce": "IOC"})


@pytest.mark.parametrize(
    "exc",
    [
        ccxt.NetworkError("down"),
        ccxt.AuthenticationError("bad key"),
        ccxt.InsufficientFunds("poor"),
        ccxt.RateLimitExceeded("slow"),
    ],
)
def test_ccxt_errors_wrapped(client, exc):
    client.fetch_balance.side_effect = exc
    with pytest.raises(ExchangeError, match=type(exc).__name__):
        CcxtExchange(client).get_balance("BTC")


def test_unknown_exchange_rejected():
    with pytest.raises(ExchangeError, match="unknown exchange"):
        connect_exchange("not_a_real_exchange", "k", "s")


def test_missing_credentials_rejected():
    with pytest.raises(ExchangeError, match="credentials"):
        connect_exchange("binance", None, None)
