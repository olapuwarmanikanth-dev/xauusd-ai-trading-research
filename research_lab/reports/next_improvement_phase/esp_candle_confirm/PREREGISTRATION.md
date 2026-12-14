# ESP + candlestick confirmation - pre-registration (2026-12-10, research only)

Anchor: ema_stack_pullback H4 trades 2004-01-01..2026-12-10 (signal_conflict/trades_full, 1,172 trades, fill = entry_utc).
Pattern window: the 2 closed H4 bars ending at the ESP fill time (signal bar + the bar before). Known at entry - no hindsight.

Patterns (H4, fixed before looking at results):
- P1 engulfing after a 3-bar counter move (strategies.library2.candle_patterns engulfing n=3)
- P2 pin bar after a 3-bar counter move (candle_patterns pin n=3, wick >= 60 % of range)
- P3 engulfing, no context
- P4 pin bar, no context (wick >= 60 % of range)
- P5 strong body: |close-open| >= 60 % of range, close in the direction
- P6 doji: |close-open| <= 10 % of range (direction-free; tested as "indecision")
Tests: for P1-P5, SAME-direction pattern (confirmation) and OPPOSITE-direction pattern (warning) -> 10 tests; P6 -> 1 test. Total 11.
Metric: ESP mean R with pattern vs without (Welch z, normal approx, two-sided). Holm over the 11 tests.
VALID only if: Holm p < 0.05 AND the difference has the same sign in 2004-2018 and 2019-2026 AND n(with) >= 50.
Anything else = NOT VALIDATED. Production is not changed by this study in any case.
