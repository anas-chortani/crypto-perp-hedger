"""Run the hedger in paper mode and plot spot inventory, perp hedge and net delta per tick.

Usage:  pip install matplotlib
        python scripts/plot_paper_run.py --ticks 200 --out assets/portfolio/diagrams/paper-run-delta.png

All data comes from the simulated paper exchange (seeded random walk), not from a real market.
"""

from __future__ import annotations

import argparse
import logging
from decimal import Decimal

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from perp_hedger.config import load_config  # noqa: E402
from perp_hedger.exchanges import PaperExchange, PaperMarket  # noqa: E402
from perp_hedger.hedger import Hedger  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("-c", "--config", default="conf/strategy/config.yml")
    parser.add_argument("--ticks", type=int, default=200)
    parser.add_argument("--out", default="assets/portfolio/diagrams/paper-run-delta.png")
    args = parser.parse_args()

    logging.disable(logging.INFO)
    cfg = load_config(args.config, env_file=None)
    p, s = cfg.paper, cfg.strategy
    s.max_iterations, s.poll_interval_seconds = 1, 0

    market = PaperMarket(p.start_price, p.volatility, p.spread_bps, p.inventory_flow, p.seed)
    spot = PaperExchange(market, balances={cfg.spot.base_asset: p.start_spot_balance})
    perp = PaperExchange(market, positions={cfg.perp.symbol: p.start_perp_position}, fee_bps=p.fee_bps)
    market.spot_venue = spot
    hedger = Hedger(spot, perp, cfg.spot.symbol, cfg.perp.symbol, s, sleep=lambda _: None)

    spot_q, hedge_q, before, after = [], [], [], []
    for _ in range(args.ticks):
        market.step()
        hedger.step()
        sq = spot.get_balance(cfg.spot.base_asset)
        pq = perp.get_position(cfg.perp.symbol)
        spot_q.append(float(sq))
        hedge_q.append(float(-pq))
        before.append(float(hedger.stats.deltas[-1]))
        after.append(float(s.hedge_ratio * sq + pq))

    unhedged = max(abs(Decimal(str(x))) for x in spot_q)
    worst_after = max(map(abs, after))
    print(f"ticks={args.ticks} orders={hedger.stats.orders} max|delta after hedge|={worst_after:.4f}")
    print(f"max unhedged exposure={unhedged:.4f} fees={hedger.stats.fees}")

    x = range(1, args.ticks + 1)
    fig, (top, bottom) = plt.subplots(
        2, 1, figsize=(12, 7), sharex=True, gridspec_kw={"height_ratios": [3, 2]}
    )
    top.plot(x, spot_q, color="#2563eb", lw=1.6, label="Spot inventory (BTC)")
    top.step(x, hedge_q, color="#f97316", lw=1.6, where="post", label="Perp short (BTC, sign flipped)")
    top.set_ylabel("BTC")
    top.legend(loc="lower right", frameon=False)
    top.set_title("Paper-mode simulation: perp hedge tracking a changing spot inventory", loc="left")

    thr = float(s.rebalance_threshold)
    bottom.axhspan(-thr, thr, color="#16a34a", alpha=0.12, label=f"Threshold +/-{thr}")
    bottom.plot(x, before, color="#9ca3af", lw=1, label="Net delta before hedge")
    bottom.plot(x, after, color="#111827", lw=1.4, label="Net delta after hedge")
    bottom.set_ylabel("Net delta (BTC)")
    bottom.set_xlabel("Tick")
    bottom.legend(loc="upper right", frameon=False, ncol=3)
    for ax in (top, bottom):
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(alpha=0.25)
    note = f"Seeded simulation (seed={p.seed}); not real market data."
    fig.text(0.01, 0.005, note, fontsize=8, color="#6b7280")
    fig.tight_layout()
    fig.savefig(args.out, dpi=150)
    print(f"saved {args.out}")


if __name__ == "__main__":
    main()
