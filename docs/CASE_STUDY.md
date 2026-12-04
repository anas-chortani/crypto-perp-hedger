# Case Study — Crypto Perp Hedger

*A delta-neutral hedging bot for crypto inventory, built in Python.*

> **Project type:** personal portfolio project (working prototype). It has not been deployed for a client,
> has not traded real money, and has no production users. All figures below come from the bot's simulated
> paper mode, its automated test suite or one short Bybit demo session with test funds.

## 1. Project overview

Crypto Perp Hedger watches a spot crypto balance and a perpetual futures position and keeps their combined
price exposure ("delta") near a target, usually zero. When the spot balance changes, the bot opens, increases
or reduces a perp short so that a price move no longer changes the value of the combined position much.

## 2. Business context

Many crypto businesses hold inventory as a by-product of their activity rather than as a bet on price:

- market makers and liquidity providers accumulate coins from fills;
- token projects and DAOs hold treasury tokens;
- OTC desks and payment processors hold coins between buying and selling;
- yield and basis-trading strategies hold spot and want the price risk removed.

Perpetual futures are the usual hedging tool because they are liquid, available 24/7 and need no expiry
roll. The hedge has to be adjusted every time the inventory changes, which is where automation helps.

## 3. Target audience

Small trading firms, independent algorithmic traders, crypto startups with treasury exposure, and
developers who need a clean, tested starting point for an exchange-agnostic trading bot.

## 4. Business challenge

- Manual hedging is slow: inventory changes at any hour, and every delay is unhedged exposure.
- Over-hedging is costly: trading on every tiny change wastes fees and spread.
- Exchange APIs differ and fail: each exchange has its own symbols, position formats and error types,
  and network errors or rate limits must not crash the bot or leave it in an unknown state.
- Mistakes are expensive: an untested bot connected to a live account can lose money quickly.

## 5. Project objectives

1. Keep net delta within a configurable band using as few orders as practical.
2. Support many exchanges through one code path.
3. Make the bot safe to run and demonstrate without money (paper mode by default).
4. Make it configurable without code changes, with validation that catches bad settings at startup.
5. Back the behaviour with automated tests that run without network access.

## 6. My role and responsibilities

Project owner, working with AI assistance (Claude, by Anthropic), which wrote much of the code, tests and
documentation under my direction. I set the requirements, strategy and safety choices, and approved the
verification runs on my machine and Bybit demo account. The repository began as an unfinished skeleton (a logger, an order/trade data model and a
stub exchange loader) whose core modules were missing, so it could not run. The AI-assisted work:

- audited the skeleton and kept its useful parts (data model, info/error logging design);
- designed and wrote the strategy, exchange interface, paper exchange simulator and ccxt adapter;
- added configuration validation, the CLI, the trade journal and the live-trading safety guard;
- added a testnet connector for Bybit and Binance demo trading that refuses non-test endpoints;
- wrote 79 automated tests and a CI pipeline for Linux and Windows;
- wrote the documentation, diagrams and this case study.

## 7. Solution architecture

```mermaid
flowchart LR
    CFG[YAML config + .env] --> APP[CLI + safety guard]
    APP --> H[Hedger strategy]
    H --> IF{{ExchangeClient interface}}
    IF --> PAPER[Paper exchange simulator]
    IF --> CCXT[ccxt adapter] --> EX[Binance / Bybit / OKX ...]
    H --> JOURNAL[CSV journal + logs]
```

- **Strategy (`hedger.py`)**: a pure decision function, `compute_hedge()`, plus a loop that handles timing,
  errors and logging. Keeping the decision pure made it easy to test every edge case.
- **Exchange layer**: one small interface (order book, balance, position, place order) with two
  implementations: a simulator for paper mode and a ccxt adapter for real exchanges.
- **Configuration**: YAML validated by pydantic. Keys come only from environment variables.

## 8. Development methodology

