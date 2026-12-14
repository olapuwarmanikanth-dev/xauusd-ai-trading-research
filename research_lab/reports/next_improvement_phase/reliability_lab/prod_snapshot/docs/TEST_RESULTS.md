# Test results (2026-12-07, real run)

`python -m pytest -q tests`: **119 passed in 45.05 s** (0 failed, 0 skipped).

Update 2026-12-07 16:51 UTC (continuous paper trader + XM readiness): **130 passed in 38.40 s** = the 119 earlier tests + 11 new tests in test_paper_continuous.py.

| File | Tests | Area |
|---|---|---|
| test_phase1.py / test_phase2_8.py | earlier phases | config, safety, no order code in research modules, clock, store, engine, agents |
| test_regime_lab.py | 7 | regime lab |
| test_step1_safety.py | 6 | OOS lock, causal volatility, doctor cleanup scope |
| test_step2_stats.py | 5 | DSR, PBO, bootstrap, random benchmarks |
| test_step3_execution.py | 6 | ambiguity bounds, delay, swap, tick resolution |
| test_step4_walkforward.py | 2 | nested walk-forward, OOS view counter |
| test_step5_broker.py | 8 | broker simulator |
| test_step6_risk.py | 16 | risk engine caps / rules |
| test_step7_regime.py | 4 | unified regime |
| test_step8_context.py | 4 | calendar / context parsers (offline) |
| test_step9_price_action.py | 4 | PA rules causal, exit-rule replacement exact |
| test_step9_decision.py | 4 | as-of data, conflict rules, risk gate, audit record |
| test_step10_health.py | 7 | decay, quarantine, drift, re-validation, cell disable |
| test_step11_trader.py | 8 | paper cycle, journal, review, DEMO adapter guards (fake MT5) |
| test_step12_reliability.py | 3 | full backup restore test, tamper detection, status |

Operational checks run the same day:
- `main.py fullbackup --history`: restore test PASSED. 60 files, 138 historical parquet, 174 parquet files opened, 21 tables.
- `main.py papertrade --cycles 1`: completed. Decision WAIT (C3 no eligible signal), regime weak_up / high vol.
- `main.py doctor --no-tests`: all checks ok. Context: the manual_events.csv file is UNAVAILABLE (operator file not provided).
