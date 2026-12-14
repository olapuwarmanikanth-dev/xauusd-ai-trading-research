# Final autonomous system status

**Checked at:** 2026-12-07 18:43 UTC.

## Running processes

| Process | PID | Started (IST) | Notes |
|---|---|---|---|
| `pythonw main.py papertrade` | 14500 | 2026-12-08 00:10:47 | Paper trader with the parity code. `restored=True`, open=1. Heartbeat 18:42:06 UTC, feed ok, `health_alerts=[]`. |
| `pythonw main.py scheduler run` | 14104 | 2026-12-08 00:06:04 | One instance only. The Doctor restarted it after the code-reload stop. `scheduler_state=running`. |
| `<MT5_TERMINAL_DIR>\terminal64.exe` | 8256 | – | AI-agent data terminal (account <DEMO_LOGIN>), read-only feed. |
| `C:\Program Files\MetaTrader 5\terminal64.exe` | 5104 | – | Main project terminal. **Not touched.** |

## Windows tasks

| Task | State | Last run | Result |
|---|---|---|---|
| XAU_AI_PaperTrader | Running | 2026-12-08 00:10 IST | Running |
| XAU_AI_Doctor (every 30 min) | Ready | 2026-12-08 00:06 IST | 0 |
| XAU_AI_Research_Scheduler | Ready (process started by the Doctor) | – | 0 |
| XAU_AI_MT5_Lab | Ready | never run by the task | The terminal is already running. The Doctor `check_mt5` starts it if needed. |

## Research jobs

- 975 done, 17 queued (video jobs waiting for internet), **0 failed**.
- No duplicate queued jobs. One scheduler process.

## Paper positions and evidence

| client_id | Strategy | Side / lots | Entry | SL | TP | Expiry | Evidence |
|---|---|---|---|---|---|---|---|
| xr-paper-7 | asian_range_breakout H4 (UNPROVEN) | SELL 0.01 | 3750.81 | 3858.37 | 3327.44 | none (opened before R1) | excluded (opened before the parity model) |

- **Valid paper evidence trades:** 0.
- Counting starts with the first trade opened under `exec_model = backtest_parity_v1`, which is everything opened after 2026-12-07 18:40:48 UTC.

## Reliability checklist (Part 4)

| Item | Status | Evidence |
|---|---|---|
| Continuous loop, decision once per M15 bar | OK | test_paper_continuous loop tests; live log |
| Windows logon task, single instance | OK | task XAU_AI_PaperTrader (IgnoreNew); msvcrt lock test |
| Heartbeat and health every M15 cycle | OK | `trader_state.heartbeat_utc` / `health_utc`; tests |
| Restart recovery and DB persistence | OK | Real restarts at 18:02, 18:19 and 18:40 UTC, all `restored=True`; tests |
| Duplicate entry | OK | client-id UNIQUE; duplicate decision; **NEW** duplicate-signal guard (one trade per strategy bar) |
| Duplicate exit | OK | Position removed on close; tests for SL/TP/EXPIRE |
| Pause / resume / stop / emergency | OK | control files; tests |
| Missing or stale data | OK | Gap with an open position blocks entries; data-freshness alert; C8 bar age; **NEW** C0 invalid-data guard (0 false positives on 300 historical samples or on live data) |
| Corrupt snapshot | OK | Fail-closed, raw text kept, operator resolve; tests |
| Unreconciled position | OK | `not_reconciled_after_start` blocks entries; test |
| Research scheduler recovery | OK | The Doctor restarted it after code reloads (17:36 and 18:36 UTC) |
| Daily self-review | OK | `review(record=True)` once per UTC day; it now includes evidence statistics |
| Strategy health | OK | Re-evaluated when a trade closes. Quarantine only through HealthAgent Q1–Q4. |
| Notifications | NEW (local) | `logs/notifications.jsonl`: opened, closed, health_alert, emergency_flatten, snapshot_corrupt. No remote channel. |

## Risk and account safety (Part 6), all unchanged and tested

- `evidence_mode` applies only to PAPER. A demo RiskEngine always uses the 1 % / 3 % / 6 % / 15 % / streak profile.
- `demo_orders_enabled=false`. `DemoBroker` is never instantiated at runtime. Its lot cap is 0.10.
- `DemoBroker` refuses:
  - REAL accounts;
  - logins other than <DEMO_LOGIN>;
  - an unpinned terminal;
  - an order without a stop;
  - stop widening.
- `max_open_positions=1`: no averaging or martingale.
- RiskEngine `RiskLimits` are frozen. The only local AI (Ollama) is used by the extraction agent and cannot reach the risk settings.

## Process note (honest)

During this phase, `agents/trader_agent.py` was syntactically broken on disk for about 1 minute: a newline literal was written by an edit script. It was fixed before any process loaded it. The running paper trader had the previous code in memory, and the scheduler does not import that module. No cycle error was logged.

## Is continuous PAPER operation safe?

**Yes, for PAPER:**
- no broker orders can be sent;
- every failure mode tested blocks entries (fails closed);
- exits now reproduce the validated backtest fills.

**It is not ready for DEMO:**
- no strategy is proven (`proven=[]`);
- no DEMO runner exists;
- DEMO stays disabled by policy.
