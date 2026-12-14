# Strategy validation report (NEXT phase, research copy; 2026-12-09)

## Inputs
- **Lab trades:** the 20 candidate strategies with fixed parameters, 2014–2026, as-of regime labels and costs
  (`strategy_validation/lab_trades_with_asof_regime.csv`; per-strategy results in
  `strategy_validation/strategy_validation_summary.csv`).
- **Splits:** train 2014–2021 (where parameters were fitted, so in-sample), validation 2022–2023, OOS 2024–2025,
  forward 2026.
- **Never-seen period:** 2004-07 to 2013-12 with the same parameters (`never_seen_2004_2013/NEVER_SEEN_REPORT.md`).

## Strict proof (acceptance criteria, section 9)
- Checks: Bonferroni-adjusted t on train+validation, PF ≥ 1.2 in train and validation, +cost stress, top-10 trade
  share < 50 %, Monte Carlo P(loss) < 5 %, both halves positive, DSR.
- **Result: 0 of 20 strategies passed the full proof.** Most fail the Bonferroni t on train+validation or the PF
  threshold.
- **Zero proven strategies.**

## Ex-ante selection (E6: chosen with 2014–2023 evidence only)
`ema_stack_pullback H4`, `ema_pullback H4`, `atr_breakout H4`.

| Strategy | Exp R train / val / OOS / fwd | Stress exp R | Top-10 share | MC P(loss) | Exp R 2004–13 (t, years +) |
|---|---|---|---|---|---|
| ema_stack_pullback H4 | 0.34 / 0.40 / 0.72 / 0.16 | 0.37 | 13 % | 0.0 % | 0.262 (3.38, 7/10) |
| ema_pullback H4 | 0.16 / 0.16 / 0.42 / 0.17 | 0.18 | 11 % | 0.0 % | 0.059 (1.35, 6/10) |
| atr_breakout H4 | 0.34 / 0.64 / 0.46 / 0.30 | 0.38 | 42 % | 0.05 % | 0.188 (1.59, 8/10) |

On 2004–2013 the E6 set as a portfolio had exp R 0.116, t 3.18 and 8/10 positive years. ONE position at 0.01 grew
$500 to $1,221.60 with a 27.3 % closed DD. This is the cleanest out-of-sample evidence in the phase.

## Random-direction benchmark (agent replays, 100 runs)

| Replay | p | Reading |
|---|---|---|
| E2 all strategies, fixed execution | 0.42 | no edge |
| E5a regime align | **0.01** | beats random, but DD 82 % and train −$112 |
| E5b regime cells | 0.06 | not significant at 5 % |
| E6 approved 3 | 0.14 | not significant |

## Robust vs fragile families (2004–13 never-seen vs 2014–21 train)
- **Robust:** ema_stack_pullback, simple_momentum (9/10 years), bos_choch (9/10), ichimoku, dual_thrust H1,
  power_tower.
- **Fragile (do not promote):** adx_momentum (train 0.19 → −0.11), trend_rider (0.20 → −0.00), trendline_break.

## Extra checks (`final_checks/final_checks.py`; rules chosen on train only)

**Stop distance / cost.**
- ALL20 trades with $5–10 stops are near zero after train (validation 0.014, OOS 0.006).
- E6 trades are mostly in the $10–40 bucket and are positive there.
- Stop distance is confounded with the gold price level (stops widen with price), so no new filter is added.

**FOMC / NFP (entry within ±2 h).**
- The samples are small (E6: 4–36 trades per split) and the sign flips between splits. No reliable edge or harm, so
  the existing news gate stays as it is.
- Trades that *hold through* an event show a much higher R in every split. This is a duration artefact: winners hold
  longer, so they are more likely to contain an event. It is not usable as a feature because it depends on the exit.

**Heat cap** (total open stop risk ≤ X % of closed equity, X picked on train).
- X = 5 % was chosen for both MAX3_ANY and PYRAMID_MAX3 on E6_3.
- E6_3 MAX3_ANY with heat 5 %: final $5,849, DD 47.8 %, lowest $479. Without the cap it was DD 79.7 % and lowest $259.
- All four splits stay positive (train +$618, validation +$998, OOS +$2,071, forward +$1,662).
- These are lab trades and train is in-sample, so it is a candidate only.

## Verdict
- **No strategy has a statistically proven edge** under the phase criteria.
- E6 is the best-supported candidate: it holds on never-seen 2004–2013 data. Its agent replay is not significant
  (p 0.14) and its replay DD is 50–55 % at 0.01 lot.
- Nothing here is a profitability claim.
