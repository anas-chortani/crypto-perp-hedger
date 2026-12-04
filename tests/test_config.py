import pytest

from perp_hedger.config import ConfigError, load_config


def test_example_config_is_valid(write_config, example_config_dict):
    cfg = load_config(write_config(example_config_dict), env_file=None)
    assert cfg.mode == "paper"
    assert cfg.spot.base_asset == cfg.perp.base_asset == "BTC"


def test_missing_file_raises(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "nope.yml", env_file=None)


def test_empty_file_raises(tmp_path):
    path = tmp_path / "empty.yml"
    path.write_text("")
    with pytest.raises(ConfigError, match="empty"):
        load_config(path, env_file=None)


def test_malformed_yaml_raises(tmp_path):
    path = tmp_path / "bad.yml"
    path.write_text("mode: [paper\n")
    with pytest.raises(ConfigError, match="invalid YAML"):
        load_config(path, env_file=None)


@pytest.mark.parametrize(
    "section,key,value",
    [
        ("strategy", "rebalance_threshold", -1),
        ("strategy", "min_order_size", 5),  # > max_order_size
        ("strategy", "order_type", "stop"),
        ("strategy", "hedge_ratio", 3),
        ("paper", "start_price", 0),
        (None, "mode", "yolo"),
    ],
)
def test_invalid_values_rejected(write_config, example_config_dict, section, key, value):
    data = example_config_dict
    (data[section] if section else data)[key] = value
    with pytest.raises(ConfigError):
        load_config(write_config(data), env_file=None)


def test_mismatched_assets_rejected(write_config, example_config_dict):
    example_config_dict["perp"]["symbol"] = "ETH/USDT:USDT"
    with pytest.raises(ConfigError, match="same asset"):
        load_config(write_config(example_config_dict), env_file=None)


def test_paper_mode_requires_paper_exchanges(write_config, example_config_dict):
    example_config_dict["spot"]["exchange"] = "binance"
    with pytest.raises(ConfigError, match="paper"):
        load_config(write_config(example_config_dict), env_file=None)


def test_credentials_read_from_env(monkeypatch, write_config, example_config_dict):
    monkeypatch.setenv("SPOT_API_KEY", "k")
    monkeypatch.setenv("SPOT_API_SECRET", "s")
    cfg = load_config(write_config(example_config_dict), env_file=None)
    assert cfg.spot.credentials() == ("k", "s")


def test_testnet_mode_accepts_supported_exchanges(write_config, example_config_dict):
    example_config_dict.update(mode="testnet", testnet={"environment": "testnet"})
    example_config_dict["spot"]["exchange"] = "bybit"
    example_config_dict["perp"]["exchange"] = "bybit"
    assert load_config(write_config(example_config_dict), env_file=None).testnet.environment == "testnet"


@pytest.mark.parametrize("spot,perp,env", [("okx", "okx", "demo"), ("binance", "binanceusdm", "testnet")])
def test_testnet_mode_rejects_unsupported(write_config, example_config_dict, spot, perp, env):
    example_config_dict.update(mode="testnet", testnet={"environment": env})
    example_config_dict["spot"]["exchange"] = spot
    example_config_dict["perp"]["exchange"] = perp
    with pytest.raises(ConfigError, match="no supported"):
        load_config(write_config(example_config_dict), env_file=None)


def test_testnet_example_config_is_valid():
    from conftest import ROOT

    cfg = load_config(ROOT / "conf" / "strategy" / "config.testnet.example.yml", env_file=None)
    assert cfg.mode == "testnet" and cfg.spot.exchange == cfg.perp.exchange == "bybit"
