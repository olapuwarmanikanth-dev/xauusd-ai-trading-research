# Never-seen test 2004-07 .. 2013-12 (research only; 2026-12-09)

## Method
- Same 20 candidate strategies, same fixed parameters (E2 snapshot), same lab backtest engine and costs as the
  2014–2026 lab trades. Nothing was fitted on these years.
- Generated with `scripts/next_lab_trades_2004.py` (7 minutes for all 20; no agent replay needed).
- Evaluated with `never_seen_eval.py`, which reuses `run()` from `training/multi_position/multi_position_study.py`.
  Outputs: `never_seen_results.json` and `per_strategy_2004_2013.csv`.
- $500 start, 0.01 lot per position, margin 1:100.
- **E6_3** = ema_stack_pullback H4, ema_pullback H4, atr_breakout H4. These were chosen with 2014–2023 evidence
  only, so they are an ex-ante selection for this test.

## Portfolios on 2004–2013

| Universe | Exp R (all trades) | PF (R) | t | Years + | ONE final / DD | PYRAMID_MAX3 final / DD | MAX3_ANY final / DD |
|---|---|---|---|---|---|---|---|
| **E6_3** | 0.116 | 1.17 | 3.18 | 8/10 | **$1,221.60 / 27.3 %** (lowest $425) | $1,622.78 / 45.7 % | $2,157.56 / 37.3 % |
| ALL20 | 0.063 | 1.10 | 5.27 | 6/10 | $638.01 / **78.1 %** (lowest $118) | $823.73 / 83.1 % | $2,036.54 / 53.1 % |

For comparison, on 2014–2026 E6_3 had exp R 0.266 and ALL20 had 0.121. The edge roughly halves out of sample. That
is expected, because the 2014–2021 part is in-sample.

## Per strategy (2004–2013, sorted by exp R)

| Strategy | n | Exp R | PF | t | Years + | Exp R train 2014–21 |
|---|---|---|---|---|---|---|
| ema_stack_pullback H4 | 429 | 0.262 | 1.44 | **3.38** | 7/10 | 0.344 |
| ichimoku H4 | 277 | 0.238 | 1.49 | 2.46 | 7/10 | 0.143 |
| atr_breakout H4 | 229 | 0.188 | 1.28 | 1.59 | 8/10 | 0.342 |
| simple_momentum H4 | 988 | 0.154 | 1.28 | 3.31 | **9/10** | 0.088 |
| bos_choch H4 | 655 | 0.111 | 1.20 | 2.03 | **9/10** | 0.115 |
| adx_smas H4 | 139 | 0.107 | 1.20 | 0.99 | 6/10 | 0.174 |
| dual_thrust H1 | 1,495 | 0.098 | 1.14 | 2.16 | 7/10 | 0.062 |
| power_tower H4 | 1,936 | 0.069 | 1.11 | 2.10 | 7/10 | 0.038 |
| ema_pullback H4 | 1,405 | 0.059 | 1.09 | 1.35 | 6/10 | 0.165 |
| obv_trend H4 | 908 | 0.054 | 1.08 | 1.12 | 5/10 | 0.041 |
| asian_range_breakout H4 | 2,037 | 0.047 | 1.08 | 1.41 | 7/10 | 0.068 |
| triangle_breakout H1 | 637 | 0.045 | 1.07 | 0.70 | 5/10 | 0.117 |
| macd_cross H4 | 1,428 | 0.044 | 1.07 | 1.13 | 6/10 | 0.030 |
| rsi_reversion H4 | 1,237 | 0.040 | 1.05 | 0.77 | 6/10 | 0.112 |
| dual_thrust M15 | 180 | 0.039 | 1.09 | 0.48 | 6/10 | 0.151 |
| force_index H4 | 1,018 | 0.031 | 1.05 | 0.67 | 5/10 | 0.091 |
| awesome_macd H4 | 286 | 0.025 | 1.04 | 0.28 | 6/10 | 0.060 |
| trend_rider H4 | 731 | −0.004 | 1.00 | −0.06 | 5/10 | 0.201 |
| trendline_break H4 | 927 | −0.031 | 0.96 | −0.64 | 4/10 | 0.045 |
| adx_momentum H4 | 347 | **−0.113** | 0.85 | −1.35 | 4/10 | 0.189 |

## Full 2004–2026, ONE position at 0.01 (exploratory; see the selection-bias warning)

| Set | Trades | Final | PF ($) | Closed max DD | Lowest equity | Years + |
|---|---|---|---|---|---|---|
| ema_stack_pullback H4 alone | 518 | $2,202.83 | 1.31 | 26.2 % | $485.62 | 16/23 |
| ema_stack_pullback + atr_breakout H4 | 725 | $3,846.82 | 1.40 | 19.8 % | $482.49 | **21/23** |

Yearly table for ema_stack_pullback + atr_breakout H4 (ONE, 0.01):

