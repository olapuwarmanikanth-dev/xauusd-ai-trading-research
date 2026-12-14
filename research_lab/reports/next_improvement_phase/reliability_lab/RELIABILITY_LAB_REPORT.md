# Reliability lab report (2026-12-10, research copy only)

Code under test: `prod_snapshot/` = production code + the STAGED 2026-12-10 change set (config A + `allow_unproven_in_paper = false`,
pre-allowlist decision engine, Doctor auto-repair opt-in). Hashes in `SNAPSHOT_SHA256SUMS.txt`. Every test runs in a disposable
temp folder with a temp SQLite DB and real NEXT M1/H1 bars. Production files, DB, processes and the open position were not touched.

## 1. Paper lifecycle on real M1 data (`lab_lifecycle.py` → `lifecycle_results.json`): 4 / 4 PASS

Reference = NEXT E2q_lifecycle replay of the same paper agent. Plans are offered by a scripted decision engine (the lifecycle is under
test, not strategy selection). The RiskEngine still approves and sizes every plan: config A = evidence mode, 0.01 lot.

| Case | Trade | Exit reason / time / price vs reference | Balance = start + journaled P/L | Post-mortem (NEXT failure_intel) |
|---|---|---|---|---|
| SL | SELL ema_pullback H4, 2026-07-28 | identical (SL 07-30 14:01, 4117.03) | yes (swap −0.18 included) | GOOD_DECISION_BAD_OUTCOME (normal variance) |
| TP | BUY adx_momentum H4, 2025-03-28, over a weekend | identical (TP 04-02 23:11, 3153.40) | yes (swap −0.76) | GOOD_DECISION_GOOD_OUTCOME |
| EXPIRE | BUY awesome_macd H4, 2026-08-17, expiry on Saturday | identical (EXPIRE at Sunday open 08-30 22:01, 4436.67) | yes (swap −1.76) | GOOD_DECISION_GOOD_OUTCOME |
| EXPIRE + restart | same, process "crashes" mid-trade and a new one is rebuilt from the DB | identical; same position restored | yes | + RESTART_STATE_RECOVERY |

- **Duplicate prevention:** after the restart the same plan was offered again. The RiskEngine refused it (`max_open_positions`) and only 1 order exists.
- **Finding (parity, not a failure):** the P/L differs from the reference by $0.51–1.40. The difference is exactly the entry price.
  - The paper loop fills at the decision time (the last M1 close plus costs, e.g. 01:00:05).
  - The reference replay fills one bar later (01:01).
  - Exits and swap are identical. The checks verify that the P/L difference equals the entry-price difference.
- **Not assessed by the post-mortem:** market regime and liquidity. They were not supplied, and it says so instead of guessing.

## 2. Crash / data integrity (`lab_crash.py` → `crash_results.json`): 10 / 12 PASS on the original code → **12 / 12 PASS with the research Doctor fix** (see `DOCTOR_FIX_REPORT.md`)

| Test | Result |
|---|---|
| Crash before the renames of an atomic write | PASS: old data intact, Doctor reports the leftover .tmp, next write recovers |
| Crash between the renames | PASS: read falls back to .prev, nothing lost |
| Truncated file: Doctor detects (report-only default) | PASS: reported, file untouched |
| Truncated file: auto-repair from .prev (opt-in) | PASS: broken copy kept in backups/corrupt_auto |
| Zero-filled file: detect / repair | PASS / PASS |
| **Flipped bytes inside a data page (footer intact): Doctor detects** | **FAIL**: `check_data_integrity` reads only the footer (`pq.read_metadata`). Store.read silently falls back to the older .prev copy on every read (ERROR in the log only) |
| Flipped bytes: auto-repair | **FAIL**: not detected, so not repaired |
| No .prev: repair from the newest VALID full backup (newest backup itself damaged) | PASS: skips the damaged backup |
| No valid copy anywhere | PASS: reported "NO valid .prev", file not touched |
| **Power cut with an OPEN trade:** live M1 file destroyed (no .prev), read error, Doctor repair from backup, feed refill, new process from the DB | PASS: same SL exit (07-30 14:01, 4117.03), 1 order, no duplicate |
| **Feed / internet outage of 6 h covering the stop hit:** bars arrive late in one batch | PASS: exit at the true bar time and price |

