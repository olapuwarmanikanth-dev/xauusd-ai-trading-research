# Operator decision log (consolidated 2026-12-10; append new decisions, never rewrite old ones)

Purpose: so the operator never has to repeat a decision. "Approval" means an explicit operator statement naming the action.
Research approvals NEVER extend to production.

| Date | Decision | Scope | Status |
|---|---|---|---|
| 2026-12-09 | $10,000 virtual capital at 1 % risk | **Research Scenario B only** (clarified 2026-12-10) | Active for research; never production |
| 2026-12-10 | The 12-09 production $10k settings and `control/PAPER_REBASE.json` were unauthorised → neutralise and reverse | Production | DONE: rebase archived (sha ba0de930), Config A applied |
| 2026-12-10 | Configuration A / WAIT: `risk_capital_usd = 500`, evidence mode, no `paper_balance`, no `paper_universe`, `allow_unproven_in_paper = false`, no ROBUST4 allowlist, risk limits unchanged, Doctor auto-repair opt-in | Production | DONE: one controlled restart, pid 13672 (2026-12-10 00:36:44 local). **The authorization for this single restart is used up.** |
| 2026-12-10 | xr-paper-7 (legacy SELL 0.01 @ 3750.81, SL 3858.37, TP 3327.44): keep it, keep its management, no retroactive expiry, no change, no close | Production | Active |
| 2026-12-10 | No unproven strategy may open a new paper entry; `proven = []` → WAIT | Production | Active |
| 2026-12-10 | ROBUST4, E6, PAIR and every other unproven candidate are research-only | Both | Active. ROBUST4 tie-break result: FRAGILE |
| 2026-12-10 | Doctor full-read / CRC / loud-fallback fix | Research only; promotion needs the operator's review and separate approval | Research DONE; PROMOTED 2026-12-10 (operator approval) |
| 2026-12-10 | Alert first-run fix + event coverage | Research only; promotion needs separate approval | Research DONE (plus the locked-append fix); PROMOTED 2026-12-10 |
| 2026-12-10 | Telegram / any external delivery test | Ask first; credentials only from the operator | NOT authorised; alerts NOT VERIFIED |
| 2026-12-10 | Shadow forward must read isolated immutable snapshots; stale or incomplete → WAIT | Research (NEXT) | DONE |
| 2026-12-10 | Half-risk "opposing pattern" idea | Research | REJECTED by its pre-registered test |
| Standing | No LIVE, no DEMO execution, no broker orders, no account switch, no martingale or averaging, never widen a stop, never weaken risk, never round lots up, never silently reset the max-DD latch, no deleting history, no paid API, no fabricated data, no profitability claim without evidence | Both | Permanent |
| Standing | Telugu explanations; code and reports in English; append to PROGRESS.md after each step; no subagents unless asked | Working style | Permanent |
| 2026-12-10 | Promote alert fix + Doctor integrity fix, ONE restart | Production | DONE (pid 14896) -> incident D1 |
| 2026-12-10 | Recovery: D1/D2 fix + exact paper_broker restore from backup + one start | Production | DONE: pid 2072, open=1, WAIT |
| 2026-12-10 | Boot auto-start: plan only, no change | Production docs | Plan written (BOOT_AUTOSTART_PLAN.md) |
| 2026-12-10 | Page-CRC rewrite of old year files (2004-2025) | Production data | DONE: 132 files, identical data, 0 failed |
| 2026-12-10 | Telegram: steps only; the operator sets the token and runs the test personally | Production | Operator then asked Claude to use the pasted token (demo bot, risk accepted). 1 test sent: API OK (configured True, sent True); phone receipt pending |
| 2026-12-10 | Shadow snapshot retention = keep all, report disk use | Research | DONE |
| 2026-12-10 | MT5 Startup shortcut | Production machine | NOT created (redundant: XAU_AI_MT5_Lab logon task) |

Open decisions (operator):
1. (done) alert fix promoted.
2. (done) Doctor fix promoted.
3. (done) CRC rewrite.
4. Telegram: API delivery OK; waiting for the operator's phone confirmation. Recommended later: /revoke the token (it is in the chat transcript) and set the new one.
5. (done) retention = keep all.
6. Start the trader at boot instead of at logon (see `OPERATIONS_REQUIREMENTS.md`)?
| 2026-12-10 | DEMO trading on MT5 demo <DEMO_LOGIN> (operator explicit: "live ga demo account lo trade thiskovali + telegram"); strategy ema_stack_pullback H4 ONLY (DEMO allowlist, UNPROVEN - not a proof); $10k virtual cap @ 1 %; Telegram with the DEMO start; one restart | Production | Code promoted (backups/2026-12-10_demo_execution); start + verification below |
| 2026-12-10 | DEMO trader must not write the shared bar store (WinError 32 at first start) | Production | DONE: reads paper feed only; 222 tests passed; running pid 15068, waiting for operator to enable MT5_Lab Algo Trading |
| 2026-12-11 | C11 D1 trend gate for DEMO (and paper) entries | Production | DONE: promoted, 223 tests, DEMO restarted pid 2100 |

## 2026-12-11 - Health Q2 (8 consecutive losses -> QUARANTINE) removed
Operator instruction after the DEMO replay showed ESP quarantined in 2011 at +0.24 R and silent for 15 years.
Q1/Q3/Q4 and all RiskEngine limits unchanged. Reversible: set [health] max_streak back to 8.

## 2026-12-13 OLD SIGNAL info + MT5 link backoff (operator approved)
Missed signals are never traded late; one info message per missed signal in the same Telegram bot. MT5 connect failures back off up to 8 min to stop terminal relaunch / UAC prompt storms. Backup backups/2026-12-13_old_signal_mt5_backoff.
| 2026-12-13 | [PERSONAL SETUP] daily-open +/-10 rule on the DEMO account, 0.01 lot, SL = day open, day-end close, own magic 770078, P/L excluded from the ESP risk book | Production (DEMO) | Operator explicit ("DEMO orders 0.01 lot + calls", "Day end close"). Backtest 2004-2026 shows no edge (+$600 / 22 y, 13/23 losing years) - observation only, never called profitable |
