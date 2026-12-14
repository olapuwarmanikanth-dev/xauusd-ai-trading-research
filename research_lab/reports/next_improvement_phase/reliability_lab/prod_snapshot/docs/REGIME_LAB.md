# Regime lab - driverless-car style training (2026-12-07T12:25 UTC)

Research evidence only, never a profitability claim. 1 R = $5 (1 % of $500). Candidates were ranked
with validation + OOS results, so **forward (2026, never used) is the only clean judge**.

Candidates: dual_thrust M15 (10/11), ema_stack_pullback H4 (10/11), triangle_breakout H1 (10/11), rsi_reversion H4 (9/11), bos_choch H4 (9/11), ichimoku H4 (9/11), adx_momentum H4 (9/11), force_index H4 (9/11), dual_thrust H1 (8/11), ema_pullback H4 (8/11), macd_cross H4 (8/11), atr_breakout H4 (8/11), asian_range_breakout H4 (8/11), adx_smas H4 (8/11), awesome_macd H4 (8/11), simple_momentum H4 (8/11), trend_rider H4 (8/11), power_tower H4 (8/11), obv_trend H4 (8/11), trendline_break H4 (8/11)

## Router stages (one position at a time)

| Stage | Train | Validation | OOS | Forward 2026 |
|---|---|---|---|---|
| 1 all candidates, one position | 626 tr / 0.182 R / PF 1.32 / $569 / DD 15.4 R | 153 tr / 0.165 R / PF 1.28 / $126 / DD 15.4 R | 154 tr / 0.325 R / PF 1.56 / $250 / DD 9.7 R | 79 tr / 0.428 R / PF 1.82 / $169 / DD 5.1 R |
| 2 + ODD router | 583 tr / 0.161 R / PF 1.27 / $471 / DD 15.4 R | 152 tr / 0.073 R / PF 1.12 / $56 / DD 19.5 R | 169 tr / 0.059 R / PF 1.09 / $50 / DD 24.5 R | 73 tr / 0.384 R / PF 1.69 / $140 / DD 8.0 R |
| 3 + meta-label | 512 tr / 0.181 R / PF 1.31 / $463 / DD 15.6 R | 138 tr / 0.077 R / PF 1.12 / $53 / DD 15.4 R | 131 tr / 0.292 R / PF 1.51 / $191 / DD 7.3 R | 55 tr / 0.345 R / PF 1.62 / $95 / DD 6.1 R |
| 4 + novelty / streak WAIT | 489 tr / 0.164 R / PF 1.29 / $400 / DD 16.4 R | 132 tr / 0.041 R / PF 1.07 / $27 / DD 17.7 R | 125 tr / 0.348 R / PF 1.64 / $217 / DD 8.0 R | 57 tr / 0.263 R / PF 1.44 / $75 / DD 6.3 R |

Final system yearly R: 2014: +8.0, 2015: -6.8, 2016: +21.2, 2017: +13.7, 2018: +3.9, 2019: -4.2, 2020: +31.6, 2021: +12.7, 2022: -6.2, 2023: +10.6, 2024: +20.7, 2025: +24.8, 2026: +14.0

## Per strategy: base vs inside its operating domain (ODD chosen on train)

