# XM MT5 DEMO readiness report (read-only), 2026-12-07 16:49 UTC

**Overall: FAIL. XM MT5 Desktop is not installed on this computer.**

Logging in to XM through Chrome (the web terminal or the members area) cannot be used from Python. The Python
MetaTrader5 package only talks to an installed MT5 **desktop** terminal.

DEMO execution stays DISABLED and LIVE_TRADING = false. No order was placed, modified or closed. No password was read or stored.

## Results: XM

| # | Check | Result | Detail |
|---|---|---|---|
| 1 | XM MT5 Desktop installed | FAIL | Only `C:\Program Files\MetaTrader 5` (MetaQuotes) and `<MT5_TERMINAL_DIR>` (portable lab copy) exist |
| 2 | XM MT5 Desktop running | FAIL | Only the MetaQuotes terminal is running (used by the production bots, account <DEMO_LOGIN_2>) |
| 3 | Python MetaTrader5 package | PASS | version 5.0.6231 |
| 4 | Connect via Python | NOT RUN | needs item 1 |
| 5 | Account is DEMO (trade_mode) | NOT RUN | needs item 1 |
| 6 | Login ID / server (no password) | NOT RUN | needs item 1 |
| 7 | XAUUSD spec (bid/ask, spread, digits/point, contract, lots, stop/freeze level, trade mode) | NOT RUN | needs item 1 |
| 8 | Live data updating | NOT RUN | needs item 1 |

## The checking tool itself was proven on the existing MetaQuotes DEMO terminal (read-only)

| Check | Result | Detail |
|---|---|---|
| Python → terminal connection | PASS | MT5 build 6380 |
| Terminal connected to the broker | PASS | |
| Account logged in | PASS | login <DEMO_LOGIN_2>, server MetaQuotes-Demo |
| Account is DEMO (trade_mode from the terminal) | PASS | DEMO |
| Account details | PASS | USD, balance 500.0, leverage 1:100 |
| XAUUSD available | PASS | trade_mode 4 |
| XAUUSD spec | PASS | digits 2, point 0.01, contract 100, min lot 0.01, step 0.01, tick value 1.0, stops level 0 |
| Bid / ask | PASS | 3758.96 / 3759.11 (spread $0.15) |
| Live data updating | PASS | ticks changed within 5 s |
| AutoTrading switch | informational | ON in that terminal (the production bots need it). The research project sends no orders anyway |

## What is missing (operator steps)

1. Download the **XM MT5 desktop terminal** from XM's site and install it to its own folder (default `C:\Program Files\XM Global MT5`). Do **not** log the existing MetaQuotes terminal into XM, because the production bots run there.
2. In the XM terminal, use File → Login to Trade Account with the **XM DEMO** login. Tick "save password" inside the terminal only. The password never goes into this project.
3. Leave the XM terminal's AutoTrading button **OFF** for now.
4. Then run: `python scripts/mt5_readiness.py --report docs/XM_MT5_READINESS_REPORT.md`. It finds the XM terminal and repeats every check read-only.
5. Note: XM may name gold differently (e.g. `GOLD` instead of `XAUUSD`). The script reports alternatives if XAUUSD is missing. In that case the adapter must be told the symbol before any DEMO step.
