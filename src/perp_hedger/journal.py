"""Append-only CSV journal of every hedge order, for auditing and analysis."""

from __future__ import annotations

import csv
from decimal import Decimal
from pathlib import Path

from perp_hedger.data_types import Order

COLUMNS = [
    "timestamp",
    "order_id",
    "exchange",
    "market",
    "side",
    "type",
    "amount",
    "filled",
    "price",
    "fee",
    "spot_qty",
    "perp_before",
]


class TradeJournal:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists() or self.path.stat().st_size == 0:
            with self.path.open("w", newline="", encoding="utf-8") as fh:
                csv.writer(fh).writerow(COLUMNS)

    def record(self, order: Order, spot_qty: Decimal, perp_before: Decimal) -> None:
        with self.path.open("a", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerow(
                [
                    order.timestamp,
                    order.id,
                    order.exchange,
                    order.market,
                    order.side.value,
                    order.type.value,
                    order.amount,
                    order.size,
                    order.price,
                    order.fee,
                    spot_qty,
                    perp_before,
                ]
            )
