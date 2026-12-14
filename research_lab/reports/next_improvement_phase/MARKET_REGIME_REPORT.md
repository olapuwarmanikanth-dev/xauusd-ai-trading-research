# Market regime report (E5a align, E5b cells)

## Regime classifier quality (`regime/regime_study.json`)
- **No look-ahead.** The classifier was recomputed on truncated history at 40 cut points: labels were identical, with
  no repainting.
- **Predictive value is weak.** Over the next 5 trading days:

| Label | Price went up | Price went down |
|---|---|---|
| "bull" | 43.7 % | 35.7 % |
| "bear" | 39.8 % | 36.9 % |
| All bars (unconditional) | 42.7 % | 35.8 % |

  The direction labels barely beat the base rate. The volatility label is useful: high-vol bars are followed by
  1.43× the ATR of low-vol bars.
- Transition states are 26 % of the time.

## Filter evaluation on the lab trades of all strategies (fixed parameters; cells fitted on train only)

| Split | No filter exp R / PF | Align exp R / PF | Cells exp R / PF | Removed by cells exp R |
|---|---|---|---|---|
| Train (fit) | 0.099 / 1.16 | 0.115 / 1.19 | 0.214 / 1.37 | −0.048 |
| Validation | 0.133 / 1.22 | 0.128 / 1.22 | **0.081 / 1.13** | **0.197** (removed trades were better) |
| OOS | 0.192 / 1.32 | 0.339 / 1.59 | 0.380 / 1.69 | −0.050 |
| Forward 2026 | 0.127 / 1.21 | 0.034 / 1.06 | **−0.025 / 0.96** | **0.327** (removed trades were better) |

The cells filter **failed in validation and forward** on the lab data, so it is not a stable edge. Align helps only
in OOS.

## $500 replays (fixed 0.01 lot)

| | E2 (none) | E5a align | E5b cells |
|---|---|---|---|
| Trades | 745 | 515 | 660 |
| Final | $536.04 | $3,174.43 | $2,881.02 |
| PF | 1.003 | 1.36 | 1.24 |
| Max closed DD | 95 % | **82 %** | 28.5 % |
| Train / Val / OOS / Fwd | −392 / +499 / +1,264 / −1,334 | −112 / +288 / +636 / +1,863 | +741 (in-sample) / +398 / +764 / +477 |

Comments on each replay:
- **E5a** made most of its profit in 2026 forward (+$1,863) and lost on train. An 82 % drawdown fails the survival
  goal.
- **E5b** is positive in all four splits, and its train result is in-sample.
  - In the replay, validation, OOS and forward are positive.
  - On the lab trades, the same cells failed in validation and forward.
  - This conflict means the replay result depends on the path (which trades occupy the single slot), not on a
    stable cell edge.
  - Random-benchmark p-values: see `STRATEGY_VALIDATION_REPORT.md`.

**Conclusion:** regime filters change results a lot, but the regime labels have weak predictive power and the cell
filter is unstable out of sample. Regime should be used as a feature inside a validated trade filter (training T1),
not as a stand-alone rule.
