# Paper trading reliability and evidence-mode hardening: final report

**Timestamp:** 2026-12-07 18:06 UTC (23:36 IST)

**Safety state throughout:** LIVE_TRADING=false, DEMO execution disabled (`demo_orders_enabled=false`). No broker order was sent, no account was switched, and no risk limit was weakened. Every change was backed up first in `backups/2026-12-07_paper_hardening/`. No historical DB rows and no reports were deleted.

## 1. Changes

| # | Change | Why |
|---|---|---|
| 1 | **`RiskEngine(..., mode=)`**. The default mode is `"demo"`, which is the strict profile. Evidence mode applies only when the engine is built with `mode="paper"`. A demo engine ignores `evidence_mode` and always uses the deterministic [risk] profile (1 % sizing, 3 % / 6 % / 15 % halts, streak pause). Any other mode raises `RiskConfigError`. | Restricts evidence mode to PAPER. Broker execution needs a separate deterministic risk profile. |
| 2 | **`TraderAgent`** refuses a demo trader built on an evidence engine. It also refuses a RiskEngine whose mode differs from the trader's mode. `build_paper` and `main.py paper resolve` pass `mode="paper"`. | Evidence mode can never reach a broker path. |
| 3 | **`DemoBroker`**:<br>• Independent cap `MAX_LOTS_PER_ORDER = 0.10`. Orders above it are refused, never clipped. Config can only lower the cap.<br>• Starts MT5_Lab with `portable=True`. | Defence in depth (audit MEDIUM items 2 and 4). |
| 4 | **BUG FIX `DecisionEngine.calibrated()`**. The trade `direction` column clashed with the regime `direction` in the merge. **Every live signal raised AttributeError**, so the paper trader could never trade. This happened live at 18:01 UTC: one cycle error on a real asian_range_breakout signal. | Found by the E2E probe on historical bars. |
| 5 | **Signal freshness**. A strategy signal is tradable only within 20 min of its bar close (`signal_max_age_minutes`). Before this, an H4 signal stayed "current" for the whole next 4 h. The engine could then enter up to 4 h late, at a price the backtest never validated. | Found by the E2E WAIT test: a BUY was produced 1 h after the H4 close. The fix fails closed: a missed close means no trade. |
| 6 | **Corrupt or inconsistent paper snapshot**. The snapshot is sanity-checked: it must parse; balance must be finite and > 0; each position needs side, lots and a stop on the correct side. On failure:<br>• the broker stays clean;<br>• the raw text is kept in `trader_state.corrupt_snapshot_raw`;<br>• a CRITICAL `paper_snapshot_corrupt` risk event is written;<br>• entries are blocked as `snapshot-corrupt:` uncertain until `main.py paper resolve snapshot-corrupt`.<br>No crash. | Persistence must fail closed. |
| 7 | **`closed_trades()`** now carries the `regime` column. | `update_health` crashed with AttributeError when an outcome lacked it. |
| 8 | **Health wired into the paper loop.** After every M15 decision cycle `health_check()` runs:<br>• **Strategy health:** HealthAgent rules Q1–Q4 / W1 against backtest baselines. Baselines are TRAIN + VALIDATION only, never OOS. Re-evaluated only when a trade closes. This is the only path to quarantine; it is deterministic, and good trades never lift a quarantine.<br>• **Data freshness:** more than 3 h of market time without an M1 bar means stale. Weekends are excluded.<br>• **Execution health:** failed orders, slippage breaches and reconcile mismatches in 24 h; 3 or more means not ok.<br>• **Alerts:** a `health_alert` risk event and an agent-log WARNING, written only when the set of problems changes.<br>• **Daily self-review:** `review(record=True)` once per UTC day. | Requirement 4. |
| 9 | Comment on `evidence_mode` in settings.toml changed to "PAPER-ONLY". **No value changed.** | Documentation accuracy. |

## 2. Files modified

| File | Change |
|---|---|
| `xr/risk.py` | `mode` parameter; `evidence_requested` vs `evidence` |
| `agents/trader_agent.py` | Mode guards; `restore_broker` sanity checks; `uncertain` / `resolve` for snapshot-corrupt; `closed_trades` regime; `baselines`, `data_freshness`, `execution_health`, `health_check`, `daily_review`; loop wiring; `build_paper` mode |
| `agents/decision_engine.py` | `calibrated()` merge fix; `signal_max_age_minutes` |
| `execution/demo_broker.py` | Lot cap; `portable=True` |
| `main.py` | `paper resolve` builds a paper engine |
| `config/settings.toml` | Comment only |
| `tests/test_e2e_pipeline.py` | NEW, 4 tests |
| `tests/test_step6_risk.py` | +2 tests; helper takes `mode` |
| `tests/test_step11_trader.py` | +1 test; FakeMT5 `portable` |
| `tests/test_paper_continuous.py` | +10 tests |

Backups: `backups/2026-12-07_paper_hardening/` holds `decision_engine.py`, `decision_engine_before_freshness.py`, `trader_agent.py`, `risk.py`, `demo_broker.py` and `settings.toml`.

## 3. Tests

