# GRAND SWEEP - every library strategy on the timeframes never swept (pre-registration 2026-12-11)

RESEARCH ONLY (NEXT). Isolated "shadow" study: no order path, no broker, no production change.

## Why
The operator asked to test everything: all strategies, indicators and timeframes (M1, M5, M15, M30, H1, H4, D1) with
a realistic spread, then combine to find a profitable strategy.

## Already done - NOT re-run (golden rule)
- 9,115 stored runs: 89 families x H4 / H1 / M15 (+13 M5), 2014-2026, train / validation / OOS.
  The 20 frozen candidates came from these.
- Combos of the 20 (combo_search, combo_account), ESP indicator filters (esp_indicators), FX WOLF methods,
  T2 scalping.

## New scope
- **Strategies.** All 88 library families with their default parameters (no optimisation = no fitting).
- **Timeframes.** D1, M30, M5, M1. M30 is built from M1 in the NEXT store.
- **Period.** 2004-2026. Order: D1, M30, M5, then M1 (M1 is the slowest and runs last).
- **Realistic cost** (broker spec read 2026-12-07: spread 15 points = $0.15).
  - Spread = max(bar spread, $0.15).
  - Entry slippage $0.05, stop slippage $0.10.
  - Broker swap (-12.6 / -4.6 per lot per night, triple Wednesday).
  - 1 M1 bar of latency; same-bar SL + TP → SL.
  - Only change vs the old default: spread floor 0.20 → 0.15 (the measured broker value).
- **Intraday bias.** For M1 / M5 / M30, the operator rule (never NO-ADX / NO-H4) applies. A trade counts only
  when its side equals the last closed H4 bias (close vs EMA50 and EMA20 vs EMA50, ADX(14) >= 20), with the H1 EMA
  rule agreeing. Orders are simulated independently, so this filter is exact.
  - D1 is reported raw; it is above H4.

## Selection (fixed now; Discovery only chooses)
- **Stage A, Discovery 2004-2014.** Trades >= 100, PF > 1.15, mean r_net > 0 with t >= 2.5.
  - Selection bias is counted: N = number of (family, TF) pairs screened.
  - The placebo is the same rule on the random-direction (flipped) R where available. Otherwise the binomial chance
    of passing.
- **Stage B, Validation 2015-2019.** PF > 1.10 and mean r_net > 0.
- **Stage C, OOS 2020-2026.** PF > 1.10 and mean r_net > 0.
- **Survivors (A + B + C)** go to the account test: $10k @ 1 %, production-like ONE position, canonical
  portfolio_account. They are also combined with ema_stack_pullback H4 and the other survivors (ONE position,
  priority = Discovery PF).
- **CANDIDATE** needs all of:
  - Holm-adjusted p < 0.05 over the N screened;
  - account FULL net > 0 in all three periods;
  - no 15 % latch.
- A CANDIDATE gets a NEXT shadow-forward logger only. Nothing goes to production without a separate explicit
  approval.

## Honesty clause
Hundreds of strategy x timeframe tests will produce some "winners" by luck. With N ~ 350 screens and a 5 %
false-positive rate, ~17 lucky passes are expected at Stage A. Only B + C survival plus Holm counts.

## Amendment 1 (2026-12-11, written after D1/M30/M5 trade generation, BEFORE any of their statistics were looked at)
- The operator asked for every timeframe including M15 / H1 / H4. The old 9,115 runs used 2014-2026 and the 0.20
  spread floor only, so they are not comparable. H4, H1 and M15 are added to this sweep (2004-2026, same realistic
  cost, same default parameters). The old runs are not deleted or overwritten.
- The operator bias rule (H4 bias with ADX >= 20 and H1 agreeing) is applied to H4 / H1 / M15 / M30 / M5 / M1.
  D1 stays raw.
- N for Holm = all (family, TF) pairs screened across the 7 timeframes.
