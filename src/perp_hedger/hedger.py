"""Hedging strategy: keep (hedge_ratio x spot inventory + perp position) close to a target delta."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import ROUND_DOWN, Decimal

from perp_hedger.config import StrategyConfig
from perp_hedger.data_types import Order, OrderProposal, OrderType, Side
from perp_hedger.exchanges.base import ExchangeClient, ExchangeError
from perp_hedger.journal import TradeJournal

log = logging.getLogger("perp_hedger.hedger")
BPS = Decimal("0.0001")


def compute_hedge(spot_qty: Decimal, perp_position: Decimal, cfg: StrategyConfig) -> OrderProposal | None:
    """Return the perp order that moves net delta back toward the target, or None if within bounds.

    net delta = hedge_ratio * spot_qty + perp_position   (perp short is negative)
    """
    deviation = cfg.hedge_ratio * spot_qty + perp_position - cfg.target_delta
    if abs(deviation) <= cfg.rebalance_threshold:
        return None
    amount = min(abs(deviation), cfg.max_order_size)
    amount = (amount / cfg.amount_step).to_integral_value(rounding=ROUND_DOWN) * cfg.amount_step
    if amount < cfg.min_order_size:
        return None
    side = Side.SELL if deviation > 0 else Side.BUY
    order_type = OrderType.MARKET if cfg.order_type == "market" else OrderType.IOC
    return OrderProposal(price=None, amount=amount, side=side, type=order_type)


@dataclass
class RunStats:
    iterations: int = 0
    orders: int = 0
    errors: int = 0
    volume: Decimal = Decimal("0")
    fees: Decimal = Decimal("0")
    max_abs_delta: Decimal = Decimal("0")
    last_delta: Decimal = Decimal("0")
    deltas: list[Decimal] = field(default_factory=list)


class Hedger:
    def __init__(
        self,
        spot: ExchangeClient,
        perp: ExchangeClient,
        spot_symbol: str,
        perp_symbol: str,
        cfg: StrategyConfig,
        journal: TradeJournal | None = None,
        on_tick: Callable[[], None] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.spot, self.perp = spot, perp
        self.spot_symbol, self.perp_symbol = spot_symbol, perp_symbol
        self.base_asset = spot_symbol.split("/")[0]
        self.cfg = cfg
        self.journal = journal
        self.on_tick = on_tick
        self.sleep = sleep
        self.stats = RunStats()

    def _price(self, proposal: OrderProposal) -> Decimal | None:
        if proposal.type is not OrderType.IOC:
            return None
        book = self.perp.get_orderbook(self.perp_symbol)
        slip = (
            1 + self.cfg.slippage_bps * BPS if proposal.side is Side.BUY else 1 - self.cfg.slippage_bps * BPS
        )
        touch = book.best_ask if proposal.side is Side.BUY else book.best_bid
        return (touch * slip).quantize(Decimal("0.01"))

    def step(self) -> Order | None:
        """One hedge cycle: read exposure, decide, place at most one order."""
        spot_qty = self.spot.get_balance(self.base_asset)
        perp_pos = self.perp.get_position(self.perp_symbol)
        delta = self.cfg.hedge_ratio * spot_qty + perp_pos
        self.stats.last_delta = delta
        self.stats.deltas.append(delta)
        self.stats.max_abs_delta = max(self.stats.max_abs_delta, abs(delta - self.cfg.target_delta))

        proposal = compute_hedge(spot_qty, perp_pos, self.cfg)
        if proposal is None:
            log.info("spot=%s perp=%s net_delta=%s -> within threshold", spot_qty, perp_pos, delta)
            return None

        proposal.price = self._price(proposal)
        order = self.perp.place_order(self.perp_symbol, proposal)
        self.stats.orders += 1
        self.stats.volume += order.size
        self.stats.fees += order.fee
        signed_fill = order.size if order.side is Side.BUY else -order.size
        self.stats.last_delta = delta + signed_fill
        log.info(
            "spot=%s perp=%s net_delta=%s -> %s %s %s @ %s (filled %s)",
            spot_qty,
            perp_pos,
            delta,
            order.side.value.upper(),
            order.amount,
            self.perp_symbol,
            order.price,
            order.size,
        )
        if self.journal:
            self.journal.record(order, spot_qty=spot_qty, perp_before=perp_pos)
        return order

    def run(self) -> RunStats:
        """Loop until max_iterations, Ctrl+C, or too many consecutive exchange errors."""
        consecutive_errors = 0
        try:
            while self.cfg.max_iterations is None or self.stats.iterations < self.cfg.max_iterations:
                if self.on_tick:
                    self.on_tick()
                try:
                    self.step()
                    consecutive_errors = 0
                except ExchangeError as exc:
                    consecutive_errors += 1
                    self.stats.errors += 1
                    log.error("exchange error (%d in a row): %s", consecutive_errors, exc)
                    if consecutive_errors >= self.cfg.max_consecutive_errors:
                        log.error("stopping: %d consecutive exchange errors", consecutive_errors)
                        break
                    self.sleep(min(60.0, self.cfg.poll_interval_seconds * 2**consecutive_errors))
                self.stats.iterations += 1
                if self.cfg.max_iterations is None or self.stats.iterations < self.cfg.max_iterations:
                    self.sleep(self.cfg.poll_interval_seconds)
        except KeyboardInterrupt:
            log.info("interrupted by user, stopping")
        return self.stats