| Year | Start Balance | P/L | Return | End Balance | Trades | Win % | Max DD |
|---|---|---|---|---|---|---|---|
| 2004 | 500.00 | −1.15 | −0.2 % | 498.85 | 18 | 33.3 | 4.2 % |
| 2005 | 498.85 | 12.21 | 2.4 % | 511.06 | 33 | 33.3 | 4.8 % |
| 2006 | 511.06 | 99.44 | 19.5 % | 610.50 | 36 | 47.2 | 14.6 % |
| 2007 | 610.50 | −43.49 | −7.1 % | 567.01 | 32 | 28.1 | 15.4 % |
| 2008 | 567.01 | 276.85 | 48.8 % | 843.86 | 34 | 38.2 | 13.9 % |
| 2009 | 843.86 | 87.75 | 10.4 % | 931.61 | 27 | 37.0 | 9.8 % |
| 2010 | 931.61 | 45.80 | 4.9 % | 977.41 | 32 | 34.4 | 11.2 % |
| 2011 | 977.41 | 359.86 | 36.8 % | 1,337.27 | 31 | 51.6 | 10.2 % |
| 2012 | 1,337.27 | −40.47 | −3.0 % | 1,296.80 | 34 | 29.4 | 15.2 % |
| 2013 | 1,296.80 | 164.47 | 12.7 % | 1,461.27 | 31 | 45.2 | 9.1 % |
| 2014 | 1,461.27 | 75.81 | 5.2 % | 1,537.09 | 29 | 41.4 | 4.8 % |
| 2015 | 1,537.09 | 113.11 | 7.4 % | 1,650.20 | 34 | 35.3 | 6.6 % |
| 2016 | 1,650.20 | 52.39 | 3.2 % | 1,702.59 | 34 | 32.4 | 13.3 % |
| 2017 | 1,702.59 | 168.47 | 9.9 % | 1,871.06 | 31 | 45.2 | 1.6 % |
| 2018 | 1,871.06 | 12.05 | 0.6 % | 1,883.11 | 33 | 33.3 | 4.5 % |
| 2019 | 1,883.11 | 71.39 | 3.8 % | 1,954.50 | 32 | 34.4 | 2.5 % |
| 2020 | 1,954.50 | 31.97 | 1.6 % | 1,986.47 | 31 | 35.5 | 5.8 % |
| 2021 | 1,986.47 | 230.86 | 11.6 % | 2,217.33 | 32 | 43.8 | 3.5 % |
| 2022 | 2,217.33 | 209.59 | 9.5 % | 2,426.92 | 34 | 38.2 | 4.3 % |
| 2023 | 2,426.92 | 443.41 | 18.3 % | 2,870.33 | 38 | 47.4 | 4.6 % |
| 2024 | 2,870.33 | 287.34 | 10.0 % | 3,157.67 | 28 | 46.4 | 2.7 % |
| 2025 | 3,157.67 | 362.78 | 11.5 % | 3,520.44 | 31 | 45.2 | 11.5 % |
| 2026 | 3,520.44 | 326.38 | 9.3 % | 3,846.82 | 30 | 26.7 | 17.7 % |

Available balance = End Balance (no open positions are carried at year end in this table).

**Selection-bias warning.** This pair was picked **after** looking at the 2004–2013 results, so this table is not an
out-of-sample result. It is a hypothesis for a pre-registered forward or agent-replay test. The only clean
out-of-sample result in this report is E6_3 on 2004–2013.

## Findings
1. **The E6 ex-ante selection holds up on never-seen data.**
   - t = 3.18, 8/10 positive years.
   - ONE at 0.01: $500 → $1,221.60 with DD 27.3 %.
   - The edge is about half the 2014–2026 size, as expected for in-sample versus out-of-sample.
2. **"Trade everything" (ALL20) is weak out of sample.** Exp R 0.063, and the ONE portfolio hit a 78 % DD. More
   strategies did not mean more safety.
3. **Robust families** (positive in both periods, t > 2 on 2004–13): ema_stack_pullback, simple_momentum, bos_choch,
   ichimoku, dual_thrust H1 and power_tower. atr_breakout has 8/10 positive years but t is only 1.59 (229 trades).
4. **Fragile families**, good in 2014–21 but non-positive on 2004–13: adx_momentum (train 0.189 → −0.113),
   trend_rider (0.201 → −0.004) and trendline_break. They must not be promoted.
5. **Concurrency on never-seen data.**
   - For E6_3, MAX3_ANY and PYRAMID_MAX3 make more money than ONE but nearly double the DD (27 % → 37–46 %).
   - Same conclusion as the 2014–2026 study: concurrency scales risk; it does not create an edge.
6. **Caveats.**
   - These are lab trades, not the full agent (no quarantine, discipline, news gate or C1–C10 rules).
   - At 0.01 lot each trade risks about 3–5 % of $500, which is above the operator's 1 % rule.
   - Nothing here is a profitability claim.
