# EDGE POWER study — pre-registration (2026-12-09, written BEFORE any result was computed)

Research copy only. No production change, no order, no risk limit changed. Operator: "ok do it with best one".

## Question
1. (Step 3) Is the E6 edge real when it is sized like production at $10,000 @ 1 %? (The recorded p = 0.14 came
   from a $500 / 0.01-lot replay distorted by the minimum lot.)
2. (Step 2) Does a wider universe of independently validated strategies give more trades — and so faster, stronger
   evidence — WITHOUT weakening any risk limit?

## Data
Fixed-parameter lab trades (nothing fitted here): 2004-07..2013-12 (never-seen parquet) and 2014-01..2026-12
(lab_trades_with_asof_regime.csv). Every trade is RE-SIMULATED in both directions through the validated engine
(xr.engine.simulate, base Costs, M1 bars): same entry time, same stop / target distance, expiry = entry +
max_hold bars of the strategy (E2 candidates snapshot). Price P/L only (no swap) for actual and random alike.

## Universes (fixed now)
- E6_3 (ex-ante): ema_stack_pullback H4, ema_pullback H4, atr_breakout H4.
- TRAIN_SEL (ex-ante, mechanical): every strategy whose TRAIN 2014-2021 lab trades have mean R >= 0.10 and
  t >= 2.0. Computed from train only; 2004-2013 and 2022-2026 are out of sample for this rule.
- ROBUST4 (EXPLORATORY — chosen after seeing 2004-2013, selection bias, cannot pass): ema_stack_pullback H4,
  simple_momentum H4, bos_choch H4, ichimoku H4.

## Account rules = production, unchanged
$10,000 start, 1 % risk per trade, lots floored to 0.01 (below 0.01 -> skip, never rounded up), contract 100 oz,
total open risk <= 1 % of equity (max_total_risk_pct), daily 3 %, weekly 6 %, 4 losses -> 24 h pause,
15 % drawdown HARD LATCH (never reset). Variants:
- ONE: one position at a time at 1 %.
- SPLIT3: up to 3 positions at 1/3 % each (total still <= 1 %).
Quarantine (research only; production Q2 unchanged): NONE, STREAK8 (a strategy stops after 8 losses in a row).

## Benchmark
1,000 seeds: each trade gets a random direction (outcome taken from the pre-simulated opposite run), then the SAME
account rules. p = (k + 1) / (n + 1), k = random runs with net >= actual. Also an account-free R test: sum of R
of all universe trades vs random direction.

## Periods
P1 2004-07..2013-12 and P2 2014-01..2026-12, each a fresh $10,000 account; FULL 2004-2026 one account.

## Pass rule (a pass = forward-shadow candidate only, never automatic production)
For an ex-ante configuration (E6_3 or TRAIN_SEL x ONE/SPLIT3 x NONE/STREAK8 = 8 tests):
FULL account p after Holm over the 8 tests <= 0.05, AND net > 0 in P1 and P2 separately, AND no 15 % DD latch
in P1, P2 or FULL, AND >= 60 % of calendar years positive in FULL. ROBUST4 is reported, never passes.
No parameter is changed after seeing results.