**Defect with evidence → fixed in the research copy on 12-10 (`DOCTOR_FIX_REPORT.md`, not promoted).** Original proposal: Doctor detection should fully read each file, e.g. `pq.read_table`, at least for the current-year files, instead of `read_metadata`.
- In the lab, a full read raises on the flipped-byte file: "ZSTD decompression failed".

Covered elsewhere, not repeated here: the production suite (199 pass on the staged set) already tests:
- shutdown between submit and save;
- corrupt or inconsistent broker snapshots;
- DB restore from backup;
- loop error survival and the single-instance lock;
- the gap-with-open-position block.

## 3. Capital scenarios with spread + slippage + swap (`lab_capital.py` → `capital_results.json`, `capital_audit_*.csv`)

ROBUST4, sha-locked `xr/portfolio_account.simulate`, production risk rules, ONE position.

| Scenario | Period | Net | Taken | Max DD | Latch | Max risk % | Trades > 1 % | Lots rounded up |
|---|---|---|---|---|---|---|---|---|
| A $2,500 @ 1 % | 2004–2026 | +$2,095 | 995 | 13.0 % | no | 0.999 | 0 | 0 |
| A $2,500 @ 1 % | 2026 | $0 | 0 (all below min lot) | 0 | no | – | 0 | 0 |
| B $10,000 @ 1 % | 2004–2026 | +$19,631 | 1,072 | 14.75 % | no | 1.000 | 0 | 0 |
| B $10,000 @ 1 % | 2026 | +$108 | 32 | 7.1 % | no | 1.000 | 0 | 0 |

**Every taken trade was audited:**
- equity at entry, lots, risk in USD and risk %;
- lots are always floored;
- 0 trades above 1 %;
- 0 lots rounded up.

**FRAGILITY FINDING.** With identical trades, changing only the tie-break order between simultaneous signals changes the 2004–26 $10k result dramatically:

| Tie-break order | No swap | With swap |
|---|---|---|
| ROBUST4 order (pre-registered) | +$29,566, no latch | +$19,631, no latch |
| Alphabetical | +$20,097, no latch | +$3,807, **LATCH** 2014-09-02 |
| Reverse | +$5,930, **LATCH** 2014-09-04 | +$3,290, **LATCH** 2014-08-15 |

- The account-level ROBUST4 result depends on an arbitrary ordering choice.
- Max DD sits at about 15 %, right at the hard latch.
- **Correction:** the 2026-12-09 swap_impact "latch hit" figure came from the alphabetical order (the study's own account function). The canonical pre-registered order does not latch, but two of three orders do. Treat ROBUST4 as **fragile, not proven**.

## 4. Failure intelligence / counterfactuals

Already wired into the forward shadow every 4 h: `next_shadow_forward.diagnose_closed` plus `cycle2_pipeline` (investigations, patterns, A/B scenarios, counterfactuals). They were not rebuilt.
- 2026 selftest: 39 investigations.
- Real forward data: none yet. The forward start date is 2026-12-10.

**Issue found:** the same selftest's "decisions" step failed with `PermissionError [WinError 32]` while opening the PRODUCTION H1 file. The shadow reads the production store directly.
- On Windows, an open read handle can make production's `os.replace` fail.
- Production `papertrade.log` shows 0 such errors so far.
- **Proposal (research side):** the shadow should read a copy, or retry on a lock.
- **12-10 update: DONE in NEXT** — immutable sealed snapshots, WAIT on stale or incomplete data (`SHADOW_ISOLATION_REPORT.md`, 17/17).

## 5. Alerts (production code kept, delivery NOT VERIFIED)

The first Doctor run (2026-12-09 18:38 UTC) wrote the alert "scheduler: was not running -> restarted". Delivery's first-run initialisation then set the offset to the end of the file, so that alert never reached ALERTS.md.

**Defect (proposal only):** on the first run, initialise the offset to before any line newer than the run start (or to 0 for a new file).

Telegram is not configured, so 0 alerts have been delivered.

**12-10 update:** the first-run fix, a newly found concurrent-append loss (361/400 lines kept on the original code) and event coverage are done in the research copy: 21/21 PASS (`ALERT_FIX_REPORT.md`). Not promoted; delivery NOT VERIFIED.

## 6. 12-10 additions
- Tie-break robustness: `../tiebreak_robustness/` (pre-registered).
- Entry-fill parity: `../fill_parity/FILL_PARITY_REPORT.md`. Not a bug; the backtest is about $0.06 per 0.01 lot conservative.
