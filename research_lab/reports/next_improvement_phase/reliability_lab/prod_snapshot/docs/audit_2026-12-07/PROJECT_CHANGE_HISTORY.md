# Project change history (reconstructed from files, backups, PROGRESS.md and logs, 2026-12-07)

**XAUUSD_AI_RESEARCH is NOT a git repository.** `git rev-parse` reports "not a git repository", so there is no branch, HEAD or commit history. This history is rebuilt from three sources:
- file modification times (local time IST = UTC + 5:30);
- the pre-change backups in `backups/`;
- PROGRESS.md and the database logs.

The MyLwcProject main project IS in git. It is covered in its own section below.

## Research project timeline

| When (IST) | Change | Files (mtime) |
|---|---|---|
| 12-05 02:33–05:27 | Base system: config, store, engine, indicators, agents 1-8, strategy libraries 1-2 | xr/*, agents/* (12-05) |
| 12-05 – 12-06 | Videos, methods, playbook, scheduler helpers, strategy library 3, decision_agent | agents/playbook.py 12-05 17:23, strategies/library3.py 12-06 09:38 |
| 12-07 17:55–18:41 | Master directive steps 1-12 | guard.py 18:08, stats.py 18:11, engine.py 18:16, tickcheck.py 18:18, proof_agent.py 18:18, walkforward_agent.py 18:19, scheduler.py 18:19, regime.py 18:23, context.py 18:25, price_action.py 18:27, decision_engine.py 18:30, exits.py 18:31, health_agent.py 18:35, execution/ 18:37, backup.py / status.py / dashboard 18:41 |
| 12-07 18:41 | Full backup `backups/full_20261207_131141` (restore test PASSED) | backups/ |
| 12-07 ~21:30–22:20 | Continuous paper trader: DB tables trader_state / paper_broker, SimBroker snapshot/restore, run_paper loop, paper CLI, Doctor check_paper, task XAU_AI_PaperTrader; `scripts/mt5_readiness.py` | db.py / broker.py 22:16, trader_agent.py, main.py, mt5_readiness.py 22:19 |
| 12-07 22:36 | DemoBroker pinned to `[execution] terminal_path` | demo_broker.py 22:36 |
| 12-07 22:43 | Data feed moved to MT5_Lab terminal (backup `backups/mt5_feed_2026-12-07_before_lab.py`); Doctor check_mt5 targets only that terminal; task XAU_AI_MT5_Lab | mt5_feed.py 22:43, doctor.py 22:43 |
| 12-07 ~22:50 | `[trader] risk_capital_usd = 500`, `TraderAgent.virtual_account` | trader_agent.py 22:52 |
| 12-07 22:58 | **Evidence mode** (backups `backups/risk_2026-12-07_before_evidence_mode.py`, `backups/settings_2026-12-07_before_evidence_mode.toml`) | risk.py 22:58, settings.toml |

## Configuration diff: settings.toml at the 13:11 UTC full backup vs now

```
[risk]      + evidence_mode = true
[execution] demo_login 0 -> <DEMO_LOGIN> ; + terminal_path = '<MT5_TERMINAL_DIR>/terminal64.exe'
[trader]    + risk_capital_usd = 500
```

Sections added earlier the same day (before the 13:11 backup): [guard], [costs_realistic], [proof], [risk], [execution], [trader], [health].

## Database

All additions were additive; nothing was deleted (16 append-only triggers).

- **Tables added on 12-07:** edge_proofs, walkforward_runs, decisions, risk_events, orders, trade_journal, strategy_health, trader_state, paper_broker.
- **Jobs:** 991 total = 956 done + 35 queued. The 35 queued are video jobs waiting for internet. Walk-forward jobs 986-990 first failed at 12:50 UTC ("unknown job kind", a stale scheduler process), were re-queued, and are now done.

## Deleted or renamed files

None found. The audit compared the backups against the current files; every previous file is still present.

## Main project (MyLwcProject, git)

- **Branch:** `review/xauusd-step45-hardening`.
- **HEAD:** `26d915c` "[NO-H4] scalp-A comparison calls on the second bot; research 8p".
- **Recent commits:** 26d915c, e34c8af, 87d6f6a, 7634bf7, 6c176a2.
- **Uncommitted:** modified docs/CLAUDE_HANDOFF.md, docs/OPERATOR_GUIDE.md, docs/RESUME_V7.md, engine/src/local/sqlite_audit_store.py, telegram_commands.py, telegram_notify.py, engine/tests/test_noadx_stream.py, test_telegram_commands.py, scripts/run_demo.py. There are 11 untracked paths, including backups/2026-12-07_remove_noadx_stream/. In total, 9 files changed (+470 / −74).
- **2026-12-07 change:** `scripts/run_demo.py` `NOADX_ENABLED = False`, which removes the [NO ADX/H4] second-bot calls. The runner was restarted at 17:00:40 UTC; cycles at 17:05 and 17:10 were OK.
- **Protected files:**
  - Staged `docs/CLAUDE_HANDOFF.md`: sha256 starts `f13f1fcbfefd`, matching the required f13f1fcb…; intact. The working-tree copy differs (c255bd78…), as it already did at the start of the session.
  - Canonical PDF: `e10d5ec165a0…`; intact.

## Prior reports that are now stale

| Report | Stale statement | Now |
|---|---|---|
| docs/IMPLEMENTATION_REPORT.md, Step 6 | "1 %/3 %/6 %/15 %" enforced | Disabled by evidence mode |
| docs/DEMO_READINESS_REPORT.md, first gate table | "Risk engine final authority (1 %, $5 on $500)" | Superseded; the evidence-mode update section is correct |
| docs/TEST_RESULTS.md | 119 → 130 passed | 133 passed (run during this audit) |
| PROGRESS.md | Some lines call the new account an "XM DEMO" in the operator's wording | It is MetaQuotes-Demo; XM is not installed |
