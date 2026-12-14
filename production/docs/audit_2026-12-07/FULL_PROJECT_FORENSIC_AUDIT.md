# Full project forensic audit: autonomous XAUUSD AI trader (2026-12-07, 17:30–17:45 UTC)

Scope: `<HOME>/XAUUSD_AI_RESEARCH`, plus the touch points with the main project `MyLwcProject`.

This was an audit only. No existing file was modified; only the five files in this folder were created. The database was opened read-only. MT5 was used read-only, and no order was sent. One full test run was made.

Companion reports in this folder:
- RISK_AND_SAFETY_AUDIT.md
- XM_MT5_ACCOUNT_READINESS.md
- PROJECT_CHANGE_HISTORY.md
- MISSING_FEATURES_AND_NEXT_STEPS.md

## Part 1: Current state

### Architecture

| Folder | Role | Modules |
|---|---|---|
| `xr/` | Core: config, safety, UTC store, data feed, engine, indicators, stats, guard, risk, broker simulator, regime, price action, exits, backup, status, local AI | 26 (incl. xr/data) |
| `agents/` | Video, extraction, development, backtest, optimisation, validation, decision, analyst, methods, skills, doctor, scheduler, regime lab (13), proof (14), walk-forward (15), decision engine (16), health (17), trader (18), playbook, manage study | 22 |
| `execution/` | `demo_broker.py`: the only module with order calls; disabled | 2 |
| `strategies/` | library, library2, library3 | 4 |
| `dashboard/` | Streamlit app (port 8502; not running) | 1 |
| `scripts/` | Data reports, imports, Heikin-Ashi research, `mt5_readiness.py` | 9 |

- **Size:** 64 Python modules inspected, 9,061 lines.
- **Tests:** 17 test files, 133 tests collected.
- **Data:** `data/historical` holds 138 parquet files (M1–D1, 2004–2026). Other data folders: macro, context, processed, raw, videos.
- **Other:** `database/research.sqlite3` (277 MB) and `knowledge/` (JSON results).

### Environment
- Python 3.14.8.
- Packages: MetaTrader5 5.0.6231, numpy 2.5.3, pandas 3.0.6, pyarrow 26.0.0, pytest 9.1.1, requests 2.34.2, streamlit 1.66.0, yt-dlp 2026.11.23. No scipy or sklearn (statistics are numpy-only).
- Ollama runs locally with qwen2.5:1.5b. It is optional: `[ai] enabled=true`, and only the extraction agent uses it.
- **No paid AI API and no Claude dependency in the code** (grep finds no anthropic or claude imports).

### Configuration
- Single file: `config/settings.toml`, 20 sections. No secrets in config/ or control/ (grep for token / password / api_key: none).
- Environment variables read: `XR_MT5_TERMINAL` (optional; not set).
- **Safety values:**
  - LIVE_TRADING=false, allow_broker_orders=false.
  - demo_orders_enabled=false, demo_login=<DEMO_LOGIN>, terminal_path=MT5_Lab.
  - evidence_mode=true; risk_capital_usd=500.

### Git
- The research project is **not a git repository** (no branch, HEAD or commit history).
- The main project is on `review/xauusd-step45-hardening` at 26d915c, with 9 modified and 11 untracked paths. See PROJECT_CHANGE_HISTORY.md.

### Running processes (audit time)

| PID | Process | RAM |
|---|---|---|
| 15792 | pythonw main.py papertrade (research) | 152 MB |
| 8256 | MT5_Lab terminal (portable) | 207 MB |
| 5104 | Program Files MT5 (main project) | 119 MB |
| 16116 / 10048 | run_demo.py (main project) | 276 MB |
| 5228 / 14468 | main project Streamlit dashboard | 158 MB |
| 11688 / 11064 | runner_watchdog | small |
| — | ollama | idle |

- **The research scheduler was NOT running.** The meta table says `scheduler_state = stopped`. The last scheduler log (17:06 UTC) reads "code reload: graceful stop after the current job; restart on the next check".
- RAM: 7.9 GB total, 1.6 GB free. CPU load: 34 %.

### Windows tasks

| Task | Trigger | State | Last result |
|---|---|---|---|
| XAU_AI_Research_Scheduler | logon | Ready | 0 |
| XAU_AI_Doctor | every 30 min | Ready | last 22:36 IST, result 0 |
| XAU_AI_PaperTrader | logon | Running | — |
| XAU_AI_MT5_Lab | logon | Ready | never run yet (registered after logon) |
| XAU ADX-H4 Compare 2026-12-01 | one-off (main project) | — | result 1 |

