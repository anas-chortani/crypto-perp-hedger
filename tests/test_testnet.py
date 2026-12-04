"""Testnet connector tests. Uses real ccxt client objects (to verify the real endpoint switch) with
network methods replaced by mocks, so no request leaves the machine."""

from decimal import Decimal as D
from unittest.mock import MagicMock

import ccxt
import pytest

from perp_hedger.data_types import OrderProposal, OrderType, Side
from perp_hedger.exchanges import ExchangeError, connect_exchange
from perp_hedger.exchanges.testnet import TestnetExchange, TestnetSafetyError

PERP = "BTC/USDT:USDT"
nosleep = {"sleep": lambda s: None}


def real_client(exchange_id):
    return getattr(ccxt, exchange_id)({"apiKey": "k", "secret": "s"})


@pytest.mark.parametrize(
    "exchange_id,env,host",
    [
        ("bybit", "demo", "api-demo."),
        ("bybit", "testnet", "api-testnet."),
        ("binance", "demo", "demo-api.binance.com"),
        ("binanceusdm", "demo", "demo-fapi.binance.com"),
    ],
)
def test_real_ccxt_clients_switch_to_test_hosts(exchange_id, env, host):
    ex = TestnetExchange(real_client(exchange_id), environment=env, **nosleep)
    urls = ex.verify_endpoints()
    assert any(host in u for u in urls)
    assert not any(
        "://api.bybit.com" in u or "://fapi.binance.com" in u or "://api.binance.com" in u for u in urls
    )


def test_unsupported_exchange_refused():
    with pytest.raises(TestnetSafetyError, match="no supported"):
        TestnetExchange(real_client("okx"), environment="demo", **nosleep)


def test_unsupported_environment_refused():
    with pytest.raises(TestnetSafetyError, match="no supported 'testnet'"):
        TestnetExchange(real_client("binanceusdm"), environment="testnet", **nosleep)


def test_refuses_when_endpoints_still_production():
    """If ccxt ever stopped switching URLs, the connector must not start."""
    client = real_client("bybit")
    client.enable_demo_trading = MagicMock()  # does nothing: URLs stay on production
    with pytest.raises(TestnetSafetyError, match="non-test endpoint"):
        TestnetExchange(client, environment="demo", **nosleep)


def test_missing_credentials_refused():
    with pytest.raises(ExchangeError, match="credentials"):
        TestnetExchange.create("bybit", None, None)


def test_connect_exchange_testnet_loads_markets(monkeypatch):
    calls = []
    monkeypatch.setattr(ccxt.bybit, "load_markets", lambda self, *a, **k: calls.append(1) or {})
    ex = connect_exchange("bybit", "k", "s", mode="testnet", environment="demo")
    assert isinstance(ex, TestnetExchange) and calls == [1]


@pytest.fixture
def bybit():
    ex = TestnetExchange(real_client("bybit"), environment="demo", order_poll_delay=0, **nosleep)
    ex.client = MagicMock(wraps=ex.client)
    ex.client.urls = ex.client._mock_wraps.urls
    ex.client.id = "bybit"
    return ex


def test_order_confirmed_by_polling(bybit):
    bybit.client.create_order = MagicMock(
        return_value={"id": "7", "status": "open", "filled": 0, "side": "sell"}
    )
    bybit.client.fetch_order = MagicMock(
        side_effect=[
            {"id": "7", "status": "open", "filled": 0, "side": "sell"},
            {
                "id": "7",
                "status": "closed",
                "filled": 0.5,
                "amount": 0.5,
                "average": 60000,
                "side": "sell",
                "fee": {"cost": 12},
            },
        ]
    )
    order = bybit.place_order(PERP, OrderProposal(None, D("0.5"), Side.SELL, OrderType.MARKET))
    assert order.size == D("0.5") and order.price == D("60000") and order.fee == D("12")
    assert bybit.client.fetch_order.call_count == 2


def test_bybit_confirmation_passes_real_ccxt_fetch_order():
    """ccxt's Bybit fetch_order refuses unified accounts unless the caller acknowledges its limits.
    Only the HTTP endpoint is mocked here, so ccxt's own argument checks run."""
    client = real_client("bybit")
    client.set_markets(
        [
            client.safe_market_structure(
                {
                    "id": "BTCUSDT",
                    "symbol": PERP,
                    "base": "BTC",
                    "quote": "USDT",
                    "settle": "USDT",
                    "type": "swap",
                    "swap": True,
                    "contract": True,
                    "linear": True,
                    "contractSize": 1.0,
                }
            )
        ]
    )
    ex = TestnetExchange(client, environment="demo", **nosleep)
    client.privateGetV5OrderRealtime = MagicMock(
        return_value={
            "retCode": 0,
            "result": {
                "list": [
                    {
                        "symbol": "BTCUSDT",
                        "orderId": "9",
                        "orderType": "Market",
                        "orderStatus": "Filled",
                        "side": "Sell",
                        "qty": "0.01",
                        "cumExecQty": "0.01",
                        "cumExecValue": "600",
                        "cumExecFee": "0.33",
                        "cumFeeDetail": {"USDT": "0.33"},
                        "avgPrice": "60000",
                    }
                ]
            },
        }
    )
    client.create_order = MagicMock(return_value={"id": "9", "side": "sell"})
    order = ex.place_order(PERP, OrderProposal(None, D("0.01"), Side.SELL, OrderType.MARKET))
    assert order.size == D("0.01") and order.price == D("60000") and order.fee == D("0.33")
    assert "acknowledged" not in client.privateGetV5OrderRealtime.call_args.args[0]


def test_unconfirmed_order_returned_without_crash(bybit):
    bybit.client.create_order = MagicMock(
        return_value={"id": "8", "status": "open", "filled": 0, "side": "buy"}
    )
    bybit.client.fetch_order = MagicMock(side_effect=ccxt.NetworkError("down"))
    bybit.max_retries = 0
    order = bybit.place_order(PERP, OrderProposal(None, D("0.1"), Side.BUY, OrderType.MARKET))
    assert order.id == "8" and order.size == 0


def test_status_report_is_read_only(bybit):
    bybit.client.market = MagicMock(
        return_value={
            "type": "swap",
            "contract": True,
            "quote": "USDT",
            "limits": {"amount": {"min": 0.001}},
            "precision": {"amount": 0.001},
        }
    )
    bybit.client.fetch_order_book = MagicMock(return_value={"bids": [[60000, 1]], "asks": [[60001, 1]]})
    bybit.client.fetch_open_orders = MagicMock(return_value=[])
    bybit.client.fetch_positions = MagicMock(
        return_value=[
            {
                "symbol": PERP,
                "side": "short",
                "contracts": 0.2,
                "contractSize": 1,
                "entryPrice": 59000,
                "unrealizedPnl": -200,
                "liquidationPrice": 90000,
            }
        ]
    )
    bybit.client.fetch_balance = MagicMock(return_value={"total": {"USDT": 50000}})
    bybit.client.create_order = MagicMock()
    report = bybit.status_report(PERP, "BTC")
    assert report["position"] == D("-0.2") and report["quote_balance"] == D("50000")
    assert report["min_amount"] == 0.001 and report["open_orders"] == 0
    bybit.client.create_order.assert_not_called()
