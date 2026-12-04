"""Load and validate the YAML configuration. API keys come only from environment variables."""

from __future__ import annotations

import os
from decimal import Decimal
from pathlib import Path
from typing import Literal

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field, ValidationError, model_validator


class ConfigError(Exception):
    """Raised when the configuration file is missing or invalid."""


class VenueConfig(BaseModel):
    exchange: str = Field(min_length=1, description="'paper' or a ccxt exchange id, e.g. 'binance'")
    symbol: str = Field(min_length=3, description="Unified ccxt symbol, e.g. BTC/USDT or BTC/USDT:USDT")
    api_key_env: str | None = None
    api_secret_env: str | None = None

    @property
    def base_asset(self) -> str:
        return self.symbol.split("/")[0]

    def credentials(self) -> tuple[str | None, str | None]:
        key = os.getenv(self.api_key_env) if self.api_key_env else None
        secret = os.getenv(self.api_secret_env) if self.api_secret_env else None
        return key, secret


class StrategyConfig(BaseModel):
    hedge_ratio: Decimal = Field(default=Decimal("1"), ge=0, le=2)
    target_delta: Decimal = Decimal("0")
    rebalance_threshold: Decimal = Field(gt=0)
    min_order_size: Decimal = Field(gt=0)
    max_order_size: Decimal = Field(gt=0)
    amount_step: Decimal = Field(default=Decimal("0.001"), gt=0)
    order_type: Literal["market", "ioc"] = "market"
    slippage_bps: Decimal = Field(default=Decimal("10"), ge=0, le=500)
    poll_interval_seconds: float = Field(default=5.0, ge=0)
    max_iterations: int | None = Field(default=None, ge=1)
    max_consecutive_errors: int = Field(default=5, ge=1)

    @model_validator(mode="after")
    def _check_sizes(self) -> StrategyConfig:
        if self.min_order_size > self.max_order_size:
            raise ValueError("min_order_size must be <= max_order_size")
        return self


class PaperConfig(BaseModel):
    start_price: Decimal = Field(default=Decimal("60000"), gt=0)
    volatility: Decimal = Field(default=Decimal("0.002"), ge=0, le=Decimal("0.2"))
    spread_bps: Decimal = Field(default=Decimal("2"), ge=0)
    fee_bps: Decimal = Field(default=Decimal("4"), ge=0)
    start_spot_balance: Decimal = Field(default=Decimal("1"), ge=0)
    start_perp_position: Decimal = Decimal("0")
    inventory_flow: Decimal = Field(default=Decimal("0.05"), ge=0)
    seed: int | None = 42


class TestnetConfig(BaseModel):
    environment: Literal["demo", "testnet"] = "demo"


class AppConfig(BaseModel):
    mode: Literal["paper", "testnet", "live"] = "paper"
    spot: VenueConfig
    perp: VenueConfig
    strategy: StrategyConfig
    paper: PaperConfig = PaperConfig()
    testnet: TestnetConfig = TestnetConfig()
    journal_path: str = "data/trades.csv"
    log_dir: str = "logs"

    @model_validator(mode="after")
    def _check_mode(self) -> AppConfig:
        if self.spot.base_asset != self.perp.base_asset:
            raise ValueError(
                f"spot and perp must hedge the same asset ({self.spot.base_asset} != {self.perp.base_asset})"
            )
        if self.mode == "paper" and (self.spot.exchange != "paper" or self.perp.exchange != "paper"):
            raise ValueError("mode 'paper' requires exchange: paper for both spot and perp")
        if self.mode != "paper" and "paper" in (self.spot.exchange, self.perp.exchange):
            raise ValueError(f"mode '{self.mode}' cannot use the paper exchange")
        if self.mode == "testnet":
            from perp_hedger.exchanges.testnet import SUPPORTED

            env = self.testnet.environment
            for venue in (self.spot, self.perp):
                if env not in SUPPORTED.get(venue.exchange.lower(), {}):
                    supported = ", ".join(f"{ex} ({'/'.join(envs)})" for ex, envs in SUPPORTED.items())
                    raise ValueError(
                        f"testnet mode: '{venue.exchange}' has no supported '{env}' environment ({supported})"
                    )
        return self


def load_config(path: str | Path, env_file: str | Path | None = ".env") -> AppConfig:
    """Read a YAML file into a validated AppConfig. Loads `.env` (if present) for API keys."""
    if env_file and Path(env_file).exists():
        load_dotenv(env_file)
    config_path = Path(path)
    if not config_path.is_file():
        raise ConfigError(f"config file not found: {config_path}")
    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"invalid YAML in {config_path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"{config_path} is empty or not a mapping")
    try:
        return AppConfig.model_validate(raw)
    except ValidationError as exc:
        raise ConfigError(f"invalid configuration in {config_path}:\n{exc}") from exc
