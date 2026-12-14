# Edge proof (2026-12-07T12:47 UTC)

A configuration is PROVEN only if every gate passes. Gates stop at the first failure (cheap first);
configurations that failed base validation get diagnostics only. Research evidence, not a profit claim.

Optimisation trials behind the selection: 4300; variance of per-trade Sharpe across tried configurations 0.00709.
PBO of the candidate set (CSCV, 8 blocks, monthly R, train+validation): 0.429 (ok; max 0.5).

**Proven: none**

| Strategy | base_validation | min_trades | deflated_sharpe | ci_expectancy | realistic_costs | bounds | forward_holdout | random_entry | random_direction | stopped at |
|---|---|---|---|---|---|---|---|---|---|---|
| dual_thrust M15 | fail | fail | fail | fail | - | - | - | - | - | base_validation |
| ema_stack_pullback H4 | fail | PASS | fail | PASS | - | - | - | - | - | base_validation |
| triangle_breakout H1 | fail | PASS | fail | PASS | - | - | - | - | - | base_validation |
| rsi_reversion H4 | fail | PASS | fail | PASS | - | - | - | - | - | base_validation |
| bos_choch H4 | fail | PASS | fail | fail | - | - | - | - | - | base_validation |
| ichimoku H4 | fail | PASS | fail | fail | - | - | - | - | - | base_validation |
| adx_momentum H4 | fail | PASS | fail | fail | - | - | - | - | - | base_validation |
| force_index H4 | fail | PASS | fail | PASS | - | - | - | - | - | base_validation |
| dual_thrust H1 | fail | PASS | fail | fail | - | - | - | - | - | base_validation |
| ema_pullback H4 | fail | PASS | fail | PASS | - | - | - | - | - | base_validation |
| macd_cross H4 | fail | PASS | fail | fail | - | - | - | - | - | base_validation |
| atr_breakout H4 | fail | fail | fail | PASS | - | - | - | - | - | base_validation |
| asian_range_breakout H4 | fail | PASS | fail | PASS | - | - | - | - | - | base_validation |
| adx_smas H4 | fail | fail | fail | fail | - | - | - | - | - | base_validation |
| awesome_macd H4 | fail | fail | fail | fail | - | - | - | - | - | base_validation |
| simple_momentum H4 | fail | PASS | fail | PASS | - | - | - | - | - | base_validation |
| trend_rider H4 | fail | PASS | fail | fail | - | - | - | - | - | base_validation |
| power_tower H4 | fail | PASS | fail | PASS | - | - | - | - | - | base_validation |
| obv_trend H4 | fail | PASS | fail | PASS | - | - | - | - | - | base_validation |
| trendline_break H4 | fail | PASS | fail | fail | - | - | - | - | - | base_validation |

## Key numbers

| Strategy | DSR | CI exp R (lo..hi) | forward exp R / trades |
|---|---|---|---|
| dual_thrust M15 | 0.0084 | -0.105..0.4097 | - / - |
| ema_stack_pullback H4 | 0.0123 | 0.3308..0.7764 | - / - |
| triangle_breakout H1 | 0.0 | 0.03..0.3928 | - / - |
| rsi_reversion H4 | 0.0 | 0.0328..0.3647 | - / - |
| bos_choch H4 | 0.0 | -0.0278..0.2737 | - / - |
| ichimoku H4 | 0.0003 | -0.0801..0.4014 | - / - |
| adx_momentum H4 | 0.0005 | -0.0607..0.5295 | - / - |
| force_index H4 | 0.0 | 0.0428..0.3153 | - / - |
| dual_thrust H1 | 0.0 | -0.0723..0.1881 | - / - |
| ema_pullback H4 | 0.0 | 0.1674..0.4362 | - / - |
| macd_cross H4 | 0.0 | -0.0396..0.1811 | - / - |
| atr_breakout H4 | 0.0487 | 0.1733..1.0161 | - / - |
| asian_range_breakout H4 | 0.0 | 0.0161..0.2224 | - / - |
| adx_smas H4 | 0.0693 | -0.2694..0.3857 | - / - |
| awesome_macd H4 | 0.0 | -0.1751..0.3901 | - / - |
| simple_momentum H4 | 0.0 | 0.0687..0.3343 | - / - |
| trend_rider H4 | 0.0 | -0.107..0.2991 | - / - |
| power_tower H4 | 0.0 | 0.0323..0.2246 | - / - |
| obv_trend H4 | 0.0 | 0.0006..0.2735 | - / - |
| trendline_break H4 | 0.0 | -0.0364..0.2636 | - / - |
