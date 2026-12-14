# Research report: alert first-run fix and event coverage (2026-12-10, operator section 3)

**Status: RESEARCH ONLY. Not promoted.**

- **Telegram delivery is NOT VERIFIED.** No credentials were used and no message was sent.
- The lab replaces the sender with an in-memory fake and disables the network: `urllib.request.urlopen` raises.
- Harness: `lab_alerts.py`. Results: `alerts_results.json`, **21/21 PASS**.

## Defects found and fixed (research copy `prod_snapshot/`)

1. **First-run swallow (reported 12-09).**
   - The first `deliver()` jumped to the end of `notifications.jsonl`, so an alert written just before it was never delivered.
   - Reproduced on the original code (A1: 0 delivered).
   - Fixed: the first run starts at the first line from the last hour, so old history is still not flooded.
   - If the file shrank (rotation), delivery restarts at 0 and records `rotated_utc`.
2. **NEW: concurrent appends lose alerts on Windows.**
   - Windows emulates O_APPEND as seek-to-end plus write, so the trader thread and the Doctor process can overwrite each other's lines.
   - Original code, 4 processes × 100 alerts: **361 of 400 lines left, 2 corrupt**.
   - Fixed: `alerts.append_line` writes each line under an exclusive lock (`notifications.lock`). `TraderAgent.notify` uses it too.
   - Result: 400/400 and 200/200 lines intact.
   - Cost: +0.28 ms per alert (1,000 alerts: 0.93 s → 1.21 s).
3. **Missing events.** Added these notifications:
   - `trader_started` (WARNING when the previous run never reached "stopped", i.e. a crash or kill) and `trader_stopped` (with the reason);
   - `feed_error` / `feed_recovered`;
   - `cycle_errors` (after 3 in a row) / `cycle_errors_cleared`;
   - `health_cleared`;
   - `risk_halt` / `risk_halt_cleared`, raised whenever the set of halt reasons changes.
     - Covers: daily or weekly limit, max-drawdown latch, loss-streak pause, margin, broker disconnect, emergency stop.
     - A latch can no longer clear silently.

## Results

| ID | Test | Result |
|---|---|---|
| A1 / A2 | First run: original swallows a fresh alert / fixed code delivers it | PASS / PASS |
| A3 | First run does not flood 50 lines older than 1 h | PASS |
| A4 / A5 | Startup and clean stop notifications; startup delivered on a fresh install | PASS |
| A6 | Restart after a crash → WARNING "previous_exit UNCLEAN" | PASS |
| A7 | Stale feed: 3 errors → exactly 1 `feed_error`, then 1 `feed_recovered` | PASS |
| A8 / A9 | Error streak → 1 alert and 1 cleared; 20 errors → `trader_stopped` ERROR | PASS |
| A10 | Stale data `health_alert`, then `health_cleared` | PASS |
| A11 / A12 | Position open and SL close (real trader code), readable text | PASS |
| A13 | Max-DD latch → 1 CRITICAL `risk_halt`, not repeated every cycle | PASS |
| A14 | Latch clearing → `risk_halt_cleared` WARNING naming the rule | PASS |
| A15 | Loss-streak pause → new `risk_halt` | PASS |
| A16 | Offline → 3 pending; retry sends 3 once; ALERTS.md has no duplicates | PASS |
| A17 / A17b | 8 threads writing + 6 delivering: 200/200 in the file, 200/200 exactly once in ALERTS.md, no Telegram duplicates | PASS |
| A18 | File rotation → restart at 0 | PASS |
| A19 | Env token and chat id are never written to any log, state, DB or ALERTS.md | PASS |
| A20 | 4 processes × 100 alerts: 400/400 intact | PASS |
| Regression | Snapshot suite 200 passed / 8 skipped; crash 12/12; lifecycle 4/4; integrity 9/9 | PASS |
| Real Telegram delivery, retry against the real API, rate limits | – | **NOT TESTED** (needs your authorisation and credentials) |

## Limits (by design, reported)

- **Telegram backlog summary.** A burst of more than 20 alerts is sent as one summary plus the last 19. Older ones in the burst reach only ALERTS.md.
- **Delivery timing.** Delivery runs in a background thread per alert. If a concurrent delivery holds the lock, the line goes out with the next alert or the Doctor's run, not instantly.
- **Evidence mode.** The money-based halts (daily, weekly, DD, streak) are off by design in evidence mode, so `risk_halt` fires there only for connection, reconcile, emergency and margin reasons.
- **One test-contract change.** `tests/test_alerts.py::test_first_run_starts_at_end...` asserted the defect itself, so it was replaced by "skip old history, deliver fresh lines". A new test was added.