| Strategy | Split | Base | In ODD |
|---|---|---|---|
| adx_momentum H4 | validation | 67 tr / 0.188 R / PF 1.28 / $63 / DD 9.7 R | 33 tr / 0.047 R / PF 1.07 / $8 / DD 10.1 R |
| adx_momentum H4 | oos | 65 tr / 0.267 R / PF 1.42 / $87 / DD 7.2 R | 31 tr / 0.453 R / PF 1.76 / $70 / DD 5.0 R |
| adx_momentum H4 | forward | 39 tr / -0.143 R / PF 0.79 / $-28 / DD 18.1 R | 21 tr / -0.419 R / PF 0.43 / $-44 / DD 14.5 R |
| adx_smas H4 | validation | 21 tr / 0.138 R / PF 1.29 / $15 / DD 3.7 R | 4 tr / -0.433 R / PF 0.42 / $-9 / DD 3.0 R |
| adx_smas H4 | oos | 21 tr / -0.018 R / PF 0.97 / $-2 / DD 4.7 R | 5 tr / 0.836 R / PF 5.16 / $21 / DD 1.0 R |
| adx_smas H4 | forward | 10 tr / 0.067 R / PF 1.13 / $3 / DD 3.9 R | 0 trades |
| asian_range_breakout H4 | validation | 419 tr / 0.115 R / PF 1.21 / $242 / DD 21.1 R | 199 tr / 0.253 R / PF 1.49 / $251 / DD 12.7 R |
| asian_range_breakout H4 | oos | 407 tr / 0.125 R / PF 1.22 / $254 / DD 29.9 R | 187 tr / 0.126 R / PF 1.23 / $118 / DD 17.5 R |
| asian_range_breakout H4 | forward | 190 tr / 0.118 R / PF 1.2 / $112 / DD 32.1 R | 73 tr / -0.082 R / PF 0.87 / $-30 / DD 28.6 R |
| atr_breakout H4 | validation | 47 tr / 0.64 R / PF 2.15 / $151 / DD 8.8 R | 33 tr / 0.483 R / PF 1.83 / $80 / DD 8.0 R |
| atr_breakout H4 | oos | 32 tr / 0.464 R / PF 1.81 / $74 / DD 9.1 R | 23 tr / 0.094 R / PF 1.15 / $11 / DD 10.9 R |
| atr_breakout H4 | forward | 12 tr / 0.303 R / PF 1.45 / $18 / DD 5.5 R | 7 tr / 1.235 R / PF 3.88 / $43 / DD 2.0 R |
| awesome_macd H4 | validation | 63 tr / 0.114 R / PF 1.19 / $36 / DD 10.6 R | 26 tr / 0.13 R / PF 1.22 / $17 / DD 4.7 R |
| awesome_macd H4 | oos | 55 tr / 0.082 R / PF 1.12 / $22 / DD 11.7 R | 22 tr / 0.008 R / PF 1.01 / $1 / DD 7.3 R |
| awesome_macd H4 | forward | 29 tr / 0.364 R / PF 1.67 / $53 / DD 4.0 R | 15 tr / 0.749 R / PF 2.4 / $56 / DD 3.0 R |
| bos_choch H4 | validation | 148 tr / 0.062 R / PF 1.12 / $46 / DD 18.3 R | 106 tr / 0.047 R / PF 1.09 / $25 / DD 12.8 R |
| bos_choch H4 | oos | 147 tr / 0.184 R / PF 1.36 / $135 / DD 11.2 R | 99 tr / 0.271 R / PF 1.57 / $134 / DD 13.4 R |
| bos_choch H4 | forward | 59 tr / 0.165 R / PF 1.33 / $49 / DD 7.7 R | 48 tr / 0.305 R / PF 1.69 / $73 / DD 5.7 R |
| dual_thrust H1 | validation | 327 tr / 0.05 R / PF 1.07 / $82 / DD 42.6 R | 245 tr / -0.012 R / PF 0.98 / $-14 / DD 41.3 R |
| dual_thrust H1 | oos | 334 tr / 0.053 R / PF 1.07 / $89 / DD 35.9 R | 266 tr / 0.029 R / PF 1.04 / $38 / DD 36.0 R |
| dual_thrust H1 | forward | 156 tr / 0.239 R / PF 1.36 / $186 / DD 10.2 R | 89 tr / 0.342 R / PF 1.51 / $152 / DD 9.5 R |
| dual_thrust M15 | validation | 39 tr / 0.051 R / PF 1.14 / $10 / DD 2.4 R | 18 tr / 0.566 R / PF 8.91 / $51 / DD 0.8 R |
| dual_thrust M15 | oos | 37 tr / 0.235 R / PF 1.57 / $44 / DD 8.6 R | 18 tr / 0.028 R / PF 1.05 / $3 / DD 6.1 R |
| dual_thrust M15 | forward | 12 tr / 0.715 R / PF 3.14 / $43 / DD 2.0 R | 4 tr / 0.716 R / PF 3.86 / $14 / DD 1.0 R |
| ema_pullback H4 | validation | 307 tr / 0.161 R / PF 1.26 / $248 / DD 34.9 R | 212 tr / 0.13 R / PF 1.2 / $138 / DD 26.2 R |
| ema_pullback H4 | oos | 363 tr / 0.42 R / PF 1.7 / $763 / DD 33.2 R | 222 tr / 0.311 R / PF 1.5 / $346 / DD 32.0 R |
| ema_pullback H4 | forward | 159 tr / 0.17 R / PF 1.28 / $135 / DD 44.0 R | 134 tr / 0.261 R / PF 1.46 / $175 / DD 33.8 R |
| ema_stack_pullback H4 | validation | 122 tr / 0.396 R / PF 1.74 / $241 / DD 18.5 R | 102 tr / 0.332 R / PF 1.6 / $169 / DD 18.3 R |
| ema_stack_pullback H4 | oos | 112 tr / 0.72 R / PF 2.55 / $403 / DD 9.4 R | 86 tr / 0.532 R / PF 2.0 / $229 / DD 13.1 R |
| ema_stack_pullback H4 | forward | 35 tr / 0.162 R / PF 1.24 / $28 / DD 9.4 R | 33 tr / 0.122 R / PF 1.18 / $20 / DD 8.4 R |
| force_index H4 | validation | 224 tr / 0.203 R / PF 1.34 / $228 / DD 17.0 R | 184 tr / 0.15 R / PF 1.24 / $138 / DD 15.8 R |
| force_index H4 | oos | 271 tr / 0.16 R / PF 1.25 / $217 / DD 25.5 R | 197 tr / 0.231 R / PF 1.38 / $228 / DD 21.6 R |
| force_index H4 | forward | 126 tr / 0.117 R / PF 1.2 / $74 / DD 17.8 R | 99 tr / 0.178 R / PF 1.3 / $88 / DD 19.2 R |
| ichimoku H4 | validation | 66 tr / 0.091 R / PF 1.18 / $30 / DD 8.2 R | 25 tr / -0.204 R / PF 0.66 / $-26 / DD 8.0 R |
| ichimoku H4 | oos | 58 tr / 0.229 R / PF 1.47 / $66 / DD 12.4 R | 16 tr / 1.085 R / PF 5.21 / $87 / DD 2.6 R |
| ichimoku H4 | forward | 31 tr / 0.312 R / PF 1.59 / $48 / DD 8.4 R | 13 tr / 0.045 R / PF 1.08 / $3 / DD 4.0 R |
| macd_cross H4 | validation | 331 tr / 0.045 R / PF 1.08 / $74 / DD 17.0 R | 249 tr / 0.041 R / PF 1.07 / $51 / DD 14.3 R |
| macd_cross H4 | oos | 322 tr / 0.094 R / PF 1.17 / $151 / DD 14.7 R | 222 tr / 0.071 R / PF 1.12 / $78 / DD 12.9 R |
| macd_cross H4 | forward | 139 tr / 0.216 R / PF 1.43 / $150 / DD 5.4 R | 100 tr / 0.214 R / PF 1.41 / $107 / DD 6.0 R |
| obv_trend H4 | validation | 207 tr / 0.168 R / PF 1.27 / $174 / DD 32.2 R | 164 tr / 0.128 R / PF 1.21 / $105 / DD 31.2 R |
| obv_trend H4 | oos | 228 tr / 0.105 R / PF 1.17 / $119 / DD 30.8 R | 175 tr / 0.132 R / PF 1.21 / $116 / DD 25.2 R |
| obv_trend H4 | forward | 95 tr / -0.01 R / PF 0.99 / $-5 / DD 17.5 R | 64 tr / 0.127 R / PF 1.2 / $41 / DD 11.4 R |
| power_tower H4 | validation | 404 tr / 0.142 R / PF 1.26 / $286 / DD 20.7 R | 287 tr / 0.147 R / PF 1.26 / $211 / DD 13.6 R |
| power_tower H4 | oos | 423 tr / 0.104 R / PF 1.18 / $220 / DD 37.0 R | 275 tr / 0.137 R / PF 1.24 / $189 / DD 24.2 R |
| power_tower H4 | forward | 204 tr / 0.115 R / PF 1.2 / $117 / DD 14.9 R | 125 tr / 0.333 R / PF 1.65 / $208 / DD 6.7 R |
| rsi_reversion H4 | validation | 266 tr / 0.138 R / PF 1.19 / $184 / DD 22.7 R | 170 tr / 0.129 R / PF 1.18 / $110 / DD 27.8 R |
| rsi_reversion H4 | oos | 274 tr / 0.261 R / PF 1.38 / $358 / DD 23.1 R | 145 tr / 0.332 R / PF 1.49 / $241 / DD 8.9 R |
| rsi_reversion H4 | forward | 121 tr / 0.001 R / PF 1.0 / $1 / DD 22.5 R | 85 tr / -0.16 R / PF 0.8 / $-68 / DD 24.9 R |
| simple_momentum H4 | validation | 216 tr / 0.243 R / PF 1.45 / $263 / DD 14.5 R | 151 tr / 0.311 R / PF 1.6 / $235 / DD 13.0 R |
| simple_momentum H4 | oos | 226 tr / 0.162 R / PF 1.29 / $183 / DD 23.5 R | 159 tr / 0.273 R / PF 1.52 / $217 / DD 12.3 R |
| simple_momentum H4 | forward | 106 tr / 0.194 R / PF 1.39 / $103 / DD 14.9 R | 77 tr / 0.166 R / PF 1.3 / $64 / DD 17.2 R |
| trend_rider H4 | validation | 157 tr / 0.094 R / PF 1.16 / $74 / DD 21.5 R | 116 tr / -0.043 R / PF 0.93 / $-25 / DD 19.6 R |
| trend_rider H4 | oos | 139 tr / 0.091 R / PF 1.14 / $63 / DD 35.5 R | 93 tr / -0.175 R / PF 0.76 / $-81 / DD 39.4 R |
| trend_rider H4 | forward | 72 tr / -0.237 R / PF 0.61 / $-85 / DD 24.0 R | 64 tr / -0.219 R / PF 0.61 / $-70 / DD 17.0 R |
| trendline_break H4 | validation | 202 tr / 0.009 R / PF 1.01 / $9 / DD 21.7 R | 131 tr / -0.016 R / PF 0.98 / $-10 / DD 20.0 R |
| trendline_break H4 | oos | 195 tr / 0.22 R / PF 1.37 / $215 / DD 8.2 R | 108 tr / 0.261 R / PF 1.44 / $141 / DD 6.0 R |
| trendline_break H4 | forward | 99 tr / 0.118 R / PF 1.19 / $59 / DD 12.8 R | 65 tr / 0.219 R / PF 1.38 / $71 / DD 7.7 R |
| triangle_breakout H1 | validation | 168 tr / 0.092 R / PF 1.15 / $77 / DD 14.8 R | 110 tr / 0.052 R / PF 1.08 / $29 / DD 17.6 R |
| triangle_breakout H1 | oos | 173 tr / 0.312 R / PF 1.54 / $270 / DD 12.9 R | 114 tr / 0.296 R / PF 1.51 / $169 / DD 18.0 R |
| triangle_breakout H1 | forward | 78 tr / 0.166 R / PF 1.28 / $65 / DD 10.8 R | 64 tr / -0.089 R / PF 0.86 / $-29 / DD 14.5 R |

