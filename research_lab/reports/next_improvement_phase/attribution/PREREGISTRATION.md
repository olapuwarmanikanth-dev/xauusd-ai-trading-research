# ATTRIBUTION OOS CHECK - pre-registration (2026-12-13, written BEFORE the 2013-2026 replay runs)

RESEARCH ONLY (NEXT). No production change. The operator asked to complete this test.

## Discovery finding (2005-01 .. 2012-09-07, run_nq_off, already seen)
Lab ESP H4 ONE-position trades that the production agent skipped:
- C2 "choppy regime" as the ONLY wait reason: 19 trades, lab sum +8.25 R, mean +0.43 R.
- C9 "chase" as the ONLY wait reason: 6 trades, sum +4.44 R, mean +0.74 R.
- C1 + C9 together: 15 trades, sum -3.42 R (helped).

## Hypotheses (tested only on 2013-01-01 .. 2026-12-11, never looked at)
- H_C2: lab trades whose ONLY wait reason is C2 have mean r_net > 0.
- H_C9: the same for C9 alone.
- Control: C1+C9 skipped trades have mean r_net <= 0 (the combination keeps helping).

## Run
- demo_replay.py --start 2013-01-01 --gate on --no-quarantine (all production RiskEngine limits incl. the 15 % latch).
- The RiskEngine refuses any max_drawdown_pct above 15 % (safety cap), and that cap is NOT bypassed.
  Therefore, when a segment hits the latch, a NEW $10k virtual account segment starts at the latch time
  (seg1, seg2, ...). Decisions are pooled across segments. Each segment is a separate account; no latch is reset.
- attribution.py on the new run with the window 2013-01-01 .. 2026-12-11.

## Pass rule (fixed now)
A rule is "harmful, confirmed" only if, out of sample:
- the skipped group has n >= 15;
- mean r_net > 0;
- one-sided t >= 1.65 (p < 0.05).
Holm is applied over the two hypotheses (C2, C9).

Only a confirmed rule may be brought to the operator as a production proposal (explicit separate approval needed).
If neither passes: the discovery finding was luck; production stays as it is.
