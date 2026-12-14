# Updated progress (2026-12-07 18:47 UTC)

## Done (2026-12-07)

1. Forensic audit and five audit reports (`docs/audit_2026-12-07/`).
2. Paper hardening:
   - evidence mode restricted to PAPER;
   - DemoBroker lot cap 0.10 and portable start;
   - `calibrated()` crash fix;
   - signal freshness (20 min);
   - corrupt-snapshot handling;
   - health monitoring and daily review wired in.
3. Trading philosophy audit (`docs/TRADING_PHILOSOPHY_VALIDATION.md`).
4. R1, the validated `max_hold` expiry, and R2, the −0.5 R exit switched off for bos_choch H4 and ichimoku H4 (`docs/R1_R2_IMPLEMENTATION_REPORT.md`).
5. **Final execution parity (this phase):**
   - SimBroker SL/TP/gap/ambiguity/spread/slippage now match `xr/engine.simulate`: 186 of 186 real-history trades exact; 11 of 11 live-pipeline exits exact.
   - Fixed entry slippage.
   - Swap per rollover.
6. Duplicate-signal guard; invalid-data guard; local notifications; intermarket information recorded with each decision; paper evidence statistics.
7. Tests: 184 collected, 184 passed. Paper trader restarted at 18:40:48 UTC on the parity code. xr-paper-7 is preserved and excluded from evidence.

## Preserved research

All counts were checked read-only in this phase:
- `backtest_runs` 9,121;
- `trades` 426,886;
- `validations` 3,003;
- `edge_proofs` 20;
- `walkforward_runs` 35;
- 174 parquet files under `data/`. The figure of 138 quoted in the directive likely used a narrower folder scope. Nothing was deleted.

`edge_proof proven = []`: **0 of 20 strategies are proven.**

## Next (in order)

1. Let PAPER collect parity-model evidence. Only trades with `exec_model = backtest_parity_v1` count. No conclusion is possible before at least 100 valid trades per strategy, and then only through the proof pipeline.
2. Operator to supply CPI and other event dates (`data/context/manual_events.csv`) or name a data source.
3. Operator decision on remote notifications (credentials) and on whether to run the dashboard.
4. Operator decision on xr-paper-7: leave it as is (the default) or close it manually.
5. Research for a real edge continues through the scheduler only. Nothing is enabled for DEMO.