## Lucky-winner tests

Optimisation trials behind the selection: 4300. Deflated Sharpe >= 0.95 and a
random-entry p-value <= 0.05 are needed to call an edge real.

| Strategy | per-trade SR | luck SR0 | DSR | real mean R | random mean R | random p95 | p |
|---|---|---|---|---|---|---|---|
| adx_momentum H4 | 0.112 | 0.3073 | 0.0005 | - | - | - | - |
| adx_smas H4 | 0.1537 | 0.3073 | 0.0693 | - | - | - | - |
| asian_range_breakout H4 | 0.0459 | 0.3073 | 0.0 | - | - | - | - |
| atr_breakout H4 | 0.1895 | 0.3073 | 0.0487 | 0.534 | 0.078 | 0.372 | 0.0 |
| awesome_macd H4 | 0.0397 | 0.3073 | 0.0 | - | - | - | - |
| bos_choch H4 | 0.0894 | 0.3073 | 0.0 | - | - | - | - |
| dual_thrust H1 | 0.0364 | 0.3073 | 0.0 | - | - | - | - |
| dual_thrust M15 | 0.1332 | 0.3073 | 0.0084 | - | - | - | - |
| ema_pullback H4 | 0.1001 | 0.3073 | 0.0 | 0.276 | 0.057 | 0.132 | 0.0 |
| ema_stack_pullback H4 | 0.2093 | 0.3073 | 0.0123 | 0.5 | 0.067 | 0.223 | 0.0 |
| force_index H4 | 0.0602 | 0.3073 | 0.0 | - | - | - | - |
| ichimoku H4 | 0.1035 | 0.3073 | 0.0003 | - | - | - | - |
| macd_cross H4 | 0.0215 | 0.3073 | 0.0 | - | - | - | - |
| obv_trend H4 | 0.0292 | 0.3073 | 0.0 | - | - | - | - |
| power_tower H4 | 0.0277 | 0.3073 | 0.0 | - | - | - | - |
| rsi_reversion H4 | 0.0603 | 0.3073 | 0.0 | - | - | - | - |
| simple_momentum H4 | 0.0646 | 0.3073 | 0.0 | - | - | - | - |
| trend_rider H4 | 0.1129 | 0.3073 | 0.0 | - | - | - | - |
| trendline_break H4 | 0.0303 | 0.3073 | 0.0 | - | - | - | - |
| triangle_breakout H1 | 0.0742 | 0.3073 | 0.0 | - | - | - | - |

