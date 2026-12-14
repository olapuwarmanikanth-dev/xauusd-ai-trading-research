# Signal-conflict study (2026-12-10, research only)

Data 2004-01-01 .. 2026-12-10, 20 validated candidates, 380 ordered pairs (pair_results.csv, summary.json).
Signal counted only if actionable strictly inside the anchor trade's life (no hindsight). Discovery 2004-2018, check 2019-2026, Holm correction.

## Anchor ema_stack_pullback H4 (DEMO strategy): 1,172 trades, 650 SL, 359 TP
- Opposite signals during SL trades: macd_cross 57.8 %, power_tower 52.9 %, asian_range_breakout 50.6 %, dual_thrust H1 48.9 %, trendline_break 45.1 % - but also during TP trades (54.0 / 38.7 / 33.1 / 22.0 / 34.3 %).
- P(SL | opposite seen) > P(SL | none) for most strategies (e.g. simple_momentum 0.95 vs 0.59) - the opposite signal appears AFTER price has already moved against the trade.
- Actionable test "close at the first opposite signal": mean dR NEGATIVE for 15 of 18 strategies (macd -0.21 R, power_tower -0.18, asian -0.14, OOS worse). Closing early would have LOST money.
- Same-side signals during TP trades: asian 97.8 %, simple_momentum 95.0 %, power_tower 94.4 %, dual_thrust H1 94.2 % - but also 35-45 % during SL trades; a consequence of the move, and adding a position is forbidden anyway.

## All pairs
- Close-at-opposite mean dR -0.04 R; 116 / 380 positive; 2 survive Holm + IS + OOS: anchors ema_pullback H4 (+0.54 R, 17 events) and awesome_macd H4 (+0.36 R, 32 events), both warned by an OPPOSITE ema_stack_pullback H4 signal. Small samples; those anchors are not traded.

## Verdict
REJECTED as an exit / filter for the DEMO strategy. Opposite signals are late (they follow the adverse move). Consistent with the earlier FLIP rejection. Production untouched.

## Addendum - combination match (operator: "which strategies were on the opposite side at SL / same side at TP")
combo_match.py (descriptive, conditioned on the ESP result), combo_fair.py + significance (no hindsight).
- ESP SL (650): opposite-side trades most often from macd_cross (59 % of SLs), power_tower (54 %), asian_range (51 %), dual_thrust H1 (49 %), trendline_break (46 %); best-paid opposite side: rsi_reversion (avg +1.14 R, 54.7 % win).
- ESP TP (359): same-side trades from asian_range (99 %), simple_momentum (99 %), power_tower (96 %), dual_thrust H1 (96 %), ema_pullback (88 %, avg +2.25 R).
- Fair F1 (same-side signal from X within 8 h before ESP entry, known at entry): IS and OOS both better for rsi_reversion (0.63 vs 0.32 R, n 116), obv_trend (0.48 vs 0.30, n 335), macd_cross, triangle_breakout H1; best p 0.051 (rsi_reversion), Holm 0.77 -> NOT significant (4 of 19 holding IS+OOS is about chance).
- Fair F2 (X trades opposite to an OPEN ESP trade): worse than X's own average for 17 / 18 strategies -> no "opposite side is right" strategy.
Verdict: no validated combination. Watch-list only (forward journal): ESP + rsi_reversion H4 / obv_trend H4 agreement at entry.