Audit first, then incremental, test-backed changes: build the data flow in paper mode, cover the decision
logic with unit tests, add the ccxt adapter tested against mocked responses, then add failure-path tests
(outages, repeated errors, Ctrl+C) and the CI pipeline. Each step is a separate Git commit.

## 9. Key functionalities

- Threshold-based rebalancing with configurable hedge ratio and target delta
- Order size cap, minimum size and lot-step rounding
- Market or immediate-or-cancel limit orders with a slippage cap
- Paper exchange with seeded price simulation, spread, fees and inventory flow
- Exchange errors handled with exponential backoff and a stop after N consecutive failures
- CSV journal of every order, console and file logging, run summary
- Live trading refused unless two separate opt-ins are present

## 10. Technical challenges and solutions

| Challenge | Solution |
|---|---|
| Exchanges report perp positions differently (contracts vs coins, long/short fields) | The adapter converts every position to signed base-asset units: `contracts x contractSize`, negative for shorts |
| Floating-point errors in order sizes | `Decimal` throughout; rounding down to the exchange lot step; float only when calling ccxt |
| Over-trading on small changes | Rebalance band (`rebalance_threshold`) and minimum order size |
| Large hedges moving the market | Per-order cap; the remainder is hedged on the next ticks |
| Network failures and rate limits | All ccxt errors are wrapped in one `ExchangeError`; the loop backs off and stops cleanly after repeated failures |
| Risk of accidental live trading | Paper by default; live needs a CLI flag *and* an environment variable |
| Test environments that silently fall back to production | The testnet connector checks every API URL after switching and refuses to start if any is not a known test host |
| A timed-out order may still have been filled | Orders are never re-sent automatically; the next tick re-reads the real position, and testnet orders are polled until final |
| Testing without exchange access | Paper exchange for integration tests; `unittest.mock` stand-ins for ccxt responses |
| Original code loaded modules by name with `importlib` | Replaced with a check against ccxt's list of known exchanges |

## 11. Business value

For a business holding crypto inventory, a tool like this:

- reduces the time inventory sits unhedged, without someone watching screens;
- limits trading costs by only acting outside a tolerance band;
- keeps an auditable record of every hedge order;
- can be pointed at a different exchange through configuration rather than a rewrite.

## 12. Verified results

These are the only results claimed, and all were produced in December 2026:

- 78 automated tests passed on Python 3.10 and 3.13, and the current 79 on Windows with Python 3.14; line coverage 97% (pytest-cov).
- Real ccxt client objects for Bybit (demo, testnet) and Binance (demo) switch to test hosts, checked offline.
- A clean install from the repository works on Python 3.10 (`pip install -e ".[dev]"`, tests, paper run).
- In a 200-tick seeded paper simulation with the example config, net delta returned inside the ±0.02 BTC band
  after every hedge once the initial 1 BTC position had been hedged (the first hedge is capped at 0.5 BTC per
  order, so the initial position takes two ticks). These numbers come from simulated data, not a market.
- One 10-tick Bybit demo session (test funds, 2026-12-04), hedging 5% of a 1 BTC balance: 5 market orders of 0.01 BTC filled, net delta of the hedged part went from
  0.050 to 0.000 with 0 exchange errors, and the exchange reported the matching -0.050 BTC position.

Not verified: longer demo sessions, IOC orders, Binance demo, a live account, latency, and profitability (the bot is a
risk-management tool, not a profit strategy).

## 13. Limitations

One asset pair per process; REST polling rather than WebSockets; no funding-rate, margin or liquidation
monitoring; no historical backtester; testnet mode exercised in one short Bybit demo session only. See the README for details.

## 14. Potential commercial applications

- Treasury hedging for token projects holding their own or other tokens
- Inventory hedging add-on for market-making bots
- Delta-neutral funding-rate (basis) strategies
- Automated hedge for OTC or payment businesses between buy and sell legs
- A starting framework for custom exchange-agnostic trading bots (the exchange layer and config are reusable)