## Edge cases

| Window | Trades | Sum / exp R | Worst trade R |
|---|---|---|---|
| SNB franc shock 2015 | 66 | 1.165 R exp, $384 | -1.08 |
| Brexit vote 2016 | 63 | 0.307 R exp, $97 | -1.01 |
| US election 2016 | 72 | 0.441 R exp, $159 | -1.01 |
| COVID crash 2020 | 252 | 0.548 R exp, $691 | -1.09 |
| Gold record + crash Aug 2020 | 143 | -0.039 R exp, $-28 | -1.01 |
| Rate-hike cycle 2022 | 1513 | 0.168 R exp, $1,271 | -2.33 |
| SVB bank crisis 2023 | 100 | 0.531 R exp, $266 | -1.25 |
| Big day 2026-01-29 (-9.0%) | 18 | 0.7 R exp, $63 | -1.0 |
| Big day 2026-02-02 (+6.2%) | 15 | 0.657 R exp, $49 | -1.0 |
| Big day 2020-08-10 (-5.7%) | 30 | 0.813 R exp, $122 | -1.01 |
| Big day 2025-10-20 (-5.3%) | 29 | 0.064 R exp, $9 | -1.0 |
| Big day 2026-02-01 (-4.8%) | 12 | 0.711 R exp, $43 | -1.0 |
| Big day 2016-06-23 (+4.8%) | 37 | 0.04 R exp, $7 | -1.01 |
| Big day 2020-03-23 (+4.7%) | 42 | 0.347 R exp, $73 | -1.03 |
| Big day 2026-01-27 (+4.6%) | 27 | 1.562 R exp, $211 | -1.0 |
| Big day 2020-11-08 (-4.5%) | 29 | 0.195 R exp, $28 | -1.01 |
| Big day 2025-12-28 (-4.4%) | 32 | 0.206 R exp, $33 | -1.0 |
| FOMC +-2h (all years) | near 231 / other 24533 | near 0.422 R vs other 0.118 R | - |
| NFP +-2h (all years) | near 437 / other 24327 | near 0.1 R vs other 0.121 R | - |

