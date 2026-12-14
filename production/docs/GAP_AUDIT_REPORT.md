# Gap audit - XAUUSD AI Research agent (2026-12-07)

Scope: `<HOME>/XAUUSD_AI_RESEARCH` (research / paper only). Evidence = source code, tests
(42 passing, run 2026-12-07), database contents and reports. Documentation alone was never accepted as evidence.
Nothing was rewritten during the audit. LIVE_TRADING=false; the project contains no order code
(`tests/test_phase1.py::test_no_order_code_anywhere_in_the_project`). No 3-leg logic exists or is proposed.
The production bots (MyLwcProject, RiskEngine) are a separate project and were NOT audited here (read-only rule).

Status key: COMPLETE = implemented + verified by a test. PARTIAL = implemented but incomplete or untested in part.
MISSING = not implemented. UNVERIFIED = some code exists, no evidence that it works.

## Summary

<!-- statuses updated 2026-12-07 after the 12-step master directive; see docs/IMPLEMENTATION_REPORT.md -->
| # | Area | Status | Priority |
|---|---|---|---|
| 1 | Regime detection + volatility classes | COMPLETE (Step 7; router still fails OOS = finding, not gap) | Critical |
| 2 | News / macro event awareness | PARTIAL (FOMC/NFP auto; CPI + speeches need operator manual_events.csv) | High |
| 3 | DXY, US10Y, intermarket | COMPLETE (Step 8; context only, no lead signal) | High |
| 4 | Advanced price action + liquidity concepts | COMPLETE as rules (Step 9; no proven edge from them yet) | Medium |
| 5 | Tick-level SL/TP accuracy (ambiguous M1 bars) | COMPLETE for last ~12 months (ticks unavailable earlier -> bounds) | Critical |
| 6 | Look-ahead, leakage, selection bias, multiple testing | COMPLETE (Steps 1-2) | Critical |
| 7 | Nested walk-forward + locked OOS | COMPLETE code (Step 4); top-5 runs queued, results pending | Critical |
| 8 | Broker execution simulation | COMPLETE (Step 5) | High |
| 9 | Advanced risk controls | COMPLETE (Step 6) | High |
| 10 | Trade management + strategy conflict resolution | COMPLETE (Step 9; 2 exit rules accepted) | Medium |
| 11 | Strategy degradation + quarantine | COMPLETE (Step 10) | High |
| 12 | Demo trade feedback + controlled learning | COMPLETE paper; DEMO adapter built, OFF pending operator account choice | High |
| 13 | Doctor safety (no silent strategy / risk changes) | COMPLETE (Step 1) | High |
| 14 | Persistent state, audit logs, backups, restart recovery | COMPLETE (Step 12: full backup + restore test PASSED) | Low |

## Findings

### 1. Regime detection and volatility classification - PARTIAL (Critical)
- Source: `agents/regime_lab.py` (labels: trend up / down / range from EMA200 side + EMA50 slope + ADX>=20;
  volatility tercile from ATR% ranked over the PAST 500 H4 bars; shock = H1 range >= 3 x ATR in the last 4 h),
  `agents/analyst_agent.py::regime` (separate live regime read), `agents/validation_agent.py::regimes`.
- Evidence: `tests/test_regime_lab.py::test_past_rank_and_adx_use_no_future_values`,
  `test_domain_is_chosen_on_train_only`, `test_router_never_holds_two_positions`. Labels built for 2013-2026
  (21,379 H4 bars: range 42 %, up 31 %, down 27 %).
- Missing: no "choppy" class distinct from range (e.g. efficiency ratio); analyst and regime lab use two different
  definitions (should share one module); `validation_agent.regimes` ranks volatility WITHIN the calendar year
  (uses later months of the same year - report-only, but it is a leak and must be replaced by the causal rank);
  regime labels not yet consumed by the live analyst / decision report.
- Finding from data: the per-strategy operating domain chosen on train did NOT generalise (router validation
  0.165 R -> 0.073 R, OOS 0.325 R -> 0.059 R). Regime filtering must be validated, not assumed.

### 2. News and macroeconomic event awareness - PARTIAL (High)
- Source: `xr/data/context.py` (`fomc_dates` from federalreserve.gov statement links, `nfp_dates` rule,
  `nfp_check`), shock label in `agents/regime_lab.py`; `strategies` family `nfp_breakout`.
- Evidence: `test_nfp_rule_matches_known_release_days`; data check: the M5 bar at the rule's NFP minute was a
  >= 2.5x spike in 91.8 % of 147 months, FOMC 92.5 % of 107 meetings. FOMC 109 dates 2014-2026 stored.
