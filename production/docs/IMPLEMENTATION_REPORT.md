# Implementation report: master directive, Steps 1 to 12 (2026-12-07)

This is a PAPER research system. `LIVE_TRADING = false`. No broker order has been sent.
No strategy is statistically proven: agent 14 reports `proven = []` and PBO 0.429.
Nothing in this report claims profitability.

| Step | Delivered | Main files | Tests |
|---|---|---|---|
| 1 OOS lock + doctor safety | Optimiser refuses locked dates; causal volatility rank; cleanup only of app-owned files, logged; helper count fix | xr/guard.py, agents/doctor.py | test_step1_safety (6) |
| 2 Statistics | Deflated Sharpe, PBO-CSCV, bootstrap CI, random entry/direction, forward holdout; proof agent 14 | xr/stats.py, agents/proof_agent.py | test_step2_stats (5) |
| 3 Execution accuracy | Ambiguous bars flagged with conservative/optimistic bound; delay; swap with Wednesday x3; verified broker spec; tick resolution (~12 months) | xr/engine.py, xr/tickcheck.py | test_step3_execution (6) |
| 4 Nested walk-forward | Inner fit 75 %, inner validation decides trade or FLAT, outer test, single locked-OOS view counter | agents/walkforward_agent.py | test_step4_walkforward (2) |
| 5 Broker simulator | Market/limit/stop, spread widening, slippage, latency, rejects, requotes, partial fills, stops/freeze, margin, duplicates, disconnect, tighten-only stops, reconcile | xr/broker.py | test_step5_broker (8) |
| 6 Risk engine | Absolute caps in code, frozen limits, 1 %/3 %/6 %/15 %, 1 position, streak pause, spread/slippage/news/margin checks, EMERGENCY_STOP | xr/risk.py | test_step6_risk (16) |
| 7 Unified regime | One causal definition (strong/weak trend, range, choppy, volatility, expansion, abnormal) | xr/regime.py | test_step7_regime (4) |
| 8 News/intermarket | FOMC/NFP calendar, FRED yields, COT, synthetic DXY, provenance and freshness, manual events CSV | xr/data/context.py | test_step8_context (4) |
| 9 Price action + decision + exits | Explicit causal PA rules; decision engine with 13 questions, conflict rules C1-C10, risk last; 4 exit rules backtested | xr/price_action.py, agents/decision_engine.py, xr/exits.py | test_step9_* (8) |
| 10 Health/quarantine | ACTIVE/WATCH/QUARANTINED, drawdown/streak/decay/drift rules, per-regime-cell disable, re-validation needed to reactivate | agents/health_agent.py | test_step10_health (7) |
| 11 Autonomous cycle | Reconcile, manage, decide, risk, execute, journal (opened/closed/missed/review), health, Brier self-review; paper loop; gated DEMO adapter | agents/trader_agent.py, execution/demo_broker.py | test_step11_trader (8) |
| 12 Reliability | Full backup (DB + knowledge/config/context + parquet) with a restore test; Doctor checks context, MT5, risk and backup; status snapshot; dashboard tab | xr/backup.py, xr/status.py, agents/doctor.py, dashboard/app.py | test_step12_reliability (3) |

## Results the operator must know (from real runs, not estimates)
- **Edge proof:** 0 of 20 candidates pass. The best deflated Sharpe is 0.07 against 4,300 trials; the luck threshold is SR 0.31. PBO is 0.429.
- **Stage 1 (all candidates, one position):**

  | Split | Trades | Expectancy (R) | PF |
  |---|---|---|---|
  | Train | 626 | 0.18 | 1.32 |
  | Validation | 153 | 0.17 | 1.28 |
  | OOS | 154 | 0.33 | 1.56 |
  | Forward 2026 | 79 | 0.43 | 1.82 |

  These numbers are positive, but they come after heavy selection. That is why they are not "proven".
- **ODD regime router:** it made validation and OOS worse (OOS 0.33 → 0.06 R). It is not used.
- **Exit rules:** only `invalidation` (an H1 close at or below −0.5 R) improved validation AND OOS, and only for bos_choch H4 and ichimoku H4. Every other pair was rejected.
- **Intermarket:** DXY, silver and yields move with gold on the same day but do not lead it. They are used as context, never as a signal.
- **Full backup restore test:** passed (174 parquet files, 21 tables).
- **Paper cycle smoke run:** WAIT (no eligible signal).

## Still open
- **Nested walk-forward:** results for jobs 986-990 are queued; they were re-queued after a stale scheduler process.
- **CPI and Fed speeches:** these need the operator's `data/context/manual_events.csv`. bls.gov refuses automated clients, and that refusal is not bypassed.
- **DEMO order submission:** built and tested with a fake MT5, but disabled. It needs the operator to name the DEMO account.
- **Regime lab:** must be re-run with the new code (unified labels plus regime_rules).
