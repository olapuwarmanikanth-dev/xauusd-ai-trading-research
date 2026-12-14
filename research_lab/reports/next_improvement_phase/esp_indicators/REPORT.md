# ESP + indicators - result (prereg 262c335c..., filter account prereg cc8fefd8...)
R-level (10 indicators, Holm): USEFUL = distance close-EMA50 (low <= 1.12 ATR best, high > 1.76 ATR worst: D 0.43/0.17, V 0.42/-0.24,
O 0.88/0.06 R; Holm p < 0.001) and D1 trend agreement (against: 20 trades, about -1 R). Not useful: ADX, RSI, ATR pct, EMA200 slope,
MACD hist (Holm 0.059), BB width, session, weekday.
Account ($10k, production risk, ONE, swap): net USD (DD %)
| set | 2004-14 | 2015-19 | 2020-26 | FULL |
|---|---|---|---|---|
| BASE | +3,390 (9.6) | +566 (9.6) | +5,103 (7.8) | +12,311 (10.2), 514 |
| F_EXT skip > 1.76 ATR from EMA50 | +2,055 (11.2) | +1,582 (10.8) | +5,672 (4.8) | +12,812 (11.2), 363 |
| F_D1 skip against D1 trend | +4,039 (9.6) | +760 (9.6) | +5,252 (7.8) | +13,642 (9.8), 504 |
| F_BOTH | +2,266 (11.2) | +1,808 (11.1) | +5,588 (5.1) | +13,179 (11.2), 356 |
All three BETTER by the prereg rule; prereg best = F_EXT (O net). Caveat: F_EXT is worse in 2004-14 and has higher DD in D/V;
F_D1 is better in all three periods with equal DD (only 20 trades removed). Suggestion only; production / DEMO unchanged.
