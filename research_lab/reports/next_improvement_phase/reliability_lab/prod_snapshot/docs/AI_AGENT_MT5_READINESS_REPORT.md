# AI agent MT5 terminal readiness (MT5_Lab, MetaQuotes-Demo <DEMO_LOGIN>) - read-only

Checked 2026-12-07T17:14:50+00:00 on terminal `<MT5_TERMINAL_DIR>\terminal64.exe`. No order / position / history function was called;
DEMO execution stays DISABLED; LIVE_TRADING = false; no password was read or stored.

| Check | Result | Detail |
|---|---|---|
| MetaQuotes MT5 Desktop installed | n/a (name-based search; this portable copy lives in C:maniMT5_Lab and IS running) | installed terminals: ['C:\\Program Files\\MetaTrader 5\\terminal64.exe'] |
| MetaQuotes MT5 Desktop running | n/a (see above) | running: ['C:\\Program Files\\MetaTrader 5\\terminal64.exe', '<MT5_TERMINAL_DIR>\\terminal64.exe'] |
| Python MetaTrader5 package | PASS | version 5.0.6231 |
| Python -> terminal connection | PASS | MetaTrader 5 build 6369 |
| terminal connected to broker server | PASS | connected=True |
| terminal AutoTrading switch OFF (extra safety) | PASS | trade_allowed=False (informational: orders are disabled in code anyway) |
| account logged in | PASS | login <DEMO_LOGIN>, server MetaQuotes-Demo, company MetaQuotes Ltd. |
| broker is MetaQuotes | PASS | company 'MetaQuotes Ltd.' |
| account is DEMO (trade_mode from terminal) | PASS | DEMO |
| account details readable | PASS | currency USD, balance 100000.0, equity 100000.0, leverage 1:100 |
| XAUUSD symbol available | PASS | Gold vs US Dollar |
| XAUUSD trade_mode allows trading (4 = full) | PASS | trade_mode 4 |
| bid / ask valid | PASS | bid 3761.67 ask 3761.82 spread $0.15 |
| live market data updating | PASS | last tick age ~-7197 s (server-time offset ignored); ticks changed: True |

## XAUUSD specification (as reported by the terminal)

| Field | Value |
|---|---|
| digits | 2 |
| point | 0.01 |
| trade_contract_size | 100.0 |
| volume_min | 0.01 |
| volume_max | 100.0 |
| volume_step | 0.01 |
| trade_tick_size | 0.01 |
| trade_tick_value | 1.0 |
| trade_stops_level | 0 |
| trade_freeze_level | 0 |
| trade_mode | 4 |
| swap_long | -12.6 |
| swap_short | -4.6 |
| swap_mode | 1 |
| swap_rollover3days | 3 |
| currency_profit | USD |
| spread | 15 |
| spread_float | True |