- Missing: CPI dates (bls.gov refuses automated clients; not bypassed), PCE / GDP / rate decisions of other
  central banks, Fed speeches; NFP rule misses shifted releases (e.g. Dec-2024 report came 2025-01-10, rule
  says 01-03) and shutdown delays; no test for the FOMC page parser; no news blackout rule in validation.

### 3. DXY, US10Y and intermarket - PARTIAL (High)
- Source: `xr/data/mt5_feed.py::update_macro` (read-only MT5), `xr/data/context.py::synthetic_dxy` (ICE formula
  from EURUSD, USDJPY, GBPUSD, USDCAD, USDSEK, USDCHF), `fred` (DFII10 real 10y, DGS10 nominal 10y),
  `cot_gold` (CFTC managed money). Used as meta-label features in `agents/regime_lab.py::features`.
- Evidence: synthetic DXY daily-change correlation -0.967 with EURUSD and -0.427 with gold (2014-2026, 4,009 days).
  The broker symbol "USDX" (~25.6) is NOT the dollar index (correlation 0.03) - must never be used as DXY.
- Missing: tests for the loaders; silver (XAGUSD fetched, unused); intermarket features showed almost no
  predictive weight in the meta model (|coef| <= 0.1) - needs a dedicated, causal study before any rule.

### 4. Advanced price action and liquidity concepts - PARTIAL (Medium)
- Source: families `liquidity_sweep`, `fvg_retest`, `order_block`, `bos_choch`, `bos_continuation`,
  `power_of_3`, `silver_bullet`, `ote_fib`, `wyckoff_spring` (`strategies/library*.py`); `agents/playbook.py`
  (fractal structure, BOS, equal highs / lows, unfilled FVG, S/R clusters, confluence).
- Evidence: `test_every_family_has_no_look_ahead`, `test_method_learner_and_playbook`.
- Missing as explicit, testable rules: candle psychology (rejection / absorption / exhaustion), displacement,
  premium / discount and dealing range, internal vs external liquidity, inducement, failed auction, MSS distinct
  from BOS, S/R zone strength score, MTF conflict resolution. Today these exist only as words in the video method
  taxonomy (`agents/method_agent.py`).

### 5. Tick-level SL/TP accuracy - PARTIAL (Critical)
- Source: `xr/engine.py::simulate` - both SL and TP inside one M1 bar -> SL (conservative); fill at the next M1
  open after the decision time; gap through stop fills at the open.
- Evidence: `test_engine_same_bar_sl_and_tp_counts_as_sl`, `test_engine_never_fills_before_the_decision_time`.
- Missing: tick data (MT5 `copy_ticks_range`, read-only, needs the safety whitelist test updated); an optimistic
  (TP-first) companion run so both bounds are reported; a count of how many trades hit the ambiguous case.

### 6. Look-ahead, leakage, selection bias, multiple testing - PARTIAL (Critical)
- Source: look-ahead test for every family; `agents/regime_lab.py::deflated_sharpe`, `random_benchmark`;
  clean forward holdout (2026) in the regime lab.
- Evidence: `test_every_family_has_no_look_ahead`, `test_deflated_sharpe_falls_with_more_trials`. Result: all 20
  candidates FAIL the deflated Sharpe test against 4,300 optimisation trials (best DSR 0.07, need 0.95).
- Missing: DSR / random benchmark are NOT part of the validation pass rules (`agents/validation_agent.py`); no test
  for `random_benchmark`; selection bias is real - candidates were ranked with validation + OOS results, so only
  the 2026 forward period is clean; within-year volatility rank leak (see 1).

### 7. Nested walk-forward and locked OOS - PARTIAL (Critical)
- Source: `agents/optimization_agent.py::walk_forward` (anchored, re-optimises per year) - exists but has NEVER
  been run (0 `wf*` runs in `backtest_runs`); validation's `walk_forward_years` check only counts profitable years
  of ONE fixed parameter set (not nested). `optimize()` defaults to the train split but accepts any `start/end`.
- Missing: nested walk-forward inside validation; an OOS lock (optimiser must refuse dates inside validation / OOS /
  forward, with a test); a recorded "OOS viewed" counter per configuration.

### 8. Broker execution simulation - PARTIAL (High)
- Source: `xr/engine.py` (bid bars, ask = bid + max(bar spread, floor), entry / stop slippage, commission field =
  0 for MetaQuotes-Demo), `agents/validation_agent.py` cost stress (spread x2, slippage x2).
- Evidence: `test_engine_long_target_and_short_stop_with_costs`; historical per-bar spread is used.
- Missing: swap for multi-day holds (H4 trades last up to ~12 days), latency beyond the next-minute fill, broker
  stop-level / freeze-level, lot step / min lot sizing from SL distance, margin, rejected orders / requotes,
  partial fills, news-time spread widening model, limit and stop-entry order types.

