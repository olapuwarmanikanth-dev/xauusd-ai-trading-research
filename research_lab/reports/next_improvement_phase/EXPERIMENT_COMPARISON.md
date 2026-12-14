# Experiment comparison ($500 start, 2014–2026 agent replays; research copy; 2026-12-09)

## Setup
- Same data, period, costs (spread, slippage, swap) and agent for every experiment. One change at a time.
- Raw metrics: `experiment_metrics_raw.csv`.
- Each experiment has a `report/` folder with:
  - `replay_trades.csv`, `rejected_trades.csv`, `execution_costs.csv`;
  - `yearly_performance.csv`, `monthly_performance.csv`;
  - `equity_curve.svg` / `drawdown_curve.svg` (charts);
  - `risk_per_trade*.csv`;
  - `verification.json`.
- Configs: `configs/*.json`.

## Results

| Exp | Change | Final | Net | Return | Trades | Win % | PF | Max closed DD | Train / Val / OOS / Fwd | Bench p | Halted? |
|---|---|---|---|---|---|---|---|---|---|---|---|
| E1 | old (buggy) execution | $2,114.29 | +$1,614 | +323 % | 760 | 34.6 | 1.16 | 78.1 % | −140 / +316 / +1,639 / −200 | – | no |
| E2 | corrected execution | $536.04 | +$36 | +7 % | 745 | 37.2 | 1.003 | 95.2 % | −392 / +499 / +1,264 / −1,334 | 0.42 | no |
| E3a | E2 + DD guard 10 % | $463.26 | −$37 | −7 % | 5 | 20.0 | 0.42 | 12.0 % | train only | – | **latched 2014-02-04** |
| E3b | E2 + DD guard 15 % | $484.18 | −$16 | −3 % | 38 | 34.2 | 0.95 | 15.1 % | train only | – | **latched 2014-07-31** |
| E4a | E2 + 0.5 % risk sizing | $497.93 | −$2 | −0.4 % | 1 | 0 | – | 0.4 % | – | – | 10,400 min-lot rejections |
| E4b | E2 + 1 % risk sizing | $576.44 | +$76 | +15 % | 116 | 34.5 | 1.22 | 10.2 % | trades only until 2020-02 | – | 8,224 min-lot rejections |
| E5a | E2 + regime align | $3,174.43 | +$2,674 | +535 % | 515 | 36.9 | 1.36 | 81.9 % | −112 / +288 / +636 / +1,863 | **0.01** | no |
| E5b | E2 + regime cells | $2,881.02 | +$2,381 | +476 % | 660 | 38.6 | 1.24 | 28.5 % | +741* / +398 / +764 / +477 | 0.06 | no |
| E6 | E2 + approved 3 strategies | $1,331.63 | +$832 | +166 % | 210 | 38.6 | 1.30 | 50.1 % | −102 / +441 / +730 / −238 | 0.14 | no |
| E7 | E6 + MAX3 + heat cap 5 % (pre-registered) | $961.46 | +$461 | +92 % | 132 | 40.9 | 1.35 | 37.2 % (equity) | 2 of 3 strategies quarantined by 2016–17 | 0.09 | no; **fails the pre-registered rule** |

\* E5b train is in-sample: its cells were fitted on train.

## Side and cost notes
- **BUY / SELL:** execution is symmetric after the fix (E2 onward: 100 % of exits reconcile). P/L is not
  symmetric: BUY dominates in a gold bull market (E6: BUY +$808, SELL +$24).
- **Risk per trade at 0.01 lot:** median 1.5–3 % of balance, maximum up to 46 % (E2), against the 1 % budget. See
  `RISK_SIZING_REPORT.md`.

## Recovery investigation (`recovery_research/`, analysis only)
- E3a and E3b latched early because each 0.01 trade risks about 3 % of the account. A 10 % guard trips after about
  3 losses.
- **If trading had continued after the latch (E2 path):**
  - the next 7 years lose money;
  - the low is $47.45 (2021-10-08);
  - max DD 95 %;
  - the eventual extra profit is only +$73.
- **Monte Carlo:** the guard cuts P(equity < $250) from 83 % to 1–6 %.
- **Proposed recovery design:** halted → cooldown → health review → operator approval → probation. It is a design
  only; the latch is never reset silently.

## Extra studies after the replays
- **Monthly last 5 years** (`monthly_last5y/`):
  - E6_3 lab trades, ONE, 0.01, $500 from 2022-01: final $1,758.93, max DD 33.3 %, lowest $386.83.
  - 34/60 positive months.
- **Never-seen 2004–2013:** E6_3 $500 → $1,221.60, DD 27.3 %.
- **Multi-position:**
  - Stacking every setup kills the account or drives the DD to 90 %.
  - PYRAMID_MAX3 or MAX3 with a 5 % heat cap is the only concurrency candidate.
  - See `training/multi_position/MULTI_POSITION_REPORT.md` and `STRATEGY_VALIDATION_REPORT.md`.

## Reading
- **Correct execution removed the illusion.** E1's profit was path luck from the bug.
- **Account protection** works and is essential. It cannot create an edge.
- **Strict 1 % sizing** at $500 is safe but leaves the H4 strategies untradeable (stops are too wide for the minimum
  lot).
- **Regime align (E5a)** is the only replay that beats random (p 0.01), but with an 82 % DD and a losing train
  period it fails survival.
- **E5b** has the best risk profile (DD 28.5 %) but is not significant (p 0.06), and its cells failed on the lab
  validation and forward periods.
