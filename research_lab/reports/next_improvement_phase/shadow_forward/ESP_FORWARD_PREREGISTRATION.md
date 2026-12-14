# ema_stack_pullback H4 - single-strategy forward test (PRE-REGISTERED 2026-12-10, before any forward trade exists)

Operator request 2026-12-10 ("yes" to the pre-registration). Research only: journal in the shadow forward, NO orders,
production untouched. Production stays WAIT; nothing here changes edge_proof.json.

**Why this strategy.**
- It is the strongest single candidate in every prior test:
  - train / validation / OOS +0.34 / +0.40 / +0.72 R;
  - never-seen 2004-13 +0.26 R (t 3.38);
  - last 12 months +0.58 R (t 2.04, PF 2.02).
- It still fails the strict proof (Bonferroni / DSR across 20 candidates). This test asks whether it holds up on data it has never seen.

**Fixed rules (no tuning, ever):**
- Parameters: the frozen candidate in E2_corrected_execution/run/candidates_snapshot.json.
- Fills: engine fills, spread + slippage.
- Swap: production costs_realistic (engine.rollovers, Wed x3).
- Commission: 0 (demo broker).
- Data: the sealed production snapshot of each shadow run.

**Forward window.** Signals with entry on or after **2026-12-11 00:00 UTC**. All signals are counted. It is a single strategy, so there is no tie-break.

**Primary metric.** Mean r_net per closed trade (swap included).

**Sample.** History gives SD = 1.66 R. An expected t of 2 at +0.35 R needs about 90 trades.

**Decision points (fixed now):**
- **PASS**, checked only at N >= 90 closed trades. All of these must hold:
  - mean r_net >= +0.20 R;
  - one-sided t >= 2.0;
  - profit factor >= 1.3;
  - the $10,000 @ 1 % account (xr/portfolio_account.simulate, production risk rules, swap) never hit the 15 % DD latch.
- **FAIL**, checked at any time. Any one of these:
  - after >= 30 trades, mean r_net <= -0.10 R;
  - a losing streak >= 23 (worse than the 2014-26 historical worst of 22);
  - the $10k account hits the 15 % latch;
  - the existing SPRT (alpha 1 %, train+validation baseline) says DETERIORATED.
- **INCONCLUSIVE** at N = 90 (neither PASS nor FAIL): one pre-declared extension to N = 180 with the same thresholds. Not PASS at 180 = FAIL.

**Interim reports.** Monthly and descriptive only. No PASS can be declared before N = 90.

**PASS gives only one thing:** the right to ASK the operator whether production PAPER may allow this strategy. Nothing is automatic. DEMO and LIVE stay separate decisions.

**Expected duration.** About 40-57 trades per year, so the N = 90 decision falls around mid-2028. This is stated honestly; it is not a promise.

**Secondary (reported, not decisive).**
- $2,500 and $500 accounts, where most trades fall below the minimum lot and are skipped.
- Monthly table in the operator's format.
