"""End-to-end smoke tests of the CLI in paper mode, and the live-trading safety guard."""

import pytest

from perp_hedger.app import SafetyError, build_hedger, main
from perp_hedger.config import load_config


def test_cli_paper_run_succeeds(write_config, example_config_dict, tmp_path, capsys):
    code = main(["-c", str(write_config(example_config_dict)), "-n", "20", "--interval", "0"])
    out = capsys.readouterr().out
    assert code == 0
    assert "Run summary" in out and "iterations        : 20" in out
    assert (tmp_path / "trades.csv").exists()
    assert (tmp_path / "logs" / "info.log").exists()


def test_cli_bad_config_returns_2(tmp_path, capsys):
    assert main(["-c", str(tmp_path / "missing.yml")]) == 2
    assert "Configuration error" in capsys.readouterr().err


def _live_cfg(write_config, data):
    data["mode"] = "live"
    data["spot"]["exchange"] = "binance"
    data["perp"]["exchange"] = "binanceusdm"
    return load_config(write_config(data), env_file=None)


def test_live_refused_without_flag(write_config, example_config_dict, monkeypatch):
    monkeypatch.setenv("HEDGER_ENABLE_LIVE_TRADING", "true")
    with pytest.raises(SafetyError):
        build_hedger(_live_cfg(write_config, example_config_dict), allow_live=False)


def test_live_refused_without_env(write_config, example_config_dict, monkeypatch):
    monkeypatch.delenv("HEDGER_ENABLE_LIVE_TRADING", raising=False)
    with pytest.raises(SafetyError):
        build_hedger(_live_cfg(write_config, example_config_dict), allow_live=True)


def test_testnet_without_keys_fails_safely(write_config, example_config_dict, monkeypatch):
    for var in ("SPOT_API_KEY", "SPOT_API_SECRET", "PERP_API_KEY", "PERP_API_SECRET"):
        monkeypatch.delenv(var, raising=False)
    example_config_dict.update(mode="testnet")
    example_config_dict["spot"]["exchange"] = "binance"
    example_config_dict["perp"]["exchange"] = "binanceusdm"
    assert main(["-c", str(write_config(example_config_dict)), "-n", "1"]) == 1
