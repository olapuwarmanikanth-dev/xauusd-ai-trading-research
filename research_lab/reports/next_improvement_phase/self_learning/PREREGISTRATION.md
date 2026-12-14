# PRE-REGISTRATION — self-learning cycle 1 (written 2026-12-09 BEFORE any counterfactual or method result)

Source of the hypotheses = FAILURE KNOWLEDGE already recorded (post-mortem on 2,029 E6 lab losses, s3 + decision_brain):
69 % normal variance, 23 % "was ≥ +1R then stopped" (STOP_TARGET_EFFECT), 7 % entered against the as-of H4 regime
(INVALID_THESIS), 0.7 % poor entry; live spread $0.29 vs model $0.20–0.24.

## Universe and data
- Trades: every E6 order (ema_stack_pullback H4, ema_pullback H4, atr_breakout H4; frozen params of
  `experiments/E2_corrected_execution/run/candidates_snapshot.json`), regenerated with `library.generate` and executed
  by the validated `xr/engine.simulate` (default Costs = the costs of every stored result). Each strategy's own
  trades, not the one-position portfolio (portfolio effects are reported separately).
- Periods: NEVER-SEEN 2004–2013 · TRAIN 2014–2021 · VALIDATION 2022–2023 · OOS 2024–2025 · FORWARD 2026 (to 2026-12-01).
- Parity gate: the regenerated baseline must reproduce the stored lab R (2014–26) for ≥ 99 % of trades (|ΔR| < 0.01);
  otherwise the cycle stops.
- As-of features only (no future data): regime from `xr.regime.classify` on H4/H1 available at the signal close;
  cost = model spread + slippage at entry over stop distance.

## Hypotheses (family of 6; Holm correction over all 6)
| id | failure pattern | rule (decided now) | type |
|---|---|---|---|
| H1 | was +1R then stopped (23 %) | move stop to entry after +1.0R (`be_r=1.0`, tightening only) | modification |
| H2 | stop placement | stop distance × 1.5 (same target price; same $ risk ⇒ R measured on the new stop) | modification |
| H3 | entered against regime (7 %) | skip BUY when as-of H4 direction ∈ {strong_down, weak_down}; skip SELL when ∈ {strong_up, weak_up} | filter |
| H4 | poor entry timing / false breakout | enter one H4 bar later (order time + 4 h), only if the stop is still on the right side; same stop/target/expiry | modification |
| H5 | execution cost | skip when (spread_floor + slippage_entry + slippage_stop) / stop distance > 0.05 | filter |
| H6 | thesis invalidation | skip when the as-of H4 regime is "choppy" or "range" | filter |

## Acceptance criteria (ALL required → status CANDIDATE_FORWARD; anything less → REJECTED)
1. Mean paired ΔR (variant − base, skipped trade = 0R) > 0 separately in TRAIN, VALIDATION and OOS.
2. One-sided paired bootstrap (10,000 resamples, seed 7) on VALIDATION + OOS combined: Holm-adjusted p < 0.05.
3. Filters (H3, H5, H6): variant total R on VALIDATION + OOS beats ≥ 95 % of 1,000 random skip masks with the same
   skip rate (seed 11).
4. NEVER-SEEN 2004–2013: mean ΔR ≥ 0.
5. Cost stress (spread × 2, slippage × 2) on VALIDATION + OOS: mean ΔR > 0.
6. Portfolio check (one position, 0.01 lot, 2014–26): max DD not worse than baseline by more than 2 percentage points.

FORWARD 2026 is reported but not used for acceptance (too few trades); it is the first check of the later PAPER
forward stage. Passing makes a rule a CANDIDATE only — activation needs PAPER forward evidence + operator approval.

## Diagnostic-validity test (is the diagnosis correct, not just "would the alternative have made money")
For each EX-ANTE factor the failure engine can assign at entry (AGAINST_REGIME, CHOPPY_OR_RANGE, HIGH_VOL,
REGIME_TRANSITION, HIGH_COST): a factor is a VALID warning sign only if trades carrying it have a lower mean R than
trades without it in TRAIN and the same sign holds in VALIDATION + OOS and in NEVER-SEEN. Otherwise the factor is
reported as "descriptive only" and may not be used to call a loss "avoidable".
