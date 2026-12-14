# Quarantine recovery report (E2q lifecycle)

## Design tested (research copy)
- **Lifecycle:** QUARANTINED → COOLDOWN → REVALIDATION → APPROVED or REJECTED.
- **Rejection:** a strategy is REJECTED after 3 failed re-validations.
- **Re-validation checks** use only the evidence available at review time (as-of):
  - mean R > 0
  - significant after multiple testing
  - PF
  - both walk-forward halves positive
  - cost stress
  - drawdown
  - parameter stability

## Result

| Strategy | Quarantined (sim time) | Path | Final state |
|---|---|---|---|
| rsi_reversion H4 | 2015-06 | Q → C → R × 3 | REJECTED (2016-06) |
| dual_thrust H1 | 2016-08 | Q → C → R × 3 | REJECTED (2017-05) |
| power_tower H4 | 2019-12 | Q → C → R × 3 | REJECTED (2020-09) |
| macd_cross H4 | 2021-10 | Q → C → R × 3 | REJECTED (2022-07) |
| asian_range_breakout H4 | 2022-03 (after WATCH) | Q → C → R × 3 | REJECTED (2022-12) |
| triangle_breakout H1 | 2026-01 | Q → C → R | still in revalidation at the end |

- **No strategy recovered.** None passed re-validation. Typical failures were:
  - not significant after multiple testing;
  - PF too low;
  - walk-forward halves not both positive.
- E2q trades are **identical to E2** (745 trades, $536.04). E2 already blocks quarantined strategies permanently, and
  because no strategy came back, the cooldown and revalidation path changed nothing.
- Health rows: E2q has 44 rows (deduplicated). E2 shows 431 duplicate QUARANTINED rows because it started before the
  dedupe fix. Trades are not affected.

## Can quarantined strategies recover safely?
- **Safely: yes.** The mechanism fails closed. It never released a strategy without as-of evidence, never re-enabled
  one on in-sample data, and keeps the full history of each strategy's state.
- **In practice:** none recovered, because their recent evidence never became statistically positive. That is the
  correct outcome for strategies whose edge, if any, was in-sample.
- **Account-level drawdown recovery** (resuming after the DD latch) is a separate question. It is covered in
  `recovery_research/RECOVERY_RESUME_RESEARCH.md`:
  - Resume at the same risk is worse than a permanent halt: rejected.
  - Resume with a probation risk cap is a candidate only. It is not significant (best p = 0.086) and not path-robust.
  - The hard latch never auto-resumes.
