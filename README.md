# Crypto Perp Hedger

**A Python bot that keeps a crypto spot inventory delta-neutral by automatically adjusting a short perpetual futures position.**

[![CI](https://github.com/anas-chortani/crypto-perp-hedger/actions/workflows/ci.yml/badge.svg)](https://github.com/anas-chortani/crypto-perp-hedger/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%20%E2%80%93%203.14-blue)
![Tests](https://img.shields.io/badge/tests-79%20passing-brightgreen)
![Mode](https://img.shields.io/badge/default-paper%20trading-orange)
![License](https://img.shields.io/badge/license-MIT-lightgrey)

> Status: working prototype. Paper mode (fully simulated) is tested end to end. Testnet mode (Bybit and
> Binance demo trading, Bybit testnet, via [ccxt](https://github.com/ccxt/ccxt)) has been run
> once on **Bybit demo trading** (10 ticks, test funds only); the Binance demo and Bybit testnet environments
> are only verified offline.
> It is not production-ready, and nothing here has been run with real money.
> See [Current limitations](#current-limitations).

![Paper-mode run](assets/portfolio/screenshots/terminal-paper-run.png)

---

## Contents

- [Overview](#overview)
- [Key features](#key-features)
- [Technology stack](#technology-stack)
- [Architecture](#architecture)
- [How a hedge cycle works](#how-a-hedge-cycle-works)
- [Repository structure](#repository-structure)
- [Installation](#installation)
- [Configuration](#configuration)
- [Usage](#usage)
- [Testing](#testing)
- [Security considerations](#security-considerations)
- [Current limitations](#current-limitations)
- [Future improvements](#future-improvements)
- [Author](#author)
- [License](#license)

## Overview

**The problem.** Anyone who holds crypto inventory they do not want price exposure on (a market maker
accumulating fills, a token treasury, an OTC desk between trades, a yield strategy holding spot) loses money
when the price moves. Hedging by hand means watching balances all day and placing futures orders at the
right size, which is slow and error-prone.

**The solution.** Crypto Perp Hedger reads the spot balance and the perpetual futures position on every
tick, computes the net exposure (delta) and, when it drifts beyond a configured threshold, places a perp
order that brings it back to target. Order sizes are capped, rounded to the exchange lot size and logged to
a CSV journal. It runs in a fully simulated **paper mode** by default, so the logic can be demonstrated and
tuned without keys or money.

```
net delta = hedge_ratio x spot_balance + perp_position        (a perp short is negative)
```

## Key features

| Feature | Details |
|---|---|
| Threshold rebalancing | Trades only when `|net delta - target|` exceeds `rebalance_threshold`, to avoid over-trading |
| Configurable hedge | `hedge_ratio` (e.g. 1.0 = full hedge, 0.5 = half) and `target_delta` (keep some exposure on purpose) |
| Order controls | Per-order cap (`max_order_size`), minimum size, lot-step rounding, market or IOC limit orders with a slippage cap |
| Paper trading | In-memory exchange with a seeded random-walk price, bid/ask spread, taker fees and simulated inventory flow |
| Exchange-agnostic | Exchange access through ccxt and one small interface; adding a venue means one adapter class |
| Testnet mode | Bybit demo/testnet and Binance demo trading; refuses to start unless every API URL is a test host; read-only `--check` command |
| Order monitoring | In testnet mode each order is polled until filled/cancelled and the confirmed fill, price and fee are logged |
| Validated config | YAML config checked with pydantic (types, ranges, matching assets, mode/exchange consistency) |
| Resilience | Read calls retried with backoff on network errors; orders never auto-resent (avoids double hedges); stop after N consecutive failures |
| Live-trading guard | `mode: live` is refused unless both the `--live` flag and `HEDGER_ENABLE_LIVE_TRADING=true` are set |
| Audit trail | Every order appended to `data/trades.csv`; logs to console, `logs/info.log` and `logs/error.log` |
| Precision | All prices and sizes use `Decimal`, converted to float only at the ccxt boundary |

## Technology stack

| Area | Tools |
|---|---|
| Language | Python 3.10+ (tested on 3.10, 3.13 and 3.14) |
| Exchange API | ccxt (REST) |
| Config & validation | PyYAML, pydantic v2, python-dotenv |
| Testing | pytest, pytest-cov, unittest.mock |
| Quality | ruff (lint + format), GitHub Actions CI on Linux and Windows |
| Charts (optional) | matplotlib |

## Architecture

```mermaid
flowchart LR
    subgraph Config
        Y[config.yml<br/>strategy + venues]
        E[.env<br/>API keys]
    end
    Y --> L[config.py<br/>pydantic validation]
    E --> L
    L --> A[app.py<br/>CLI + safety guard]
    A --> H[Hedger<br/>strategy loop]
    H --> I{{ExchangeClient<br/>interface}}
    I --> P[PaperExchange<br/>+ PaperMarket simulator]
    I --> T[TestnetExchange<br/>verified test hosts]
    I --> C[CcxtExchange<br/>live, guarded]
    T --> X[(ccxt)]
    C --> X
    X --> V[Bybit / Binance<br/>demo, testnet or live]
    H --> J[TradeJournal<br/>data/trades.csv]
    H --> G[Logging<br/>console + logs/]
```

The strategy only talks to the `ExchangeClient` interface (`get_orderbook`, `get_balance`, `get_position`,
`place_order`). Adding an exchange that ccxt does not cover means writing one class with those four methods.

## How a hedge cycle works

```mermaid
flowchart TD
    S([Tick]) --> B[Read spot balance]
    B --> P[Read perp position]
    P --> D["net delta = hedge_ratio x spot + perp"]
    D --> Q{"|delta - target| > threshold?"}
    Q -- no --> W[Wait poll_interval]
    Q -- yes --> Z["size = min(|deviation|, max_order_size)<br/>rounded down to lot step"]
    Z --> M{size >= min_order_size?}
    M -- no --> W
    M -- yes --> O[SELL perp if too long<br/>BUY perp if too short]
    O --> R[Journal + log]
    R --> W
    W --> S
```

The chart below comes from a 200-tick paper run (seeded simulation, not market data). The orange perp
hedge follows the blue spot inventory; the bottom panel shows net delta pulled back inside the
±0.02 BTC band after each hedge. Regenerate it with `python scripts/plot_paper_run.py`.

![Paper run chart](assets/portfolio/diagrams/paper-run-delta.png)

## Repository structure

```
crypto-perp-hedger/
├── src/perp_hedger/
│   ├── app.py              # CLI, wiring, live-trading guard, run summary
│   ├── hedger.py           # strategy loop + compute_hedge() decision function
│   ├── config.py           # YAML loading and pydantic validation
│   ├── data_types.py       # Order, OrderProposal, Trade, Orderbook, Side, OrderType
│   ├── journal.py          # CSV trade journal
│   ├── logger.py           # console + info/error log files
│   └── exchanges/
│       ├── base.py         # ExchangeClient interface, ExchangeError
│       ├── paper.py        # PaperMarket simulator + PaperExchange
│       ├── ccxt_client.py  # ccxt adapter with read retries
│       └── testnet.py      # demo/testnet connector, endpoint guard, order confirmation
├── conf/strategy/config.yml   # example configuration (paper mode)
├── conf/strategy/config.testnet.example.yml  # Bybit demo example
├── tests/                     # 79 pytest tests, no network needed
├── scripts/plot_paper_run.py  # generates the paper-run chart
├── docs/                      # case study, diagrams
├── assets/portfolio/          # screenshots and diagrams
├── .github/workflows/ci.yml
├── .env.example
├── pyproject.toml
├── requirements.txt / requirements-dev.txt
└── main.py                    # `python main.py` without installing
```

## Installation

Requires Python 3.10 or newer and Git.

**Windows (PowerShell)**

```powershell
git clone https://github.com/anas-chortani/crypto-perp-hedger.git
cd crypto-perp-hedger
py -m venv .venv
.\.venv\Scripts\Activate.ps1      # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -e ".[dev]"
```

**macOS / Linux**

```bash
git clone https://github.com/anas-chortani/crypto-perp-hedger.git
cd crypto-perp-hedger
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

`pip install -r requirements.txt` followed by `python main.py` also works without installing the package.

## Configuration

All settings live in [`conf/strategy/config.yml`](conf/strategy/config.yml), which is commented line by line.
The main ones:

| Key | Default | Meaning |
|---|---|---|
| `mode` | `paper` | `paper` (simulated), `testnet` (exchange demo/testnet), `live` (guarded) |
| `testnet.environment` | `demo` | `demo` (Bybit or Binance demo trading) or `testnet` (Bybit testnet) |
| `spot.exchange` / `perp.exchange` | `paper` | `paper` or a ccxt id such as `binance`, `binanceusdm`, `bybit` |
| `spot.symbol` / `perp.symbol` | `BTC/USDT`, `BTC/USDT:USDT` | ccxt unified symbols; base assets must match |
| `strategy.hedge_ratio` | `1.0` | Fraction of the spot balance to hedge (0 to 2) |
| `strategy.rebalance_threshold` | `0.02` | Minimum drift (base units) before trading |
| `strategy.max_order_size` | `0.5` | Cap per order |
| `strategy.order_type` | `market` | `market` or `ioc` (limit, immediate-or-cancel, priced with `slippage_bps`) |
| `strategy.max_iterations` | `30` | Remove or set to `null` to run until Ctrl+C |
| `paper.*` | | Start price, volatility, spread, fees, starting balances, inventory flow, random seed |

API keys are never stored in the YAML. For testnet or live mode, copy `.env.example` to `.env` and fill in
the variables the config points to (`SPOT_API_KEY`, `SPOT_API_SECRET`, `PERP_API_KEY`, `PERP_API_SECRET`).

## Usage

```bash
perp-hedger                                   # paper mode with conf/strategy/config.yml
perp-hedger -n 100 --interval 0               # 100 ticks, no delay (quick demo)
perp-hedger -c my-config.yml                  # another config file
python -m perp_hedger --version
```

Each run prints one log line per tick and a summary:

```
=== Run summary ===
iterations        : 12
hedge orders      : 8
volume (base)     : 1.207
fees (quote)      : 28.94463110
exchange errors   : 0
final net delta   : -0.000216380  (after last hedge)
max pre-hedge drift: 0.977502930  (largest |delta - target| seen)
final price (sim) : 59922.40
```

(Output from the default paper config; all figures are simulated.)

**Testnet (test funds only):** copy `conf/strategy/config.testnet.example.yml` to
`conf/strategy/config.testnet.yml` (git-ignored) and follow the steps at its top: create a Bybit demo-trading
API key without withdrawal permission, put it in `.env`, then

```bash
perp-hedger -c conf/strategy/config.testnet.yml --check   # read-only: endpoints, limits, balance, position
perp-hedger -c conf/strategy/config.testnet.yml -n 10     # hedge with test funds
```

Supported: `bybit` (`demo` or `testnet`), `binance` + `binanceusdm` (`demo`). Other exchanges are refused in
testnet mode because their test endpoints have not been checked. **Live:** requires `mode: live`, `HEDGER_ENABLE_LIVE_TRADING=true` and `perp-hedger --live`. Do
not run live without testing on a testnet first.

## Testing

```bash
pytest                                  # 79 tests, about 1 second, no network
pytest --cov=perp_hedger                # with coverage (97% at last run)
ruff check .
```

| Test file | Covers |
|---|---|
| `test_compute_hedge.py` | Decision logic: thresholds, direction, size cap, lot rounding, hedge ratio, target delta |
| `test_config.py` | Valid example config, missing/empty/malformed files, out-of-range values, env credentials |
| `test_paper_exchange.py` | Fills at bid/ask, fees, IOC crossing rules, invalid orders, reproducible seeds |
| `test_ccxt_client.py` | ccxt adapter against a mocked client: parsing, signed positions, order mapping, retries, orders never resent |
| `test_testnet.py` | Real ccxt clients switched to demo/testnet hosts, production-URL guard, unsupported venues, order confirmation, read-only check |
| `test_hedger.py` | Full loop: hedges to neutral, journal, recovery from outages, stop after repeated errors, Ctrl+C |
| `test_app.py` | CLI smoke run, bad config exit code, live-trading guard, testnet without keys fails safely, `--check` output |

![Test results](assets/portfolio/screenshots/pytest-results.png)

### Verified and not verified

| Verified | Not verified |
|---|---|
| 79 automated tests passing, 97% line coverage, CI on Linux and Windows (Python 3.10, 3.13, 3.14) | Live trading with real funds: never run |
| Paper mode, end to end (simulated data) | Partial-fill handling, IOC orders and outages on a real exchange |
| One 10-tick Bybit demo session (test funds, `hedge_ratio: 0.05`): 5 of 5 market orders filled, 0 errors, 0.050 BTC short confirmed by the exchange | Long-duration reliability |
| Binance demo / Bybit testnet endpoint switching (offline only) | Any run on Binance demo or Bybit testnet; profitability |

![Bybit demo run](assets/portfolio/screenshots/bybit-demo-run.png)

## Security considerations

- Paper mode is the default and needs no keys. Live trading needs two separate explicit opt-ins.
- Keys are read from environment variables (`.env`, git-ignored); none are stored in code or config.
- Use exchange API keys with **trading only** permission, **no withdrawals**, and an IP allow-list.
- Testnet mode only starts if every API URL points at a known demo/testnet host, and other exchanges are
  refused in testnet mode until their test endpoints are checked.
- Exchange names are checked against ccxt's list; the original dynamic `importlib` loading of arbitrary
  module names was removed.
- `logs/` and `data/` are git-ignored because they can contain balances and order history.

## Current limitations

- **Live-test coverage is one short session.** On 2026-12-04, `--check` and a 10-tick run succeeded on Bybit demo
  trading: with `hedge_ratio: 0.05` (5% of a 1 BTC balance), 5 market orders of 0.01 BTC filled, net delta (as
  defined above, for the hedged 5%) went from 0.050 to 0.000, 0 exchange errors, and a second
  `--check` confirmed the -0.050 BTC position. IOC orders, partial fills, reconnects and long runs were not
  exercised there. Binance demo and Bybit testnet are verified offline only; live mode has never been run.
- One hedge pair per process; no multi-asset portfolio hedging.
- Polling over REST; no WebSocket streaming of balances or fills.
- No funding-rate awareness, margin/liquidation monitoring or position reconciliation after partial fills.
- IOC orders that do not fill are not retried within the same tick (the next tick re-evaluates).
- The paper simulator's inventory flow is random; it is a demo of the control loop, not a market model or a
  backtest on historical data.

## Future improvements

- Run longer demo sessions, including IOC orders, and a first session on Binance demo trading.
- WebSocket feeds (ccxt.pro) for faster reaction.
- Funding-rate and margin-ratio monitoring with alerts (e.g. Telegram).
- Historical backtest mode using recorded prices and fills.
- Docker image and a small status dashboard.

## Author

**Anas Chortani** — Python developer focusing on crypto trading bots and API automation.
Upwork: [profile](https://www.upwork.com/freelancers/~01e45e3bf23c055d35) · GitHub: [anas-chortani](https://github.com/anas-chortani)

This repository started as an unfinished bot skeleton (logger, data model and exchange-loader stub). In
December 2026 it was developed into this project with AI assistance: Anas Chortani owns the project and set its
requirements, strategy and safety choices; the verification runs were made with their approval on their machine
and Bybit demo account;
Claude (Anthropic) wrote much of the code, tests and documentation under that direction. Some commits carry a
Claude co-author line; the absence of one does not mean no AI assistance was used.

## License

MIT — see [LICENSE](LICENSE).

**Disclaimer:** this software is provided for educational and demonstration purposes. Trading
cryptocurrencies and derivatives carries significant risk. Nothing here is financial advice.
