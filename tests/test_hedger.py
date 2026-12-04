import csv
from decimal import Decimal as D

from perp_hedger.data_types import OrderType
from perp_hedger.exchanges import ExchangeError, PaperExchange, PaperMarket
from perp_hedger.hedger import Hedger
from perp_hedger.journal import TradeJournal

SPOT, PERP = "BTC/USDT", "BTC/USDT:USDT"


def make(strategy_cfg, spot_qty="1", perp_pos="0", flow="0", journal=None):
    market = PaperMarket(D("100"), D("0.001"), D("2"), inventory_flow=D(flow), seed=1)
    spot = PaperExchange(market, balances={"BTC": D(spot_qty)})
    perp = PaperExchange(market, positions={PERP: D(perp_pos)})
    market.spot_venue = spot
    return Hedger(
        spot, perp, SPOT, PERP, strategy_cfg, journal=journal, on_tick=market.step, sleep=lambda s: None
    )


def test_hedges_to_neutral(strategy_cfg):
    hedger = make(strategy_cfg, spot_qty="1.2")
    stats = hedger.run()
    assert hedger.perp.get_position(PERP) == D("-1.2")
    assert stats.orders == 3  # 0.5 + 0.5 + 0.2 (max_order_size cap)
    assert abs(stats.last_delta) <= strategy_cfg.rebalance_threshold


def test_stays_within_threshold_with_inventory_flow(strategy_cfg):
    strategy_cfg.max_iterations = 200
    hedger = make(strategy_cfg, flow="0.05")
    stats = hedger.run()
    assert abs(stats.last_delta) <= strategy_cfg.rebalance_threshold + strategy_cfg.amount_step


def test_ioc_mode_places_ioc_orders(strategy_cfg):
    strategy_cfg.order_type = "ioc"
    hedger = make(strategy_cfg, spot_qty="0.3")
    hedger.run()
    assert hedger.perp.orders[0].type is OrderType.IOC and hedger.perp.orders[0].size == D("0.3")


def test_journal_written(strategy_cfg, tmp_path):
    path = tmp_path / "t.csv"
    make(strategy_cfg, spot_qty="0.3", journal=TradeJournal(path)).run()
    rows = list(csv.DictReader(path.open()))
    assert len(rows) == 1 and rows[0]["side"] == "sell" and D(rows[0]["filled"]) == D("0.3")


class FlakyExchange(PaperExchange):
    def __init__(self, *a, fail_times=0, **kw):
        super().__init__(*a, **kw)
        self.fail_times = fail_times

    def get_position(self, symbol):
        if self.fail_times:
            self.fail_times -= 1
            raise ExchangeError("simulated network outage")
        return super().get_position(symbol)


def test_recovers_from_transient_errors(strategy_cfg):
    hedger = make(strategy_cfg, spot_qty="0.3")
    hedger.perp = FlakyExchange(hedger.perp.market, fail_times=2)
    stats = hedger.run()
    assert stats.errors == 2 and stats.orders == 1


def test_stops_after_max_consecutive_errors(strategy_cfg):
    strategy_cfg.max_iterations = None  # would loop forever without the error limit
    strategy_cfg.max_consecutive_errors = 3
    hedger = make(strategy_cfg)
    hedger.perp = FlakyExchange(hedger.perp.market, fail_times=10**6)
    stats = hedger.run()
    assert stats.errors == 3 and stats.orders == 0


def test_keyboard_interrupt_stops_cleanly(strategy_cfg):
    strategy_cfg.max_iterations = None
    hedger = make(strategy_cfg)

    def interrupt():
        raise KeyboardInterrupt

    hedger.on_tick = interrupt
    assert hedger.run().iterations == 0
