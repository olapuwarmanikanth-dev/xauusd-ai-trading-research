# Risk and safety audit: XAUUSD AI Research (audit only, 2026-12-07 ~17:30 UTC)

**Audit rules.** Nothing was changed while preparing this report. No order was sent. The checks used read-only file reads, a read-only SQLite connection (`mode=ro`) and read-only MT5 calls. The test suite was run in temporary folders.

## 1. Risk-limit changes found

Sources compared:
- `backups/full_20261207_131141/files.zip` → `config/settings.toml` (13:11 UTC)
- `backups/settings_2026-12-07_before_evidence_mode.toml`
- `backups/risk_2026-12-07_before_evidence_mode.py`
- the current files

| # | Item | Previous | Current | Location | Safe / dangerous | Can it allow uncontrolled trading? |
|---|---|---|---|---|---|---|
| 1 | Evidence mode | did not exist | `evidence_mode = true` | config/settings.toml [risk] line 67 | **Weakens** protection | No uncontrolled lot (fixed 0.01). Yes, **unlimited number of sequential losing trades**: there is no daily, weekly or DD stop |
| 2 | Lot sizing | `lots_for()`: 1 % of min(equity, balance) ÷ stop distance, rounded down; below 0.01 → reject | `approve()`: lot = `spec["volume_min"]` (0.01) whatever the stop | xr/risk.py `RiskEngine.approve` lines 185-188 | Size is bounded (0.01). The risk per trade is not: a $100 stop = $100 per trade (≈20 % of a $500 account) | No (lot fixed) |
| 3 | Daily loss halt (3 %) | enforced in `halted()` | **skipped** when evidence mode is on | xr/risk.py `halted` lines 149-152 | Dangerous for DEMO / real; acceptable for paper | Losses are not capped per day |
| 4 | Weekly loss halt (6 %) | enforced | **skipped** | same | same | same |
| 5 | Max drawdown halt (15 %) | enforced | **skipped** | same | same | same |
| 6 | Loss-streak pause (4 losses → 24 h) | enforced | **skipped** | same | same | same |
| 7 | Total open risk (1 %) | enforced in `approve` | **skipped** (only on the sizing path that is bypassed) | xr/risk.py | Mitigated by max 1 position | No |
| 8 | Per-trade risk % (1 %) | enforced via sizing | **not applied** | xr/risk.py | see 2 | No |
| 9 | Numeric [risk] values | 1.0 / 3 / 6 / 15 / 1 / 1 / 4 / 0.80 / 0.50 / 60 / 50 / 24 | **unchanged** | config/settings.toml lines 55-66 | n/a | n/a |
| 10 | ABSOLUTE caps in code | values listed in xr/risk.py | **unchanged** | xr/risk.py `ABSOLUTE` | Safe | No |
| 11 | Guard on evidence mode | n/a | `RiskConfigError` if LIVE_TRADING is not false | xr/risk.py `__init__` lines 115-117 | Safe | No |
| 12 | `risk_capital_usd` | did not exist | 500 | settings [trader]; agents/trader_agent.py `virtual_account` | Safe, but **dead in evidence mode**: lot is fixed and the DD halts that used it are skipped. Misleading config | No |
| 13 | Max open positions | 1 | 1 (still enforced in evidence mode) | settings + `approve` | Safe | No |
| 14 | Spread / slippage / news / margin / reconcile / disconnect / EMERGENCY_STOP | enforced | still enforced | `halted` / `approve` | Safe | No |
| 15 | DEMO execution | `demo_orders_enabled=false`, `demo_login=0`, no terminal pin | `false`, `demo_login=<DEMO_LOGIN>`, `terminal_path='<MT5_TERMINAL_DIR>/terminal64.exe'` | settings [execution] | Safe (still disabled) | No |
| 16 | Market-data terminal | Program Files MT5 (account <DEMO_LOGIN_2>) | `<MT5_TERMINAL_DIR>` portable (account <DEMO_LOGIN>) | xr/data/mt5_feed.py `TERMINAL` | Safe (read-only calls only) | No |
| 17 | Main project second bot (MyLwcProject) | [NO ADX/H4] stream on | `NOADX_ENABLED = False` | MyLwcProject scripts/run_demo.py | Safe (fewer calls) | No |

**Verdict on the changes.** No change can produce a real-money order or an unbounded lot size. Evidence mode, however, **removes every money-based stop**. Under it the system can keep taking 0.01-lot trades after any amount of loss. That is acceptable for paper. It is NOT acceptable as-is for the broker DEMO and never for real money.

## 2. Safety checks, verified from code and tests

The full suite was run during this audit: `pytest -q tests` → **133 passed in 42.26 s** (133 collected).

