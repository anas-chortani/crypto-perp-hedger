from decimal import Decimal as D

import pytest

from perp_hedger.data_types import OrderProposal, OrderType, Side
from perp_hedger.exchanges import ExchangeError, PaperExchange, PaperMarket

SYMBOL = "BTC/USDT:USDT"


@pytest.fixture
def market():
    return PaperMarket(D("100"), D("0"), spread_bps=D("20"), seed=1)  # bid 99.90 / ask 100.10


def test_orderbook_spread(market):
    book = market.orderbook()
    assert book.best_bid == D("99.90") and book.best_ask == D("100.10") and book.mid == D("100")


def test_market_sell_fills_at_bid_and_charges_fee(market):
    ex = PaperExchange(market, fee_bps=D("10"))
    order = ex.place_order(SYMBOL, OrderProposal(None, D("2"), Side.SELL, OrderType.MARKET))
    assert order.price == D("99.90") and order.size == D("2")
    assert ex.get_position(SYMBOL) == D("-2")
    assert order.fee == D("0.19980000")


def test_ioc_not_crossing_does_not_fill(market):
    ex = PaperExchange(market)
    order = ex.place_order(SYMBOL, OrderProposal(D("100.00"), D("1"), Side.BUY, OrderType.IOC))
    assert order.size == 0 and ex.get_position(SYMBOL) == 0


def test_ioc_crossing_fills(market):
    ex = PaperExchange(market)
    order = ex.place_order(SYMBOL, OrderProposal(D("100.20"), D("1"), Side.BUY, OrderType.IOC))
    assert order.size == D("1") and order.price == D("100.10")


@pytest.mark.parametrize(
    "proposal",
    [
        OrderProposal(None, D("0"), Side.BUY, OrderType.MARKET),
        OrderProposal(None, D("-1"), Side.BUY, OrderType.MARKET),
        OrderProposal(None, D("1"), Side.BUY, OrderType.IOC),
        OrderProposal(D("1"), D("1"), Side.BUY, OrderType.FOK),
    ],
)
def test_invalid_orders_rejected(market, proposal):
    with pytest.raises(ExchangeError):
        PaperExchange(market).place_order(SYMBOL, proposal)


def test_seeded_market_is_reproducible():
    a = PaperMarket(D("100"), D("0.01"), D("2"), seed=7)
    b = PaperMarket(D("100"), D("0.01"), D("2"), seed=7)
    for _ in range(20):
        a.step(), b.step()
    assert a.price == b.price


def test_inventory_flow_never_negative():
    market = PaperMarket(D("100"), D("0"), D("2"), inventory_flow=D("5"), seed=3)
    spot = PaperExchange(market, balances={"BTC": D("0.1")})
    market.spot_venue = spot
    for _ in range(50):
        market.step()
        assert spot.get_balance("BTC") >= 0
