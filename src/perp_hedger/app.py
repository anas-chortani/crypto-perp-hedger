"""Wire configuration, exchanges and strategy together; command-line entry point."""

from __future__ import annotations

import argparse
import logging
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


def connect_venues(cfg: AppConfig, allow_live: bool = False) -> tuple[ExchangeClient, ExchangeClient]:
    """Connect to real exchange endpoints: verified test endpoints, or production behind the guard."""
    if cfg.mode == "live" and not (allow_live and os.getenv(LIVE_ENV_FLAG, "").lower() == "true"):
        raise SafetyError(
            f"live trading needs both the --live flag and {LIVE_ENV_FLAG}=true in the environment"
        )
    env = cfg.testnet.environment
    spot = connect_exchange(cfg.spot.exchange, *cfg.spot.credentials(), mode=cfg.mode, environment=env)
    perp = connect_exchange(cfg.perp.exchange, *cfg.perp.credentials(), mode=cfg.mode, environment=env)
    return spot, perp


def run_check(cfg: AppConfig, log: logging.Logger) -> int:
    """Read-only connectivity check for testnet mode: endpoints, market limits, balances, positions."""
    from perp_hedger.exchanges.testnet import TestnetExchange

    if cfg.mode != "testnet":
        print("--check is for mode: testnet (paper mode needs no connection; live is not checked)")
        return 2
    try:
        spot, perp = connect_venues(cfg)
        lines = ["", f"=== Connection check ({cfg.testnet.environment}, read-only, no orders) ==="]
        for label, client, symbol in (("SPOT", spot, cfg.spot.symbol), ("PERP", perp, cfg.perp.symbol)):
            assert isinstance(client, TestnetExchange)
            report = client.status_report(symbol, cfg.spot.base_asset)
            lines.append(f"[{label}]")
            lines += [f"  {k:<18}: {v}" for k, v in report.items()]
    except ExchangeError as exc:
        log.error("connection check failed: %s", exc)
        return 1
    print("\n".join(lines))
    print("\nOK: both venues reachable on test endpoints.")
    return 0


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
        spot, perp = connect_venues(cfg, allow_live=allow_live)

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
    parser.add_argument(
        "--check",
        action="store_true",
        help="testnet mode: verify connection and print balances/positions, no orders",
    )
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
    if args.check:
        return run_check(cfg, log)
    banner = {
        "paper": "PAPER (simulated, no network)",
        "testnet": f"TESTNET ({cfg.testnet.environment} endpoints, test funds only)",
        "live": "LIVE (real funds)",
    }[cfg.mode]
    log.info(
        "perp-hedger %s starting in %s mode: spot %s %s, perp %s %s",
        __version__,
        banner,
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
