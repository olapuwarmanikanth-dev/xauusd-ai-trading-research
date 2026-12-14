# Missing features and next steps (from the 2026-12-07 forensic audit)

## What blocks unattended DEMO operation
1. **No DEMO runner exists.** `DemoBroker` is never instantiated outside tests; `run_paper` uses only `SimBroker`. A demo loop (reconcile against MT5 positions, the same persistence) has to be built and tested.
2. **Evidence mode removes every money-based stop** (daily, weekly, DD, streak). This must be resolved for DEMO, for example with limits expressed in R units.
3. **No proven strategy.** In demo mode, DecisionEngine `eligible()` admits only PROVEN strategies, and `knowledge/edge_proof.json` has `proven: []`. DEMO would therefore produce 0 trades.
4. **DEMO execution is disabled** (correct, per operator policy). It needs explicit authorization.
5. **XM terminal is not installed.** The current DEMO account is MetaQuotes-Demo.

## What prevents reliable autonomous operation
- **Health / decay monitoring is not wired.** `TraderAgent.update_health()` is never called by `run_paper`, and no baselines are defined, so quarantine can never trigger live.
- **Self-review is not scheduled.** `review()` runs only from the CLI or at loop exit, with `record=False`.
- **No paper evidence yet.** 5 decisions so far, all WAIT with "C3 no eligible strategy signal"; 0 orders and 0 journal rows since 16:50 UTC. It is not verified that `DecisionEngine.signals()` fires live at all. A replay of a known historical signal bar through the live path is needed.
- **The research scheduler was stopped at audit time.** The Doctor logged a code-reload graceful stop at 17:06 UTC; the Doctor runs every 30 min and should restart it.
- **No notifications** in the research project (no Telegram or other alerts). The dashboard exists (`main.py dashboard`, port 8502) but is not running.
- **News coverage:** FOMC and NFP only; CPI and Fed speeches need `data/context/manual_events.csv` (absent).
- **Intermarket data** (DXY, yields, silver, COT) is studied but not used by the live decision.
- **Partial analysis inputs:** M5 is not used in decisions (D1 / H4 / H1 / M15 only); order blocks are not in the decision engine.

## Top 10 tasks (priority order)
1. Decide the DEMO risk policy: keep evidence mode for paper only, and add R-based daily / DD stops before any DEMO order.
2. Verify the live signal path end to end. Replay a past bar where a candidate fired and confirm a paper order appears.
3. Wire health monitoring (baselines from the backtest; `update_health` each cycle) and a daily `review(record=True)`.
4. Confirm the scheduler restarted (Doctor) and that no job failed.
5. Research for a real edge. All 20 candidates stopped at base validation. Nested WF (top 5) shows no stable edge.
6. Build the DEMO loop (positions reconcile against MT5; `portable=True`; an independent lot cap inside DemoBroker). Keep it disabled.
7. Resolve the account question: install XM, or formally adopt MetaQuotes-Demo <DEMO_LOGIN>; remove the old account <DEMO_LOGIN_3> from MT5_Lab.
8. Provide `manual_events.csv` for CPI and Fed speeches; feed intermarket context into the decision record.
9. Add notifications (paper opened / closed / halted / errors) and a running dashboard.
10. Update the stale reports (IMPLEMENTATION_REPORT Step 6, DEMO_READINESS first table, TEST_RESULTS) and remove the dead `risk_capital_usd`, or make it meaningful.
