# Research report: shadow forward isolation from production data (2026-12-10, operator section 4, approved)

**Status: APPLIED IN NEXT (research project).** Production is not changed.

- Harness: `lab_shadow_isolation.py`. Results: `shadow_isolation_results.json`, **17/17 PASS**.
- Backup of the old script: `NEXT/backups/2026-12-10_shadow_isolation/`.

## Problem (reproduced)

The shadow forward read `XAUUSD_AI_RESEARCH/data/historical` directly, many times over several minutes.

- A plain `open()` on Windows has no FILE_SHARE_DELETE.
- While research held a file, production's `atomic_write_table` failed with **PermissionError WinError 32** (X1).
- The 12-09 selftest also hit WinError 32 on the production H1 file.

## Fix: `xr/data/snapshot.py` + `scripts/next_shadow_forward.py`

- **One short read pass per run** (0.56 s for 10 files).
  - It uses a GENERIC_READ handle with share read, write and delete.
  - Nothing is created, written or locked in production.
- **Stability.** Size and mtime are compared before and after each read, with up to 3 tries. A file that keeps changing is marked incomplete and the run waits.
- **Copy.** Files go to `NEXT/data/shadow_snapshots/<UTC timestamp>/`.
  - Each copy is fsynced and re-hashed (it must equal the bytes read).
  - It is fully decoded: rows > 0, exact columns, strictly increasing unique times.
  - Unchanged files are hard-linked from the previous snapshot.
- **Seal.**
  - All files are read-only.
  - `MANIFEST.json` records: source path, creation time, as-of time, and per file the sha256, size, rows, first and last bar, and source mtime. It also records completeness, freshness and the verdict.
  - `MANIFEST.sha256` is written last. An edited manifest is rejected.
- **Verdict.** OK only if:
  - M1, H1 and H4 are present and valid;
  - every timeframe reaches the M1 data end (no half-updated set);
  - the last M1 bar is at most 180 market minutes old (weekend excluded).
  - Otherwise the shadow writes **`action: WAIT`** with the reasons and computes nothing.
- The shadow's backtests, M1 path, regime diagnosis and cycle-2 pipeline all read the sealed snapshot. The status records its provenance.

## Results

| ID | Test | Result |
|---|---|---|
| X1 | ORIGINAL plain reader blocks production's atomic write (WinError 32) | PASS (risk reproduced) |
| X2 | FIX: production's exact `atomic_write_table` succeeds while research holds the file; the changed file is re-read; snapshot OK | PASS |
| X2b | Limitation: a single-step `os.replace` onto an open file is still refused by Windows. Production does not use it (dest → .prev, then tmp → dest), and the read window is milliseconds. | PASS (documented) |
| X3 | Fresh source → OK; manifest complete | PASS |
| X4 / X5 / X6 | Read-only files; tampering detected by re-hash; edited manifest rejected | PASS |
| X7 | Distinct timestamped folders; unchanged files hard-linked | PASS |
| X9 | Weekday, last M1 2 days old → WAIT STALE | PASS |
| X10 | Weekend gap → still OK | PASS |
| X11 / X12 | H4 missing / H4 two days behind M1 → WAIT incomplete | PASS |
| X13 | Corrupted source file → WAIT | PASS |
| X14 | Source changing during every read → WAIT, never a torn copy | PASS |
| X15 | Real shadow script with a stale snapshot → `action: WAIT` with reason, no trades computed | PASS |
| X8 / X8b | Real production snapshot: 0 files created in production; bytes identical (10/10 sha256) | PASS |
| End to end | `next_shadow_forward.py --selftest 2026-11-01`: RECORDED from snapshot 20261209T193831100Z, 2 min 25 s, no lock error | PASS |
| Lock-contention test on the production machine while the live feed writes | – | **NOT TESTED** (would need a deliberate collision with production) |

## Findings

- **Production M5 is stale since 2026-10-19.**
  - The feed refreshes only M1, M15, H1, H4 and D1.
  - The shadow does not use M5, so M5 is excluded from snapshots. This is reported, not hidden.
- **Disk.** About 25 MB per snapshot before hard-linking; old year files are linked. No automatic deletion: retention needs your decision.
- **Out of scope.** Two other NEXT scripts still read production read-only: `next_production_integrity.py` and `historical_agent_replay_verify.py`. They are not part of the shadow run; moving them to snapshots is a possible follow-up.
