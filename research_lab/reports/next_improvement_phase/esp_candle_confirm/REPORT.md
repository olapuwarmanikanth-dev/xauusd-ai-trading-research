# ESP + candlestick confirmation - result (prereg sha 46c79b09...)
ESP 1,172 trades 2004-2026, mean 0.349 R, win 42.2 %. 11 pre-registered tests (engulfing / pin with and without context, strong body, same / opposite direction, doji) on the 2 H4 bars ending at entry.
Result: NONE valid. Smallest p 0.20 (pin-with-context OPPOSITE: 0.61 vs 0.34 R, n 62, OOS diff only +0.03); same-direction confirmations change ESP by -0.04..+0.08 R (all p > 0.46). Doji no effect.
Verdict: NOT VALIDATED - a candlestick confirmation does not improve ESP. Production untouched.