## Meta-label model (train only)

Skip cut p_win < 0.3508. Coefficients (standardised, + = helps a win): cot_fav -0.096, s_asia -0.05, ext_atr +0.049, align -0.044, vol_pct +0.041, shock +0.034, recent_r +0.029, s_london -0.017, news +0.016, ry_fav +0.015, s_ny -0.013, dxy_fav +0.007, adx +0.005

Disengage: novelty limit 7.02 (train 99th pct), pause 10 days after 4 losses in a row.

## Regime share by year (H4 bars)

| Year | up | down | range |
|---|---|---|---|
| 2013 | 0.13 | 0.47 | 0.4 |
| 2014 | 0.28 | 0.33 | 0.39 |
| 2015 | 0.19 | 0.39 | 0.41 |
| 2016 | 0.36 | 0.31 | 0.34 |
| 2017 | 0.36 | 0.27 | 0.37 |
| 2018 | 0.26 | 0.3 | 0.44 |
| 2019 | 0.31 | 0.2 | 0.49 |
| 2020 | 0.39 | 0.17 | 0.44 |
| 2021 | 0.24 | 0.31 | 0.46 |
| 2022 | 0.27 | 0.3 | 0.43 |
| 2023 | 0.37 | 0.23 | 0.4 |
| 2024 | 0.39 | 0.13 | 0.48 |
| 2025 | 0.52 | 0.05 | 0.43 |
| 2026 | 0.19 | 0.37 | 0.44 |
