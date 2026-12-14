# MT5 account readiness (read-only audit, 2026-12-07 ~17:35 UTC)

Tool: `scripts/mt5_readiness.py`. It calls only `initialize`, `terminal_info`, `account_info`, `symbol_info`, `symbol_select`, `symbol_info_tick`, `last_error` and `shutdown`. No password was read or printed.

## Key fact: the new account is NOT an XM account

The account opened on 2026-12-07 (login **<DEMO_LOGIN>**) was created in the **MetaQuotes** terminal at `<MT5_TERMINAL_DIR>` on the **MetaQuotes-Demo** server (company "MetaQuotes Ltd."). The operator's screenshot ("Open an Account: MetaQuotes Ltd.") confirms this.

**XM MT5 Desktop is not installed on this PC.**
- terminal64.exe was found only at `C:\Program Files\MetaTrader 5` and `<MT5_TERMINAL_DIR>`.
- Uninstall registry: only "MetaTrader 5".

**XM status: NOT VERIFIED.**

## Results per terminal

| Check | MT5_Lab (AI agent) | Program Files MT5 (main project) |
|---|---|---|
| XM MT5 Desktop installed / running | FAIL (none) | FAIL (none) |
| Python MetaTrader5 package | PASS 5.0.6231 | PASS 5.0.6231 |
| Terminal build / connected | PASS 6369 / connected | PASS 6380 / connected |
| Account login / server | <DEMO_LOGIN> / MetaQuotes-Demo | <DEMO_LOGIN_2> / MetaQuotes-Demo |
| Broker is XM | **FAIL** (MetaQuotes Ltd.) | **FAIL** (MetaQuotes Ltd.) |
| Account is DEMO (terminal trade_mode) | **PASS: DEMO** | **PASS: DEMO** |
| Currency / balance / equity / leverage | USD / 100,000.00 / 100,000.00 / 1:100 | USD / 500.00 / 500.00 / 1:100 |
| AutoTrading switch | OFF | ON (used by the main project's runner) |
| XAUUSD available / trade_mode | PASS / 4 (full) | PASS / 4 |
| Bid / ask at check | 3750.15 / 3750.30 (spread $0.15) | 3749.92 / 3750.07 ($0.15) |
| Live data updating | PASS (tick changed within 5 s) | PASS |

## XAUUSD specification (identical on both terminals)

| Field | Value |
|---|---|
| digits | 2 |
| point | 0.01 |
| contract size | 100 |
| volume min | 0.01 |
| volume max | 100 |
| volume step | 0.01 |
| tick size / value | 0.01 / 1.0 |
| stops level | 0 |
| freeze level | 0 |
| trade mode | 4 |
| swap long / short | −12.6 / −4.6 (points) |
| triple swap day | Wednesday |
| spread | 15 points, floating |

## Which account would the Python application use?

| Code path | Terminal | Account at audit time |
|---|---|---|
| `xr/data/mt5_feed.py` (bar feed, paper trader, scheduler) | `TERMINAL` = `<MT5_TERMINAL_DIR>\terminal64.exe` (env `XR_MT5_TERMINAL` overrides), `portable=True` | <DEMO_LOGIN> |
| `execution/demo_broker.py` (not instantiated anywhere at run time) | `[execution] terminal_path` = MT5_Lab; `demo_login = <DEMO_LOGIN>` | <DEMO_LOGIN>; refuses any other login |
| Any **unpinned** `mt5.initialize()` | verified in this audit: attaches to **Program Files MT5 / <DEMO_LOGIN_2>** | none in the research code (grep) |
| Main project runner | pinned through `TRADING_ENGINE_MT5_TERMINAL_PATH` = Program Files MT5 | <DEMO_LOGIN_2> |

## Is the account selection ambiguous?

Partly:
- The MT5_Lab terminal stores at least two accounts: the old LAB demo <DEMO_LOGIN_3>, which was logged in at 17:06 UTC with open positions, and <DEMO_LOGIN>. The saved account list (accounts.dat) is encrypted and was not read.
- If the terminal ever reconnects to <DEMO_LOGIN_3>:
  - the price feed is unaffected (same server);
  - DemoBroker would refuse orders because the login differs (fail-closed).
- `DemoBroker` does not pass `portable=True` when it starts a closed terminal. See RISK_AND_SAFETY_AUDIT.md.

## What is missing for XM

1. Install the XM MT5 desktop terminal in its own folder.
2. Log in to the XM DEMO account in that terminal.
3. Point `[execution] terminal_path` and `XR_MT5_TERMINAL` at it.
4. Re-run the script with `--expect-broker XM`.

Alternatively, decide to keep the MetaQuotes-Demo account <DEMO_LOGIN> and stop calling it "XM".

XM may name gold differently (e.g. `GOLD`), and its contract specification must then be re-read. The broker spec file `data/context/broker_spec.json` is MetaQuotes-specific.
