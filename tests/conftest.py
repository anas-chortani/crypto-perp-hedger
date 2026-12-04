from decimal import Decimal
from pathlib import Path

import pytest
import yaml

from perp_hedger.config import StrategyConfig

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def strategy_cfg() -> StrategyConfig:
    return StrategyConfig(
        rebalance_threshold=Decimal("0.02"),
        min_order_size=Decimal("0.001"),
        max_order_size=Decimal("0.5"),
        amount_step=Decimal("0.001"),
        poll_interval_seconds=0,
        max_iterations=10,
    )


@pytest.fixture
def example_config_dict() -> dict:
    return yaml.safe_load((ROOT / "conf" / "strategy" / "config.yml").read_text())


@pytest.fixture
def write_config(tmp_path):
    def _write(data: dict) -> Path:
        data = dict(data)
        data["journal_path"] = str(tmp_path / "trades.csv")
        data["log_dir"] = str(tmp_path / "logs")
        path = tmp_path / "config.yml"
        path.write_text(yaml.safe_dump(data))
        return path

    return _write