- Focused suites passed: risk, trader, paper_continuous, decision, health, E2E.
- **Full suite:** `pytest -q tests` → **150 passed, 0 failed** (49 s). Before this phase it was 133.

## 4. Signal pipeline evidence (real historical bars, temporary DB, nothing forced)

`tests/test_e2e_pipeline.py` covers the full path: parquet store → DecisionEngine (MTF, regime, scenario, conflict rules) → RiskEngine (paper) → TraderAgent → SimBroker → M1 replay → journal. The candidate is ema_stack_pullback H4 with its validated parameters.

| Case | Live decision | Plan vs backtest | Fill | Outcome after M1 replay |
|---|---|---|---|---|
| 2026-08-27 17:00 | **BUY** | entry 4614.89 vs bt 4615.65 (−0.76); stop 4542.76 = bt; 0.01 lot | ask, within slippage | SL; exit time within 2 min of bt; R ≈ bt −1.00 |
| 2026-11-03 18:00 | **SELL** | entry 3932.74 vs bt 3932.68; stop 4003.30 = bt | bid, within slippage | SL; matches bt |
| 2026-08-27 18:01 (1 h after the close) | **WAIT** (stale signal, after fix #5) | – | none | – |
| Signal bar with a $5 spread | **WAIT**: RiskEngine `spread_too_wide` | – | none; signal journaled as `missed` | – |

Also verified:
- duplicate execution of the same decision is refused;
- journal is exactly `opened` → `closed`; order status `closed`;
- regression test for the calibrated() merge bug.

Earlier probe, recorded in the summary of this session: dual_thrust H1 BUY/SELL, and WAIT for C1 news, C2 choppy and C6 against a strong trend.

**Live evidence:**
- After the restart at 18:02 UTC the paper trader took its **first trade**: SELL asian_range_breakout H4 (UNPROVEN, paper only), 0.01 lot.
- Fill 3750.81 vs plan 3750.90; stop 3858.37 ($107.47 risk at 0.01 lot); target 3327.44.
- Order `xr-paper-7`, open.

## 5. Persistence and restart

**Real restart at 18:02 UTC:**
- graceful `PAPER_STOP`, then `paper resume`;
- `restored=True`, `last_m1` continued from 17:58, 0 open;
- the 18:00 bar was decided exactly once. Its failed attempt under the old code did not mark the bar done, so it was retried once with the fixed code.

**Tests cover:**
- restart without duplicates;
- SL hit while down, journaled after restart;
- crash between submit and save → blocked;
- DB backup recovery;
- 3 kinds of corrupt snapshot → no crash, blocked, raw text kept, operator resolve;
- a broker position unknown to the orders table → `not_reconciled_after_start` → entries blocked.

## 6. Health status (18:02 UTC)

- `health_alerts = []`. Data feed ok; execution ok.
- No strategy has closed paper trades yet, so there are no strategy states.
- First daily review recorded for 2026-12-07: 0 closed, 0 critical events.

## 7. Scheduler status

- **XAU_AI_Research_Scheduler:** running, one process (pid 14580). The Doctor restarted it at 17:36 UTC after the 17:06 code-reload stop.
- **Jobs:** `scheduler_state=running`; 956 done, 0 failed. The 35 queued are video jobs waiting for internet. No duplicate queued jobs (checked by kind + payload).
- The code changed again in this phase. The Doctor will do one more graceful code-reload stop and restart. This is expected.
- **XAU_AI_PaperTrader:** Running, new pid 14572; heartbeat updating; single-instance lock.
- **XAU_AI_Doctor:** last run 23:06 IST, result 0.
- Research jobs run only through the existing scheduler. No strategy status changed: `edge_proof proven = []`, so DEMO eligibility is still empty.

## 8. Remaining blockers and ambiguities

1. **No proven strategy.** All PAPER trades are UNPROVEN-strategy evidence. DEMO would trade nothing, which is correct.
2. **No DEMO runner** (MT5 position reconcile loop). Not built, by policy.
3. **Config ambiguity (reported, not changed):** `[trader] risk_capital_usd = 500` has no effect on the PAPER evidence engine (lot fixed, money halts off). It applies only to a future demo engine.
4. **Stop distances are wide.** This trade risks $107 at 0.01 lot. The normal DEMO profile ($5 at 1 % of $500) would reject most signals (`below_min_lot_for_risk`). DEMO on this account size is effectively impossible for H4 strategies; this needs an operator decision later.
5. **News coverage is FOMC / NFP only** (no manual_events.csv). No notifications channel yet.
6. **The old LAB account <DEMO_LOGIN_3> is still saved in MT5_Lab.** Fail-closed, but it should be removed by the operator.

## 9. Is continuous PAPER genuinely operational?

**Yes, as of 18:02 UTC, with one caveat.** The loop runs unattended as a logon task with a heartbeat, single-instance lock, restore, health checks and daily review. Its decision path has now been proven to produce BUY, SELL and WAIT on real bars, and it placed its first paper trade.

The caveat: before today's fix the trader could not have traded at all (calibrated() bug). The 5 earlier "C3" WAITs were genuine no-signal bars, but **any** earlier signal would have crashed. Paper evidence therefore starts at 2026-12-07 18:02 UTC.

This proves nothing about profitability.