| Condition | Result | Evidence |
|---|---|---|
| LIVE_TRADING permanently disabled | PASS | settings [safety] LIVE_TRADING=false, allow_broker_orders=false; `xr/safety.assert_research_only` called in `main.main`; `config.validate` rejects true (test_phase1 `test_config_rejects_live_trading...`, `test_safety_guard_refuses_edited_settings`) |
| REAL account orders blocked | PASS | `execution/demo_broker.DemoBroker.verify`: trade_mode must equal ACCOUNT_TRADE_MODE_DEMO, and login must equal demo_login, before every submit / modify / close (`_guarded`). Test `test_demo_adapter_off_by_default_and_never_on_real_account` |
| DEMO execution disabled until authorized | PASS | `demo_orders_enabled=false`. Also **no runtime code instantiates `DemoBroker`**: grep `DemoBroker(` outside tests = 0. `run_paper` builds only `SimBroker` |
| Order calls only in one module | PASS | test `test_order_calls_exist_only_in_the_demo_adapter`; test_phase1 `test_no_order_code_anywhere_in_the_project` |
| AI cannot bypass RiskEngine | PASS | Local LLM (`xr/local_ai.py`, Ollama qwen2.5:1.5b) is imported only by `agents/extraction_agent.py`. DecisionEngine is pure Python and calls `self.risk.approve` last (`decide`, C10). Doctor cannot modify risk (test `test_doctor_cannot_modify_strategy_code_settings_or_risk`) |
| RiskEngine deterministic | PASS | `RiskLimits` frozen dataclass (test `test_limits_are_frozen_at_run_time`); no randomness or LLM in xr/risk.py |
| Every trade needs a valid SL | PASS | `approve`: `plan_incomplete_no_stop`, `stop_on_wrong_side`; DemoBroker refuses `stop is None`; SimBroker refuses a wrong-side stop |
| SL cannot be widened | PASS | `SimBroker.modify` and `DemoBroker.modify` refuse a stop moved against the position (tests step5 and step11) |
| No martingale / no averaging | PASS | lot fixed at 0.01 (evidence) or rounded down (normal); `max_open_positions=1` checked in both modes |
| No uncontrolled lot sizing | PASS with a gap | RiskEngine bounds the lot. **Gap:** `DemoBroker.submit` does not re-check the lot against the risk limits; it trusts its caller (only `TraderAgent.execute` with the approved lots) |
| Duplicate order prevention | PASS | client id `xr-<mode>-<decision id>`; `orders.client_id UNIQUE`; SimBroker seen-set persisted; DemoBroker `_already_sent` (positions + 7-day deals by comment). Tests: restart / duplicate tests in test_paper_continuous |
| Max exposure | PASS (1 position) | `approve` |
| Daily loss / drawdown protection | **FAIL (disabled)** | evidence mode, see section 1 |
| Emergency stop | PASS | `control/EMERGENCY_STOP` → `halted` + `TraderAgent.emergency_flatten`; test `test_pause_and_emergency_controls` |
| Restart cannot duplicate trades | PASS | test `test_restart_restores_positions_and_never_duplicates`. A real forced restart at 17:13 UTC and 17:29 UTC logged `restored=True` |
| Account switching cannot target REAL | PASS (fail-closed) | DemoBroker checks trade_mode + login every request. **Note:** an unpinned `mt5.initialize()` attaches to Program Files MT5 / <DEMO_LOGIN_2> (verified in this audit). All research code pins a path (`mt5_feed`, `demo_broker`, `mt5_readiness`) |

## 3. Vulnerabilities, ranked

1. **HIGH: no money-based loss limit in evidence mode.** Today this applies to paper only. If DEMO is enabled with evidence_mode=true, losses are unlimited in count; each trade's loss equals its stop distance × 0.01 lot.
2. **MEDIUM: `DemoBroker.initialize(path=...)` does not pass `portable=True`.** If MT5_Lab is closed, the call may start it with the AppData profile and a different or no account. The login check then refuses everything (fail-closed), but DEMO would silently not work.
3. **MEDIUM: the MT5_Lab terminal also knows the old LAB account <DEMO_LOGIN_3>.** At 17:06 UTC it was logged in, with balance 9,910.53 and equity 9,860.58, i.e. open LAB positions. If the terminal reconnects to it, the feed reads the same MetaQuotes-Demo prices (harmless) and DemoBroker refuses (login mismatch).
4. **MEDIUM: DemoBroker has no independent lot cap.** It relies on the caller (defence-in-depth gap).
5. **LOW: `risk_capital_usd = 500` has no effect in evidence mode.** It is misleading configuration.
6. **LOW (process):** during work on 2026-12-07 two live edits briefly broke `main.py` (syntax, ~5 min) and `settings.toml` (TOML escape, ~2 min). Both were fixed, and no job failed (jobs table: 0 failed). Live edits have no staging step.
7. **INFO:** AutoTrading is ON in the main project's terminal (Program Files), as that project needs. It is OFF in MT5_Lab.

## 4. Unsafe cleanup / deletion code

| Code | What it deletes | Assessment |
|---|---|---|
| `agents/doctor.py cleanup()` | only `tmp/*`, `logs/*.log.old`, `data/raw/context/*.htm`, older than the retention period; every deletion is logged in `logs/cleanup.log` | Safe (test_step1_safety) |
| `xr/backup.prune` | only `backups/full_*` folders that contain a MANIFEST, and only after a passing restore test | Safe |
| `agents/doctor.check_db` | old `research_*.sqlite3` backups beyond `keep_backups` | Expected rotation |
| `agents/video_agent.py:121` | a temporary download file | Expected |
| `xr/data/context.py:35` | a failed partial download | Expected |
| `main.py:179/187` | control flag files (pause / stop / emergency) when the operator runs the `paper` command | Expected |

No code deletes data/, database/ or knowledge/ results.