### 9. Advanced risk controls - MISSING (High)
- Research project has fixed 0.01 lot and reports R at 1 % ($5). No daily / weekly loss limit, equity drawdown
  stop, exposure / open-position cap, emergency stop, consecutive-loss protection (only a simulation-only streak
  pause inside `agents/regime_lab.py::disengage`). Risk limits are not locked against change by code.

### 10. Trade management and conflict resolution - PARTIAL (Medium)
- Source: `xr/engine.py` (breakeven, trailing, partial), `agents/manage_study.py`, time exit via `max_hold`;
  one-position router in `agents/regime_lab.py::one_at_a_time`.
- Evidence: `test_engine_trade_management_breakeven_trail_partial`, `test_manage_study_runs_all_variants_or_skips_
  without_edge`, `test_router_never_holds_two_positions`. Study result: management improved all three splits in only
  25 of 157 studies.
- Missing: invalidation / momentum-fade / opposite-structure exits (each with its own backtest), opposite-signal
  conflict rules (EMA buy vs SMC sell vs H4 bearish), strategy confidence calibration.

### 11. Degradation detection and quarantine - MISSING (High)
- No rolling performance monitor, no quarantine state, no re-test path.

### 12. Demo feedback and controlled learning - MISSING (High)
- No import of demo trades, no trade journal, no plan-vs-fill comparison, no minimum-sample rule for changes.

### 13. Doctor safety - PARTIAL (High)
- Source: `agents/doctor.py`. Verified by reading: it never writes strategy code, `config/settings.toml` or risk
  values; its writes are jobs / meta rows, health reports, DB backups, process restarts.
- Evidence: `test_doctor_heals_transient_failures_parks_bugs_and_backs_up`.
- Gaps: (a) no test that ENFORCES "doctor never edits strategies / config / risk"; (b) `check_disk` deletes any
  file older than 2 days under %TEMP% when disk is low - too broad, should be limited to known caches;
  (c) `ensure_helpers` counts queued CPU jobs whose attempts are exhausted (seen 2026-12-07, job 28) - such a job
  keeps helpers "on"; (d) hot reload restarts on ANY .py change - acceptable, but should be logged as a code-change
  event with the changed files.

### 14. Persistent state, audit logs, backups, restart recovery - COMPLETE (Low)
- Source: `xr/db.py` (append-only triggers on result tables, WAL, backup / restore), scheduler job queue with
  attempts and per-worker recovery, `agent_logs`, PROGRESS.md.
- Evidence: `test_db_is_append_only_and_backs_up`, `test_helpers_take_cpu_work_only_never_steal_a_live_job_and_exit_
  when_done`, `test_decision_report_and_scheduler_controls`. Survived multiple PC restarts with 0 lost jobs.
- Small gaps: parquet market data and `knowledge/` are not in the daily backup; `jobs` table is mutable by design.

## Prioritised implementation plan (dependency order)

| Step | Work | Items | Depends on |
|---|---|---|---|
| 1 | OOS lock + optimiser refuses non-train dates; remove within-year rank leak; doctor safety test + narrow TEMP cleanup + helper count fix | 6, 7, 13 | - |
| 2 | Lucky-winner tests become validation rules (DSR + random benchmark + forward holdout), test for random benchmark | 6 | 1 |
| 3 | Optimistic vs conservative engine bound; ambiguous-bar counter; tick-data check on recent months (read-only) | 5 | - |
| 4 | Nested walk-forward inside validation | 7 | 1, 2 |
| 5 | Execution simulator: swap, latency, stop-level, lot step, sizing from SL, news spread widening, reject / partial-fill stress | 8 | 3 |
| 6 | Risk layer (research): daily / weekly loss, equity DD stop, exposure, streak pause, emergency stop; limits locked by test | 9 | 5 |
| 7 | One regime module shared by analyst + lab; choppy class; regime router re-validated with nested WF | 1 | 4 |
| 8 | News: CPI from an allowed source (or manual CSV from the operator), blackout rule tested; intermarket study | 2, 3 | 7 |
| 9 | Price-action rule library (each concept a causal, tested feature) + conflict rules + advanced exits | 4, 10 | 4 |
| 10 | Degradation monitor + quarantine + re-test | 11 | 6 |
| 11 | Demo feedback journal (read-only import), minimum-sample learning rule | 12 | 10 |
| 12 | Backup parquet + knowledge snapshots | 14 | - |

Research evidence only. No result here is a profitability claim.
