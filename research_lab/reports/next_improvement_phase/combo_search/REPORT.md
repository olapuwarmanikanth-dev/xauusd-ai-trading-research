# Strategy-combination search - result (prereg sha f42a45b9...)
R-level (backtest costs, NO swap), 20 strategies, 2004-2026; Discovery 2004-14 / Validation 2015-19 / OOS 2020-26.

C1 pair confirmation (trade A only if B agrees, B signal within 8 h before A's fill):
- 380 pairs; 172 pass discovery; 87 kept after validation; placebo (random B directions, 200 runs): mean 68, p95 78.
  87 > 78 -> a REAL but SMALL agreement effect (~19 pairs above chance); most kept pairs are chance.
- 56 / 87 kept pairs also better in OOS (no re-selection).
- Consistent in all 3 periods with n >= 150 (examples): obv_trend+ESP (0.32/0.35/0.44 R vs 0.05/0.04/0.09 alone);
  ESP+obv_trend (0.28/0.54/0.69 vs 0.26/0.29/0.51); rsi_reversion+force_index (0.37/0.42/0.56 vs 0.02/0.13/0.18);
  trend_rider+ESP, force_index+ESP, macd_cross+atr_breakout, power_tower+obv_trend. ESP is the most frequent useful confirmer;
  rsi_reversion + a trend strategy recurs ("pullback inside a trend").
C2 consensus (votes = other strategies agreeing): pre-registered k = best discovery = 8 FAILS validation (0.074 vs 0.093 R).
  Exploratory: k 3-6 better than k 0 in all three periods (OOS 0.19-0.26 vs 0.14) - not pre-registered, not a claim.
Verdict: PROMISING per prereg (beats placebo, OOS holds) at R level only. NOT validated for trading: swap, one-position
account rules, min lot at $10k and the 15 % latch are not yet applied. Next: pre-registered account test of a small fixed set.
Production untouched.
