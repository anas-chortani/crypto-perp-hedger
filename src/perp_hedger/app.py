"""Wire configuration, exchanges and strategy together; command-line entry point."""

from __future__ import annotations

import argparse
import os
import sys

from perp_hedger import __version__
from perp_hedger.config import AppConfig, ConfigError, load_config
from perp_hedger.exchanges import ExchangeClient, ExchangeError, PaperExchange, PaperMarket, connect_exchange
from perp_hedger.hedger import Hedger, RunStats
from perp_hedger.journal import TradeJournal
from perp_hedger.logger import setup_logging

LIVE_ENV_FLAG = "HEDGER_ENABLE_LIVE_TRADING"


class SafetyError(Exception):
    """Raised when live trading is requested without both explicit opt-ins."""


def build_hedger(cfg: AppConfig, allow_live: bool = False) -> Hedger:
    on_tick = None
    if cfg.mode == "paper":
        p = cfg.paper
        market = PaperMarket(p.start_price, p.volatility, p.spread_bps, p.inventory_flow, p.seed)
        quote = cfg.spot.symbol.split("/")[1].split(":")[0]
        spot: ExchangeClient = PaperExchange(
            market, name="paper-spot", balances={cfg.spot.base_asset: p.start_spot_balance}, quote_asset=quote
        )
        perp: ExchangeClient = PaperExchange(
            market, name="paper-perp", positions={cfg.perp.symbol: p.start_perp_position}, fee_bps=p.fee_bps
        )
        market.spot_venue = spot  # type: ignore[assignment]
        on_tick = market.step
    else:
        sandbox = cfg.mode == "testnet"
        if not sandbox and not (allow_live and os.getenv(LIVE_ENV_FLAG, "").lower() == "true"):
            raise SafetyError(
                f"live trading needs both the --live flag and {LIVE_ENV_FLAG}=true in the environment"
            )
        spot = connect_exchange(cfg.spot.exchange, *cfg.spot.credentials(), sandbox=sandbox)
        perp = connect_exchange(cfg.perp.exchange, *cfg.perp.credentials(), sandbox=sandbox)

    return Hedger(
        spot,
        perp,
        cfg.spot.symbol,
        cfg.perp.symbol,
        cfg.strategy,
        journal=TradeJournal(cfg.journal_path),
        on_tick=on_tick,
    )


def format_summary(stats: RunStats, hedger: Hedger) -> str:
    lines = [
        "",
        "=== Run summary ===",
        f"iterations        : {stats.iterations}",
        f"hedge orders      : {stats.orders}",
        f"volume (base)     : {stats.volume}",
        f"fees (quote)      : {stats.fees}",
        f"exchange errors   : {stats.errors}",
        f"final net delta   : {stats.last_delta}  (after last hedge)",
        f"max pre-hedge drift: {stats.max_abs_delta}  (largest |delta - target| seen)",
    ]
    if isinstance(hedger.perp, PaperExchange):
        lines.append(f"final price (sim) : {hedger.perp.market.price}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="perp-hedger", description="Delta-neutral spot/perp hedging bot")
    parser.add_argument("-c", "--config", default="conf/strategy/config.yml", help="path to YAML config")
    parser.add_argument("-n", "--iterations", type=int, help="override strategy.max_iterations")
    parser.add_argument("--interval", type=float, help="override strategy.poll_interval_seconds")
    parser.add_argument("--live", action="store_true", help="allow mode: live (also needs env flag)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args(argv)

    try:
        cfg = load_config(args.config)
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2
    if args.iterations is not None:
        cfg.strategy.max_iterations = args.iterations
    if args.interval is not None:
        cfg.strategy.poll_interval_seconds = args.interval

    log = setup_logging(cfg.log_dir)
    log.info(
        "perp-hedger %s starting in %s mode: spot %s %s, perp %s %s",
        __version__,
        cfg.mode.upper(),
        cfg.spot.exchange,
        cfg.spot.symbol,
        cfg.perp.exchange,
        cfg.perp.symbol,
    )
    try:
        hedger = build_hedger(cfg, allow_live=args.live)
    except (SafetyError, ExchangeError) as exc:
        log.error("startup failed: %s", exc)
        return 1
    stats = hedger.run()
    print(format_summary(stats, hedger))
    return 0 if stats.errors < cfg.strategy.max_consecutive_errors else 1


if __name__ == "__main__":
    sys.exit(main())
