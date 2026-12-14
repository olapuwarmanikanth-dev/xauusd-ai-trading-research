# LTF ADVERSE-STRUCTURE EXIT — pre-registration (2026-12-09, written BEFORE any result)

Operator idea: "if the trade goes in the wrong direction, the 1-minute candles may show it before the stop".
Research copy only; production unchanged.

## Not a re-test
Recorded: opposite_mss / momentum_fade / invalidation / time_exit exits (knowledge/exit_rules.json) all REJECTED;
T5 BE / trail / small TP no robust gain. A LOWER-timeframe (M1/M5/M15) structure break used to exit an open H4
trade has NOT been tested.

## Rule (fixed now)
For each E6_3 lab trade (ema_stack_pullback H4, ema_pullback H4, atr_breakout H4; 2004-07..2026-12, every trade):
after entry, on COMPLETED bars of the low timeframe, exit when BOTH
  (a) the bar closes beyond the channel of the previous N bars against the trade (long: close < lowest low of the
      previous N bars; short: close > highest high), and
  (b) the trade is in loss at that close (long: close < entry; short: close > entry),
at the open of the next M1 bar, paying 0.10 slippage (+ spread for a short, min 0.20). SL / TP / expiry that happen
first are kept unchanged (the lab exit).
Variants: X_M1 (M1, N = 60), X_M5 (M5, N = 24), X_M15 (M15, N = 16)  -> each channel = 1-4 hours.

## Pass (a pass = forward-shadow candidate only)
Paired delta R per trade (variant - lab). PASS only if: Holm-adjusted one-sided paired-bootstrap p <= 0.05 over the
3 variants on ALL trades, AND mean delta > 0 separately in 2004-2013, train 2014-21, validation, oos and forward,
AND total R of the variant > lab total R in both 2004-2013 and 2014-2026. Also reported: share of exited trades that
would have been winners (the cost), share that would have hit SL (the saving). No parameter is changed afterwards.
