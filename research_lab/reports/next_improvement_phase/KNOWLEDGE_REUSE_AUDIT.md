# Knowledge reuse audit (2026-12-09)

**Purpose:** avoid redoing finished work and avoid waiting for data we already have.
**Method:** the old project (MyLwcProject) was read **read-only**: `docs/RESUME_V7.md` and `data/research/*/REPORT.md`.
Nothing was run or changed there.

## Already available: no new computation needed

| Need | Already available | Where |
|---|---|---|
| Agent analysis for every cycle (Phase A) | 24,902 cycles and 43,473 signals, extracted from the E4a DB in 16 s | `data/processed/analysis_cache/` |
| Labelled training data for T1 (outcome of every strategy signal) | ~24,700 lab trades of 20 strategies with as-of regime and R outcome, 2014–2026 | `strategy_validation/lab_trades_with_asof_regime.csv` |
| Exit study (T5) | our T5 study, plus old project 7a and `breakeven_12y`: BE and resistance-TP rejected 0/9; trailing 1.5R is the only candidate | `training/t5_*`, old `data/research/breakeven_12y`, `s3_be_resistance` |
| Pin-point / FVG limit entry | our entry study, plus old project 8e: FVG CE limit entry rejected (adverse selection; limits fill the losers) | `entry_precision_study/`, old RESUME 8e |

## Already answered by the old project: do NOT re-test

| Idea (from our plan) | Old project result | Decision |
|---|---|---|
| Scalp, M15 zone + M1 trigger (attempt-2 option c) | 6z A_PULLBACK: PF 0.75, −$444; EMA sweep 0/25 combinations; every period negative | drop |
| Scalp, kill-zone / London-NY open (option a) | 6z C_ORB plus the `open_breakout_*` studies: negative | drop |
| Scalp, liquidity sweep reclaim | `sweep_reclaim`: 0/12 positive years, PF 0.79–0.84 | drop (matches our T2 attempt 1) |
| Scalp, $5 TP / no TP | 7c 0/15; 7d 0/9 | drop |
| Scalp gross edge at all | 6z zero-cost diagnostic: PF 0.91–1.12 even with no costs, so no gross edge; costs of ~$0.45–0.55 per trade kill it | **scalping family closed**; only the T1 filter on its setups could still be tried, at low priority |
| Indicator filters (EMA10/21, BB, MACD, Fib OTE, Stoch, RSI) | 8l: no credible gain | drop |
| COT filter | 8k: no gain | drop |
| Order flow | 8j: true order flow is impossible (real_volume = 0); the proxy is mixed | drop |

## Old-project findings that are useful inputs

- **ADX ≥ 20** reduced DD by 25–40 % consistently in all three old strategies (S3 DD 39.8 → 23.9 %), at a cost of
  20–45 % of 2024–26 profit. It is a strong prior. Use it as a T1 feature and test it on the agent strategies.
- **News blackout is still untested.** The old "no effect" result is INVALID: in 6z the calendar history was
  converted as server time, so news times were 2–3 h early.
  - T4 must verify the timezone of `data/context/calendar.parquet` first.
  - `cpi_impact` exists in the old project; read it before T4.
- **Candidate strategies with 12-year evidence:**
  - S3 (SMC session): 2015–26 +$258, DD 39.8 %; with ADX, DD 23.9 %. The 2015–23 period was −$90.
  - M5: +$548, DD 57 %.
  - `s3_m5_entry`: $500 → $1,221, DD 12 % (2024–26 data).
  - `asian_window` START_1030_IST: PASS.
  - Caveat: like our agent, their profit is concentrated in 2024–26. Adding them requires porting the code read-only
    into the research copy and validating with the same splits.
- **Live forward paper ledgers** (Oct–Dec 2026) of S3, M5 and scalp exist in the old project. They are real forward
  evidence and can be read read-only.
- **Tick data:** only recent ticks are available (none before 2024-12). The hourly median spread model of the old
  project is the better cost model.

## Plan changes (time saved)

| Item | Before | Now |
|---|---|---|
| Phase A analysis cache | 6–7 h recompute | **done in 16 s** (reused) |
| T1 labelling of 43k signals on M1 | ~2 h | **0**: use the existing lab trades (already labelled) |
| Scalp attempt 2 (a, c) | 3–4 h | **0**: already answered (negative) |
| More exit / BE work (T5) | 1–2 h | trailing 1.5R check only |
| Phase B simulator | 4–5 h now | **deferred** until T1 shows an out-of-sample edge |
| Indicator / COT / order-flow filters | – | not repeated |

**New order:**
1. T1 meta-filter on the lab trades, with ADX, regime, session and cached-analysis features. Walk-forward: train
   2014–21, then test on later splits.
2. T4 news, after the calendar timezone check.
3. Review S3 / M5 / `asian_window` as pool candidates (read-only port).
4. Phase B and one final replay, only for a validated combination.
