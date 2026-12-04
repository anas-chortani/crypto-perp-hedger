from decimal import Decimal as D

from perp_hedger.data_types import OrderType, Side
from perp_hedger.hedger import compute_hedge


def test_no_order_within_threshold(strategy_cfg):
    assert compute_hedge(D("1.0"), D("-0.99"), strategy_cfg) is None


def test_long_exposure_sells_perp(strategy_cfg):
    order = compute_hedge(D("0.3"), D("0"), strategy_cfg)
    assert order.side is Side.SELL and order.amount == D("0.3") and order.type is OrderType.MARKET


def test_short_exposure_buys_perp(strategy_cfg):
    order = compute_hedge(D("0.5"), D("-0.8"), strategy_cfg)
    assert order.side is Side.BUY and order.amount == D("0.3")


def test_order_capped_at_max_size(strategy_cfg):
    assert compute_hedge(D("10"), D("0"), strategy_cfg).amount == D("0.5")


def test_amount_rounded_down_to_step(strategy_cfg):
    assert compute_hedge(D("0.12345"), D("0"), strategy_cfg).amount == D("0.123")


def test_below_min_size_after_rounding_is_skipped(strategy_cfg):
    strategy_cfg.rebalance_threshold = D("0.0001")
    strategy_cfg.min_order_size = D("0.01")
    assert compute_hedge(D("0.0099"), D("0"), strategy_cfg) is None


def test_hedge_ratio_and_target_delta(strategy_cfg):
    strategy_cfg.hedge_ratio = D("0.5")
    strategy_cfg.target_delta = D("0.1")
    # 0.5 * 1.0 + 0 - 0.1 = 0.4 too long -> sell 0.4
    order = compute_hedge(D("1.0"), D("0"), strategy_cfg)
    assert order.side is Side.SELL and order.amount == D("0.4")


def test_ioc_order_type(strategy_cfg):
    strategy_cfg.order_type = "ioc"
    assert compute_hedge(D("1"), D("0"), strategy_cfg).type is OrderType.IOC
