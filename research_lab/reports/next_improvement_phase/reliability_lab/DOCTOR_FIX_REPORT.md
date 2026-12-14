# Research report: Doctor internal-corruption fix (2026-12-10, operator section 2)

**Status: RESEARCH ONLY. Not promoted to production.** It needs your review of this report and a separate approval.

## Summary

Before the fix, the Doctor checked only each parquet file's footer. A file whose footer was intact but whose data pages were damaged passed the check. On every read it was then silently replaced by the older `.prev` copy, with only an ERROR in the log.

The research fix:
- the Doctor reads every file and every `.prev` copy in full;
- new files carry page checksums;
- every fallback to `.prev` produces an audit event and an alert.

Code is in `prod_snapshot/` (the production code plus the approved staged change set). Pre-research originals are in `snapshot_originals/`; new hashes are in `RESEARCH_CHANGED_SHA256.txt`.

## What changed (research copy only)

| File | Change |
|---|---|
| `xr/data/store.py` | Writes use `write_page_checksum=True` and are verified by a full checksum-verified read before install. `read_table_safe` verifies page checksums. **Every fallback** to `.prev` triggers `_report_fallback`: an ERROR log line, an entry in `FALLBACK_EVENTS`, and a deduplicated CRITICAL `data_fallback` alert. |
| `agents/doctor.py` | `check_data_integrity` reads every file AND every `.prev` copy in full. Damaged `.prev` copies are reported. The repair checks use full reads. |

## Results

| Test | Result | Evidence |
|---|---|---|
| Internal corruption, footer intact | **PASS** | Detected (I1; crash C2 flipped bytes). Before the fix: FAIL. |
| Valid footer + corrupted data, 300 single-byte flips | **PASS** | Without page CRC, 258 of 300 flips gave **silently wrong data**. With CRC: 0 (I2). |
| Truncated file | **PASS** | I3, C2, C3 |
| Zero-filled file | **PASS** | I3, C2, C3 |
| `.prev` fallback copy damaged | **PASS** | Reported as "damaged .prev" (I4) |
| Silent fallback impossible | **PASS** | 3 fallback reads → 1 deduplicated CRITICAL alert plus audit entries (I5) |
| Repair skips an internally damaged backup; the broken copy is kept | **PASS** | I6, C3 |
| Restoration, then restart reads clean with no fallback | **PASS** | I7 |
| Power cut with an open trade → repair → restart gives the same SL exit | **PASS** | C4 |
| Crash suite | **PASS** | 12/12 (before the fix: 10/12) |
| Lifecycle regression | **PASS** | 4/4 |
| Snapshot test suite | **PASS** | 200 passed, 8 skipped |
| Overhead | **PASS** (measured) | Doctor data check 0.18 s (footer only) → 2.71 s (full read, 138 files) |

## Limits (honest)

- **PARTIAL protection for existing files.** Page checksums exist only in files written by the new code.
  - Production's current files have **no** CRCs.
  - Old year files are never rewritten, so a byte flip that still decodes stays undetectable in them.
  - Closing this needs a one-time rewrite of every year file with CRCs. That is a production change and needs separate approval.
- **NOT TESTED:**
  - real disk or hardware faults (all damage was simulated);
  - running on the production machine under live load.

## Promotion (when you approve, not now)

1. Back up `xr/data/store.py`, `agents/doctor.py` and their tests.
2. Copy in the research versions.
3. Run the full production suite.
4. Restart once (controlled).
5. Optional, needs separate approval: rewrite every year file with CRCs.
