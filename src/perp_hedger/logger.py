"""Logging setup: console output plus separate info and error log files."""

from __future__ import annotations

import logging
from pathlib import Path

FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"


def setup_logging(log_dir: str | Path = "logs", level: int = logging.INFO) -> logging.Logger:
    """Configure the `perp_hedger` logger once and return it.

    - console: INFO and above
    - <log_dir>/info.log: INFO and above
    - <log_dir>/error.log: ERROR and above
    """
    logger = logging.getLogger("perp_hedger")
    if logger.handlers:
        return logger

    log_path = Path(log_dir)
    log_path.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter(FORMAT)
    logger.setLevel(level)

    for handler, handler_level in (
        (logging.StreamHandler(), level),
        (logging.FileHandler(log_path / "info.log", encoding="utf-8"), logging.INFO),
        (logging.FileHandler(log_path / "error.log", encoding="utf-8"), logging.ERROR),
    ):
        handler.setLevel(handler_level)
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    return logger
