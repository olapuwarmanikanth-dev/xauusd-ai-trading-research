# Statistical standards (Step 2, 2026-12-07)

Thresholds live in `config/settings.toml` `[validation]` (11 base checks) and `[proof]` (edge proof). Code never
lowers them; changing one is an operator decision recorded in PROGRESS.md.

| Gate | Threshold | Why |
|---|---|---|
| Deflated Sharpe | >= 0.95 | 95 % probability that the train per-trade Sharpe beats the best Sharpe that luck alone would give after ALL optimisation trials (4,300 so far). This is the multiple-testing correction for 88 families x 3 timeframes x many parameter sets. |
| Bootstrap CI of expectancy | lower bound > 0 R at 95 % | A positive average with a CI that crosses zero is not distinguishable from zero. Uses net R (swap included) on validation + OOS. |
| Min trades | 100 eval, 30 forward | Below ~100 trades the standard error of expectancy (about 1.2 R / sqrt(n) for typical trades) is larger than most edges. 30 forward trades is the minimum to say anything about the clean period. |
| Realistic costs | PF >= 1.0 | Broker swap (verified spec), one bar of latency, spread and slippage x2. An edge that dies under realistic costs is not tradable. |
| Same-bar bounds | conservative AND optimistic expectancy > 0 | OHLC cannot order SL and TP inside one M1 bar; the result must hold under both rules. Ticks are available only ~12 months back (`data/context/tick_availability.json`). |
| Forward holdout | expectancy > 0 | 2026 was never used to choose anything; candidates were ranked with validation + OOS, so it is the only fully clean judge. |
| Random entry | p <= 0.05 (100 runs) | The same risk geometry at random times must not do as well - otherwise the "signal" adds nothing. |
| Random direction | p <= 0.05 (100 runs) | The same entry times with random direction must not do as well - otherwise timing, not direction, drives the result (e.g. volatility harvesting). |
| PBO (candidate set) | <= 0.5 | Probability that the in-sample winner of the set ranks in the bottom half out of sample (CSCV, 8 blocks, 70 combinations). |
| Base validation | all 11 pass | Train / validation / OOS PF, expectancy, walk-forward years, Monte Carlo, cost stress, drawdown, monthly consistency, parameter stability (settings [validation]). |

OOS lock: fitting / optimisation may never touch the `oos` and `forward` splits (`xr/guard.py`, tested).
Research evidence only - passing every gate is still not a profitability claim; DEMO forward evidence decides.
