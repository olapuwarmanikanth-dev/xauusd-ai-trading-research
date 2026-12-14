# E7: E6 + up to 3 positions + 5 % heat cap. Full agent replay, $500, 2014–2026 (pre-registered; research only)

## Setup
- **Same as E6:** the same agent (DecisionEngine → RiskEngine → TraderAgent → SimBroker), the same data, costs and
  E6 allow list.
- **The one change:** up to 3 open positions, and a new position is rejected when total open stop risk would exceed
  5 % of equity (X chosen on train lab trades).
- **Code:** `xr/research_multi.py` (research copy only). The production RiskEngine (max 1 position) is unchanged.
- **Pre-registered pass rule (FINAL_RECOMMENDATION.md):** random-benchmark p < 0.05 AND replay max DD ≤ 35 %.

## Result

| | E6 (one position) | **E7 (MAX3 + heat 5 %)** |
|---|---|---|
| Final balance | $1,331.63 | **$961.46** |
| Trades | 210 | 132 |
| Win % | 38.6 | 40.9 |
| PF | 1.30 | 1.35 |
| Exp R | 0.28 | 0.39 |
| Max DD (equity) | 55.5 % | **37.2 %** |
| Random benchmark p | 0.14 | **0.09** |
| Costs (spread + slippage) | – | $50.08 + $15.20 |

- **Concurrency:** 2 positions open 3,132 times (time-weighted M15 checks) and 3 positions 317 times. The heat cap
  rejected 77 entries.
- **Verification:** all checks pass except the known few-cent swap rounding ($961.46 vs $500 + $461.41).

Year by year:

| Year | Start Balance | P/L | Return | End Balance | Trades | Win % |
|---|---|---|---|---|---|---|
| 2014 | 500.00 | +140.93 | +28.2 % | 640.93 | 42 | 42.9 |
| 2015 | 640.93 | +208.73 | +32.6 % | 849.66 | 42 | 45.2 |
| 2016 | 849.66 | −176.19 | −20.7 % | 673.47 | 26 | 23.1 |
| 2017 | 673.47 | −10.25 | −1.5 % | 663.22 | 1 | 0 |
| 2018 | 663.22 | +24.26 | +3.7 % | 687.48 | 1 | 100 |
| 2019 | 687.48 | −18.75 | −2.7 % | 668.73 | 1 | 0 |
| 2020 | 668.73 | +94.54 | +14.1 % | 763.27 | 2 | 50 |
| 2021 | 763.27 | −52.55 | −6.9 % | 710.72 | 2 | 0 |
| 2022 | 710.72 | +33.40 | +4.7 % | 744.12 | 1 | 100 |
| 2023 | 744.12 | +221.94 | +29.8 % | 966.06 | 5 | 100 |
| 2024 | 966.06 | −13.94 | −1.4 % | 952.12 | 3 | 33.3 |
| 2025 | 952.12 | +244.02 | +25.6 % | 1,196.14 | 3 | 66.7 |
| 2026 | 1,196.14 | −234.73 | −19.6 % | 961.41 | 3 | 0 |

## Why so few trades after 2016
- The agent's existing health rule quarantines a strategy after 8 consecutive losses. There is no automatic return
  in this configuration.
- With up to 3 legs, losses arrive faster:
  - ema_pullback H4 was quarantined in 2016 (it had 77 trades, mean R +0.45, then an 8–9 loss streak);
  - ema_stack_pullback H4 was quarantined soon after (26 trades, mean R −0.01).
- From then on only atr_breakout H4 traded, about 1–5 times a year.
- E6 (one position) lost only ema_pullback.
- So E7's result is partly a lifecycle effect. Concurrency made the same strategies hit the streak limit sooner.

## Verdict (pre-registered rule)
- **Benchmark p = 0.09:** FAIL (needs < 0.05).
- **Max DD 37.2 %:** FAIL (needs ≤ 35 %).
- **E7 is rejected.** The heat cap did reduce the drawdown against E6 (55.5 % → 37.2 %), but the net result is lower
  and the edge is still not statistically supported.
- **No retuning** (a different heat %, streak limit, etc.) is done on this result. Doing so would be fitting to the
  replay.
- **Lesson:** in the full agent, concurrency interacts with the quarantine rule. A multi-leg design must define
  strategy health per position-set, not per raw trade streak, before any new pre-registered test.
