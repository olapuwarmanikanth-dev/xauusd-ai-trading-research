# XAUUSD AI Trading Research — an automated, test-driven strategy research and demo-execution system

A personal engineering project. It is a local multi-agent Python system that **researches, validates, paper-trades
and demo-trades** gold (XAUUSD) strategies on MetaTrader 5. It is built on one principle: *a strategy is guilty until
proven innocent.* Every idea is pre-registered, tested on 22 years of M1 data with costs, split into
discovery/validation/out-of-sample periods, run through an account simulation with hard risk limits, and only then
allowed onto a **DEMO** account.

> **Disclaimer.** This is research software. It trades only on a MetaTrader 5 **DEMO** account; live trading is
> disabled in code and config. No result here proves future profitability, and nothing here is financial advice.

## What this project shows (for reviewers)

| Area | What was built |
|---|---|
| Automation | Windows scheduled tasks run 4 unattended processes (demo trader, paper trader, doctor/health check, optional personal-rule bot) with locks, heartbeats, exponential backoff, self-restart after a slow MT5 start, and stop flags (`DEMO_STOP`, `PAPER_STOP`, `EMERGENCY_STOP`) |
| Broker integration | MetaTrader 5 Python API: order submit/modify/close with magic numbers, a demo-only account guard (refuses any non-demo login), fail-closed account reads, broker-time (EET/EU-DST) handling |
| Data engineering | 22 years of XAUUSD M1 bars resampled to M5…D1, a no-look-ahead `AsOfStore`, parquet trade caches, consistency checks for broker bar revisions |
| Testing | **253 production unit tests** + **258 research-lab tests** (pytest), parity tests between the backtester and the live decision engine, and regression runs before every change |
| Statistics | Pre-registration, Holm multiple-testing correction, t-statistics, profit factor gates, D/V/O period splits, worst/best intrabar ordering bounds |
| Risk engineering | Final-authority RiskEngine: 1% risk per trade, one position at a time, daily/weekly loss limits, a **15% max-drawdown hard latch** that is never silently reset, no martingale/averaging |
| Alerting | Telegram trade notifications (opened/closed/risk events only); the token is read from environment variables and never stored in code |
| Multi-agent design | 8 advisory agents (market data, analysis, strategy, risk, trader, journal, learning, doctor); the risk engine and campaign manager are the only authorities |

## Repository layout

```
production/      the system that runs (agents, execution, risk, alerts, config, 253 tests, docs)
research_lab/    the separate research lab (strategy library, sweeps, studies, reports, 258 tests)
docs/            STRATEGY_SELECTION.md and TESTING_METHODOLOGY.md (start here)
```

* **How it was tested:** [docs/TESTING_METHODOLOGY.md](docs/TESTING_METHODOLOGY.md)
* **Why this strategy was chosen and what was rejected:** [docs/STRATEGY_SELECTION.md](docs/STRATEGY_SELECTION.md)
* Full experiment log: `research_lab/knowledge/TESTED_IDEAS.md`; production change log: `production/PROGRESS.md`,
  `production/docs/DECISION_LOG.md`.

## Headline numbers (honest version)

* 88 strategy families × 7 timeframes = **616 single-strategy backtests**; then **51,116 ordered pairwise combinations**.
* On M1, **0 of 88** families were profitable after costs. On H4, 39 of 64 with trades were profitable, and 17 were
  positive in all three periods.
* The strategy now on DEMO, **SR break-retest confirmed by an EMA-stack pullback position (H4)**, simulated
  $10,000 → $20,355 over 2004–2026 at 1% risk with a 11.5% max drawdown. It had 5 losing years out of 23 and every
  year from 2020 to 2026 was positive.
  **Caveat:** it was picked *after* looking at ~51k combinations, so it is a post-hoc winner. That is exactly why it
  is on a DEMO account for forward testing and not on real money.

## Running it (demo only)

```bash
pip install -r production/requirements.txt
# set your own MT5 DEMO login in production/config/settings.toml (demo_login)
# optional Telegram: set XAU_TG_BOT_TOKEN and XAU_TG_CHAT_ID as environment variables
cd production
python -m pytest -q          # 253 tests
python main.py papertrade    # paper mode
python main.py demotrade     # MT5 DEMO account only (guarded)
```

Market data, databases, logs and account details are not included in this repository.

## Tech

Python 3.14 · pandas · numpy · pyarrow · MetaTrader5 · pytest · TOML config · Windows Task Scheduler · Telegram Bot API
