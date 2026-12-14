# Account risk report (E3a DD 10 %, E3b DD 15 %; $500)

| | E2 (no account DD guard) | E3a (guard 10 %) | E3b (guard 15 %) |
|---|---|---|---|
| Trades | 745 | 5 | 38 |
| Final balance | $536.04 | $463.26 | $484.18 |
| Max closed DD | **95.2 %** | 12.0 % | 15.1 % |
| Lowest closed equity | **$47.45** (2021-10-08) | $463.26 | $484.18 |
| Latched | - | 2014-02-04 (DD 12.02 % from peak $526.56) | 2014-07-31 (DD 15.08 % from peak $570.20) |

## Root cause of the early latch
- At a fixed 0.01 lot, the median stop risk is about 3 % of equity, so a 10 % guard trips after about 3.3 losses and
  a 15 % guard after about 5.
- With a 37 % win rate, streaks of that length are routine. In E2 a 10 % DD episode happened 10 times and a 15 % one
  7 times.
- The guard worked exactly as designed. The latch needs a manual `control/RESUME_AFTER_DD_REVIEW` and was never reset
  silently.

## How much drawdown did protection prevent?
Continuing after the trigger (historical evidence from the E2 and E1 streams, `recovery_research/`):

| | Via E2 stream | Via E1 stream |
|---|---|---|
| Max DD if trading had continued | 95 % | 78–79 % |
| Lowest equity after the trigger | **$47–51** | $172–182 |
| Train 2014–21 if continued | about −$356 to −$373 | about −$104 to −$134 |

- **Prevented:** a further 80–83 percentage points of drawdown (E2 path) and a near-ruin low of $47.
- **Cost:** the protection gave up an eventual +$55 to +$73 (E2 path), or +$1,620 to +$1,651 (E1 path). In both cases
  that profit arrived only after surviving that drawdown.
- **Monte Carlo** (300 bootstraps): every guard variant cuts P(equity < $250) from **83 %** without a guard to
  **1–6 %**.

**Conclusion:** the account guard is essential for survival and was kept unchanged. On its own it cannot make an
edgeless strategy set profitable. Reducing per-trade risk is the lever.
