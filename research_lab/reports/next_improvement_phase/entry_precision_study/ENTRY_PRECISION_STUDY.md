# Entry precision study (READ-ONLY research, 2026-12-08)

Question from the operator: at the SL hits and risk rejections, could the agent have entered at a better "pin-point"
price with a smaller stop, giving fewer SL losses and fewer `below_min_lot_for_risk` rejections?

Nothing was changed. Script: `entry_precision_study.py`. Inputs: recorded trades of E2 and E5a plus M1 bars.
Outputs: `*_entry_precision_trades.csv` and `entry_precision_summary.json`.

## SL hits and rejections per experiment ($500)

| Exp | Trades | SL | TP | Expire | Risk-engine rejections (decision cycles) |
|---|---|---|---|---|---|
| E2 / E2q | 745 | 432 (58 %) | 160 | 153 | 2 (spread) |
| E3a | 5 | 4 | 0 | 1 | 1 (DD latch) |
| E3b | 38 | 23 | 8 | 7 | 9 (8 loss-streak pause, 1 DD latch) |
| E4a 0.5 % | 1 | 1 | 0 | 0 | 10,428 (10,400 below_min_lot_for_risk) |
| E4b 1 % | 116 | 71 | 24 | 21 | 8,247 (8,224 below_min_lot_for_risk) |
| E5a | 515 | 300 (58 %) | 126 | 89 | 4 (spread) |
| E5b | 660 | 373 (57 %) | 154 | 133 | 3 (spread) |

Two notes on the table:
- Rejections are counted per decision cycle. The same setup is re-evaluated, and re-rejected, on later cycles, so
  this is not a count of unique setups.
- A 1 % risk on $500 at the 0.01 minimum lot needs a stop of about $4.35/oz once costs are included. The agent's
  median stop is $17.1 (E2) and $16.0 (E5a). Only 6 of the 745 E2 trades had a stop of $4.35 or less.

## Why the agent does not enter at a "pin-point" price

This is by design, not a bug. The strategies are H1/H4 strategies. The agent enters at market on the next minute
after the signal bar closes, and it places the stop on the same H1/H4 structure or ATR. There is no lower-timeframe
(M15/M5/M1) entry-refinement module and no limit-order entry.

## Evidence (MAE/MFE in units of the stop distance D)

| | E2 | E5a |
|---|---|---|
| TP winners: median adverse move | 0.37 D | 0.39 D |
| TP winners that never went more than 0.5 D against | 61 % | 68 % |
| SL losers that never went 0.25 R in favour (went straight to the stop) | 37 % | 35 % |
| SL losers that first reached +1 R | 17 % | 20 % |
| SL hits within 4 h of entry | 6.7 % | 6.7 % |

What the numbers mean:
- Most SL losses are slow failures of direction, which is a thesis problem. They are not quick wicks caused by bad
  timing or stop hunts.
- A better entry helps the winners only partly.

## Limit entry f × D better than market, same stop and target levels

| | Filled | Missed TP winners | Simulated net | Train | Val | OOS | Fwd |
|---|---|---|---|---|---|---|---|
| E2 original (market) | 745 | - | +$36 | -$392 | +$499 | +$1,264 | -$1,334 |
| E2 f = 0.25, 24 h | 517 | 77 | +$335 | +$29 | +$310 | +$715 | -$719 |
| E2 f = 0.50, 24 h | 345 | 122 of 160 | +$496 | +$224 | +$228 | +$458 | -$414 |
| E5a original | 515 | - | +$2,674 | -$112 | +$288 | +$636 | +$1,863 |
| E5a f = 0.25, 24 h | 353 | 64 | +$2,099 | -$30 | +$117 | +$712 | +$1,300 |
| E5a f = 0.50, 24 h | 231 | 103 | +$929 | -$110 | +$1 | +$119 | +$920 |

## Conclusion

- A better entry shrinks the median stop only from about $17 to $8.5–12.8. That is still far above $4.35, so the
  rejections at 1 % risk remain.
- Results are mixed:
  - On E2 the limit entry helps.
  - On E5a it hurts, because it misses winners.
  - None of these variants was selected on train only.
- Pin-point entry alone is not the fix. A stop of $5 or less needs a different, lower-timeframe entry model with its
  own train/validation/OOS proof.
- Limitation: this is a skip-based approximation. Path dependence is ignored, and a same-bar touch of both stop and
  target is counted as a stop.