Startup folder: `Ollama.lnk` and `Trading Autostart.lnk` (`<LOCAL_DIR>/autostart\start_all.ps1`, which starts the main project's terminal, runner and dashboard).

### Errors, warnings, disabled features
- agent_logs ERROR in the last 48 h: 10, all the 12:50 UTC "unknown job kind walkforward" (stale process; those jobs later completed).
- `logs/papertrade.log`: 0 errors.
- Doctor (17:06 UTC): all checks ok, except `manual_events.csv` UNAVAILABLE.
- 35 video jobs are queued, waiting for internet.
- Disabled: DEMO orders; the [NO ADX/H4] stream in the main project.

### Comparison with earlier reports
Several statements are now stale; the list is in PROJECT_CHANGE_HISTORY.md. The most important: the risk limits described as active in IMPLEMENTATION_REPORT / DEMO_READINESS are now bypassed by evidence mode.

## Part 2: Recent changes

The full table, with previous value, current value, location, safety and whether it allows uncontrolled trading, is in **RISK_AND_SAFETY_AUDIT.md section 1**.

- **Evidence mode** (`[risk] evidence_mode = true`, xr/risk.py):
  - lot is always 0.01;
  - per-trade %, total-risk %, daily 3 %, weekly 6 %, max DD 15 % and the 4-loss / 24 h pause are **not applied**;
  - 1 position, stops, spread $0.80, slippage $0.50, news 60 min, margin, reconcile and EMERGENCY_STOP **remain**.
- **Unchanged:** ABSOLUTE caps and all numeric [risk] values.
- **Account and execution:** demo_login 0 → <DEMO_LOGIN>; terminal_path added; data feed Program Files MT5 → MT5_Lab.
- **New, but dead under evidence mode:** `risk_capital_usd=500`.
- **Strategy enable / disable:** no strategy was enabled or disabled in the research project. In the main project, the [NO ADX/H4] stream was turned off.
- **Symbol:** XAUUSD only; unchanged.

## Part 3: MT5 account

See XM_MT5_ACCOUNT_READINESS.md.

- **XM is NOT installed → XM status NOT VERIFIED.**
- **The application uses MetaQuotes-Demo <DEMO_LOGIN>:**
  - MT5_Lab terminal, DEMO verified from trade_mode, AutoTrading OFF;
  - balance 100,000;
  - XAUUSD spec read and live prices updating.
- **Ambiguity:** the MT5_Lab terminal also holds the old account <DEMO_LOGIN_3>, and an unpinned `initialize()` attaches to the main project's <DEMO_LOGIN_2>. All research code pins the path.

## Part 4: Safety

Verified from code and tests: see RISK_AND_SAFETY_AUDIT.md section 2.
- **FAIL:** daily loss and drawdown protection (disabled by evidence mode).
- **PASS:** every other condition. Gaps: DemoBroker has no independent lot cap and does not pass `portable=True`.

## Part 5: Capabilities

Status vocabulary as requested. "Tested" means a test in `tests/` exercises it, or it was observed live during this audit.

| # | Feature | Status | Evidence |
|---|---|---|---|
| 1 | Live XAUUSD data | COMPLETE AND TESTED | mt5_feed read live in this audit; paper heartbeat feed=ok |
| 2 | MTF M1–D1 | PARTIALLY IMPLEMENTED | DecisionEngine reads D1/H4/H1/M15 only; M5 unused; M1 only for paper fills |
| 3 | Regime detection | COMPLETE AND TESTED | xr/regime.py, test_step7 (4) |
| 4 | Trend / market structure | COMPLETE AND TESTED | playbook structure / BOS, price_action MSS; test_step9_price_action |
| 5 | SMC / ICT / liquidity | PARTIALLY IMPLEMENTED | sweeps, inducement, dealing range, liquidity in price_action (causality-tested); no proven edge; order blocks only in strategy library / extraction |
| 6 | Support / resistance | IMPLEMENTED BUT NOT TESTED | playbook zones, `sr_strength`; no dedicated test |
| 7 | Price action / candles | COMPLETE AND TESTED | rejection, exhaustion, displacement, absorption; test_step9_price_action |
| 8 | FVG / order blocks | PARTIALLY IMPLEMENTED | FVG yes (price_action, playbook); order blocks not in the decision path |
| 9 | PDH/PDL, weekly high/low | IMPLEMENTED BUT NOT TESTED | agents/playbook.py (PDH/PDL, PWH/PWL); test covers level_stats only |
| 10 | Indicators / divergence | COMPLETE AND TESTED | xr/indicators.py used across the tested engine; RSI divergence `momentum_fade_*` |
| 11 | News / calendar | PARTIALLY IMPLEMENTED | FOMC / NFP auto (test_step8); CPI and speeches need the missing manual CSV |
| 12 | DXY / US10Y | PARTIALLY IMPLEMENTED | context.py synthetic DXY, FRED DGS10 / DFII10, intermarket study; not used in decide() |
| 13 | Silver / intermarket | PARTIALLY IMPLEMENTED | XAGUSD correlation study only |
| 14 | Bull / bear / neutral scenarios | IMPLEMENTED BUT NOT TESTED | playbook "7 scenarios" feeds the decision evidence; no direct test |
| 15 | BUY / SELL / WAIT engine | COMPLETE AND TESTED | decision_engine.py, test_step9_decision (4); 5 live WAIT decisions recorded |
| 16 | Confidence calibration | PARTIALLY IMPLEMENTED | per-regime win rate (`calibrated`), Brier in `review()`; no live outcomes yet |
| 17 | Entry / SL / TP / sizing | COMPLETE AND TESTED | risk.approve (normal + evidence), tests step6 / step11 |
| 18 | Conflict detection | COMPLETE AND TESTED | C1–C10, test_step9_decision |
| 19 | Monitoring / management | PARTIALLY IMPLEMENTED | broker SL/TP, validated `invalidation` exit only; no live trade has been managed yet |
| 20 | Paper trading | COMPLETE AND TESTED | SimBroker + TraderAgent, 20 tests; running; **0 trades so far** |
| 21 | Continuous operation | COMPLETE AND TESTED | logon task, heartbeat, lock, crash loop; real restarts observed |
| 22 | Persistent journal | COMPLETE AND TESTED | trade_journal (append-only), tests; 0 live rows |
| 23 | Restart recovery | COMPLETE AND TESTED | test_paper_continuous; real `restored=True` at 17:13 and 17:29 UTC |
| 24 | Strategy performance monitoring | PARTIALLY IMPLEMENTED | health_agent exists and is tested, but `update_health` is **never called** by the loop; no baselines |
| 25 | Decay detection / quarantine | PARTIALLY IMPLEMENTED | same: tested in isolation, not wired live |
| 26 | Controlled learning / feedback | PARTIALLY IMPLEMENTED | review() proposes only after 50 trades; not scheduled |
| 27 | Dashboard / notifications | PARTIALLY IMPLEMENTED | dashboard tab exists, not running; no notifications in this project |
| 28 | Doctor / health monitoring | COMPLETE AND TESTED | doctor.py, tests in phase2_8 / step1; task every 30 min |

Tally: 13 COMPLETE AND TESTED, 3 IMPLEMENTED BUT NOT TESTED, 12 PARTIALLY IMPLEMENTED, 0 NOT IMPLEMENTED, 0 DISABLED.

## Part 6: Backtesting and statistics

All counts are from the database, opened read-only.

| Item | Value |
|---|---|
| backtest_runs | 9,121 |
| trades | 426,886 |
| optimization_trials | 4,720 |
| validations | 3,003 |
| strategies / versions | 146 / 146 |
| failed_strategies | 273 |
| walkforward_runs | 35 |
| edge_proofs | 20 |
| decisions | 5 |
| orders / trade_journal / risk_events / strategy_health | 0 / 0 / 0 / 0 |
| PRAGMA integrity_check | ok |
| Parquet files | 138 (6 TFs × 2004–2026) |

| Check | Status | Evidence |
|---|---|---|
| Optimisation / validation separation | Yes | splits train 2014–22 / val 2022–24 / oos 2024–26 / forward 2026+ |
| OOS lock | Yes | `xr/guard.assert_fit_range` (locked oos + forward), test_step1 |
| Nested walk-forward | Done for the top 5 | no stable edge; FINAL_OOS views used: dual_thrust 0 trades, ema_stack 0.338 R, triangle 0.018, rsi_rev 0.243, bos_choch 0.015 |
| Look-ahead checks | Yes | causal past_rank, confirmed swings, as-of store; tests |
| Selection / multiple testing | Yes | DSR with n_trials = 4,300 |
| DSR | Fail | every candidate's DSR ≪ 0.95 (best 0.07) |
| PBO | 0.429 | 70 combinations |
| Monte Carlo / bootstrap | Yes | `xr/stats.bootstrap_ci`, validation_agent |
| Random-entry benchmark | Completed | 100 runs; the regime-lab run finished, knowledge/regime_lab.json written 12:23 UTC. Top 3 (atr_breakout, ema_pullback, ema_stack_pullback H4) beat random entry with p = 0.00 (e.g. 0.50 R vs random p95 0.22 R) but fail DSR |
| Spread / slippage stress | Yes | `spread_mult` in validation / proof agents |
| Tick accuracy | Yes, last ~12 months only | `xr/tickcheck.py` |
| Same-candle ambiguity | Yes | conservative default, optimistic bound, `ambiguous` flag in xr/engine.py |

**Has any strategy passed all validation?** **No.**
- `knowledge/edge_proof.json` reports `proven: []`.
- All 20 candidates stopped at gate 1 (`base_validation`); edge_proofs passed = 0 for all 20.
- No unproven strategy is eligible outside paper mode.

## Part 7: Paper trading and DEMO readiness

| Question | Answer |
|---|---|
| Paper trader running? | Yes (pid 15792; heartbeat every minute; feed ok) |
| Starts after login? | Yes (task XAU_AI_PaperTrader, logon trigger) |
| Positions persisted? | Yes (SQLite `paper_broker`, `trader_state`, `orders`) |
| Restored after restart? | Yes (tests + 2 real restarts) |
| Reconcile against MT5? | **No.** The paper loop reconciles against its own SimBroker. MT5 reconcile exists only in DemoBroker, which no runner uses |
| Duplicate protection? | Yes |
| Pauses safely after a crash? | Uncertain state blocks entries until `paper resolve`; 20 errors in a row → exit → Doctor restarts |
| New account identified? | <DEMO_LOGIN> (MetaQuotes-Demo, not XM) is the configured demo_login and the feed source |
| Still using the previous account? | Feed: no (moved to MT5_Lab). The main project still uses <DEMO_LOGIN_2> (intended) |
| DEMO execution | **Disabled** |
| Can any code path submit a broker order? | Only `execution/demo_broker.py`. It is never instantiated at run time, and it is gated by the flag, the login and trade_mode |

## Part 8: Reliability
- **Scheduler:** stopped at audit time (graceful code-reload stop; Doctor restart pending). Queue: 0 failed, 35 waiting for internet.
- **Crash recovery:** paper loop yes; scheduler recover() re-queues interrupted jobs.
- **Database:** integrity ok; WAL; 16 append-only triggers. Backups:
  - 3 daily DB backups (database/backups);
  - 1 full backup with a passing restore test (backups/full_20261207_131141).
- **Logs:** papertrade.log is clean. agent_logs has 19,355 rows.
- **Resources:** 1.6 GB RAM free with two MT5 terminals, the main runner, a Streamlit app, the paper trader and Ollama.
  - Workable on 8 GB, but tight when the scheduler runs heavy research jobs (`min_free_ram_mb = 700` guard).
- **Conflicts:** two MT5 terminals are safe, because each client pins its path. The scheduler uses a msvcrt lock, as does the paper trader. Heavy research jobs plus the paper loop on 8 GB can slow each other down.
- **Deletion code:** limited to app-owned files (see RISK_AND_SAFETY_AUDIT.md section 4).

## Part 9: Gap analysis
- **Genuinely finished:**
  - the research pipeline (data, backtest, validation, proof);
  - safety gating of orders;
  - continuous paper operation with persistence and restart recovery;
  - the regime and price-action rule library;
  - the deterministic decision engine and the Doctor.
- **Partial:**
  - live health / decay;
  - learning loop;
  - intermarket and news in decisions;
  - notifications;
  - DEMO runner;
  - M5 in the analysis.
- **Missing:** a proven edge; a DEMO execution loop; XM installation.
- **Unsafe:** evidence mode disables all money-based loss limits. This is acceptable for paper only.
- **Not tested live:** a real paper trade has never occurred, and the live signal path is unverified.
- **External dependencies:** CPI / speech calendar (operator CSV); XM terminal; internet for videos and FRED.
- **What prevents unattended DEMO:** see MISSING_FEATURES_AND_NEXT_STEPS.md.

## Completion percentage: how it was calculated

**Capability score:** COMPLETE AND TESTED counts 1; IMPLEMENTED BUT NOT TESTED and PARTIALLY IMPLEMENTED count 0.5 each; the other statuses count 0.

(13 × 1 + 3 × 0.5 + 12 × 0.5) / 28 = 20.5 / 28 = **73 %** of the listed capabilities.

**This is not "73 % of a profitable trader".** The objective needs a statistically proven edge, and that is **0 of 20**. On the objective level the system is **not achieved**: it is a working, safe research and paper platform without an edge.
