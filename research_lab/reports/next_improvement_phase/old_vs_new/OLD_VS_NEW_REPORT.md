# OLD project (S3 / SMC, M15+M5, scalping) vs NEW project (E6, ROBUST4, TRAIN_SEL) — 2026-12-09

Basis = the old reports' own basis: $500 start, 0.01 lot, one position, price P/L with costs, +$0.30/trade stress.
OLD numbers are read (not re-run) from MyLwcProject/data/research/s3_history_oos/REPORT.md and scalp_mtf/REPORT.md.
NEW numbers: NEXT lab trades through the same ONE-position $500 simulation (multi_position_study.run).
Script: old_vs_new.py; data: old_vs_new_results.json. The old project was not run or changed.

## 1. FAIR test — each project on data it had NEVER seen when its rules were fixed
| Project | Strategy | Never-seen period | Trades | Net ($500 start) | PF | Max DD | +$0.30 stress | Verdict |
|---|---|---|---|---|---|---|---|---|
| OLD | S3 production (SMC BOS + FVG, H1) | 2015-2023 | 417 | -$90.46 | 0.92 | 36.0 % | -$215.56 | LOSS |
| OLD | S3 M5 (M15 setup, M5 entry) | 2015-2023 | 646 | -$173.93 | 0.90 | 55.9 % | -$367.73 | LOSS |
| OLD | Scalp A_PULLBACK / B_SWEEP / C_ORB | 2024-26 (even in-sample) | 908 / 439 / 236 | -$444 / -$141 / -$90 | 0.75 / 0.82 / 0.79 | — | worse | LOSS |
| NEW | E6_3 (chosen before 2004-13 was looked at) | 2004-2013 | 449 | +$781.11 | 1.19 | 26.5 % | +$646.41 | PROFIT, 6/10 yrs |
| NEW | TRAIN_SEL (train-only rule) | 2004-2013 | 467 | +$825.80 | 1.18 | 33.1 % | +$685.70 | PROFIT, 7/10 yrs |
| NEW | E6_3 | 2024-2026 forward (chosen on 2014-23) | 122 | +$905.81 | 1.22 | 48.2 % | positive | PROFIT, 3/3 yrs |
(The earlier never-seen report gave E6 $1,221.60 final; this run $1,281.11 — the difference is only the tie-break
order of simultaneous signals.)

## 2. Same calendar period 2015-01 .. 2026-10 (NOT fair to OLD: 2015-21 is NEW's training period)
| Project | Strategy | Trades | Net | PF | Win % | Max DD | Years + | 2015-23 net | 2024-26 net |
|---|---|---|---|---|---|---|---|---|---|
| OLD | S3 production | 559 | +$257.98 | 1.13 | 37.0 | 39.8 % | — | -$90.46 | +$348.44 |
| OLD | S3 M5 | 841 | +$548.00 | 1.19 | 36.9 | 57.0 % | — | -$173.93 | +$721.93 |
| NEW | E6_3 | 550 | +$1,553.99 | 1.19 | 34.5 | 66.2 % | 9/12 | +$648.18 | +$905.81 |
| NEW | TRAIN_SEL | 555 | +$2,515.65 | 1.27 | 37.5 | 36.2 % | 10/12 | +$705.61 | +$1,810.04 |
| NEW | ROBUST4 (selection bias) | 565 | +$3,401.04 | 1.43 | 43.5 | 27.5 % | 11/12 | +$1,270.42 | +$2,130.62 |

## Verdict
- On the fair test the NEW project is clearly better: its ex-ante selections stay profitable on 10 never-seen
  years (and survive the cost stress), while every OLD strategy (S3, S3-M5, all scalps) loses on its never-seen data.
- Why: NEW uses H4 swing strategies with wider stops (costs are a small share of risk) and was selected with
  train / validation / OOS discipline; OLD's S3/M5 edge existed only in the 2024-26 high-volatility market and its
  $4-5 stops made costs dominant. Scalping has no gross edge at all.
- Limits: NOT proof of profitability. NEW also fails the production 15 % DD latch at 1 % risk for E6 alone
  (EDGE_POWER_REPORT.md); ROBUST4 needs the forward test; swap is not included; $500/0.01 fixed sizing gives large
  % drawdowns at today's gold price.
