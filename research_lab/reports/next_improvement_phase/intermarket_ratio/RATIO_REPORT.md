# Gold/silver ratio (intermarket / relative value) — REJECTED (2026-12-09)
Pre-registered (PREREGISTRATION.md, sha256 a491916c...). Silver converted from MT5 server time to UTC first (the
file is NOT UTC; using it raw would have leaked 2-3 h of future data). 1,839 daily samples 2011-08..2026-10
(silver history has gaps: about 120 samples/year). scipy is not installed: p-values use the normal approximation.

## Test A — does the ratio z-score predict gold? NO
| Horizon | IC 2010-13 | IC train 2014-21 | IC test 2022-26 | p Holm (train) | PASS |
|---|---|---|---|---|---|
| 1 day | +0.008 | -0.031 | -0.039 | 0.99 | no |
| 5 days | -0.033 | -0.030 | +0.008 | 0.99 | no |
| 20 days | +0.314 (n 14) | +0.122 | +0.218 | 0.99 | no |

## Test B — skip trades on the side chosen on train? NO (the skipped trades were the BETTER ones out of sample)
| Universe | Skipped total R 2010-13 | Skipped total R 2022-26 | Kept mean R vs skipped (out of sample) | Welch p | PASS |
|---|---|---|---|---|---|
| E6_3 | +37.5 | +244.8 | 0.07 / 0.27 vs 0.13 / 0.42 | 0.92 | no |
| ROBUST4 | +63.2 | +212.8 | 0.01 / 0.16 vs 0.20 / 0.32 | 0.99 | no |
Consistent with STEP 8 (lead correlations <= 0.04): intermarket data is context, not a signal for gold.
