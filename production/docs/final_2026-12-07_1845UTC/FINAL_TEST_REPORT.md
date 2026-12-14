# Final test report

**Run:** 2026-12-07, about 18:43–18:47 UTC. Python 3.14, pytest. Every suite below was actually executed in this session; every number is copied from its output.

| # | Suite | Command | Collected | Passed | Failed | Skipped |
|---|---|---|---|---|---|---|
| 1 | SimBroker parity | `pytest -q tests/test_simbroker_parity.py` | 13 | 13 | 0 | 0 |
| 2 | R1/R2 regression | `pytest -q tests/test_r1_r2_exits.py` | 11 | 11 | 0 | 0 |
| 3 | RiskEngine + trader / DEMO adapter | `pytest -q tests/test_step6_risk.py tests/test_step11_trader.py` | 29 | 29 | 0 | 0 |
| 4 | Persistence, restart and final phase | `pytest -q tests/test_paper_continuous.py tests/test_final_phase.py` | 28 | 28 | 0 | 0 |
| 5 | End-to-end BUY/SELL/WAIT + decision | `pytest -q tests/test_e2e_pipeline.py tests/test_step9_decision.py` | 12 | 12 | 0 | 0 |
| 6 | **Full suite** | `pytest tests -q -rs` | **184** | **184** | **0** | **0** |

Full-suite runtime: 82 s. The suite had 133 tests at the start of 2026-12-07, 150 after the hardening phase and 165 after R1/R2.

## Coverage of the Part 5 pipeline cases

| Case | Test |
|---|---|
| BUY / SELL on real bars, through to the journal | `test_e2e_pipeline::test_historical_signal_trades_through_the_whole_paper_pipeline[BUY/SELL]` |
| WAIT (no signal) and stale signal | `test_no_signal_bar_waits_and_wide_spread_is_rejected` (1 h after the close → WAIT) |
| Excessive spread / risk rejection | same test (RiskEngine `spread_too_wide`); `test_step6_risk` |
| Invalid data | `test_final_phase::test_invalid_market_data_is_detected` (NaN, OHLC, duplicates, bad price) |
| Conflicting strategies | `test_step9_decision::test_opposite_signals_wait_and_record_has_13_answers` (C4) |
| Duplicate signal | `test_final_phase::test_same_strategy_signal_bar_is_never_traded_twice` |
| Duplicate decision / client id | `test_paper_continuous::test_restart_restores_positions_and_never_duplicates` |
| Restart recovery | `test_paper_continuous` restart tests; `test_simbroker_parity::test_restart_with_open_position_continues_identically`; `test_r1_r2_exits::test_expiry_survives_restart...` |
| Legacy position preserved | `test_final_phase::test_legacy_position_warned_once_even_across_restarts_and_never_closed_by_time` |
| Exit parity with the backtest | `test_simbroker_parity` (186 of 186 real-history trades); `test_e2e_pipeline` expiry and SL price parity |

## Defects found by the tests during this phase (fixed)

1. `review()` raised KeyError when no closed outcome had a `confidence` key. It is now guarded.
2. The E2E helper built its own SimBroker with old parameters, which caused a 0.10 SL difference. It now uses the production `paper_broker()`.
