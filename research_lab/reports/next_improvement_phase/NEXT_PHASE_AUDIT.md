# NEXT improvement & validation phase: audit (2026-12-08)

## Scope and safety
- Work was done only in the isolated copy `XAUUSD_AI_RESEARCH_NEXT`.
- The production project `XAUUSD_AI_RESEARCH`, MyLwcProject and xau_strategy_lab were not modified. The production
  integrity check is in `production_integrity_check*.json`.
- There was no live trading, no DEMO execution, no broker orders and no account switching.
- Risk controls were not weakened. Latches were never silently reset. No historical data was deleted.
- Every replay starts at $500 and covers 2014-01-01 to 2026-12-07, about 24,900 decision cycles, using:
  - the production pipeline: DecisionEngine → RiskEngine → TraderAgent → SimBroker;
  - one position at a time;
  - the same costs.
- Splits:

| Split | Years | Role |
|---|---|---|
| train | 2014–2021 | fitting |
| validation | 2022–2023 | out of sample |
| oos | 2024–2025 | out of sample |
| forward | 2026 | out of sample |

## Experiments

| Id | Change vs production | Status |
|---|---|---|
| E1 | production baseline (old execution) | existing result, re-analysed |
| E2 | symmetric execution fix | done, 100-seed benchmark |
| E2q | + quarantine cooldown and revalidation lifecycle | done |
| E3a / E3b | + account DD guard 10 % / 15 % (latched) | done (latched early, by design) |
| E4a / E4b | + risk-% sizing 0.5 % / 1 % | done |
| E5a / E5b | + regime filter align / train-fitted cells | done, 100-seed benchmark |
| E6 | only ex-ante approved strategies (ema_stack_pullback H4, ema_pullback H4, atr_breakout H4) | done, 100-seed benchmark |

## Artefacts
- **Per experiment** (`experiments/<id>/report/`):
  - trades, equity and drawdown curves (CSV and SVG);
  - monthly and yearly performance;
  - strategy performance;
  - execution costs;
  - rejected trades;
  - reconciliation;
  - `verification.json`;
  - expected vs actual risk per trade: `risk_per_trade*.csv` and `risk_per_trade_summary.json`.
- **Configs:** `configs/*.json`.
- **Raw metrics:** `experiment_metrics_raw.csv`.
- **Extra studies:**
  - `recovery_research/`: DD halt vs conditional resume;
  - `entry_precision_study/`: pin-point entry;
  - `training/`: T5 exit rules;
  - `regime/` and `strategy_validation/`.

## Verification
- **Exits:** E2 and later experiments reconcile 100 % of exits with the engine.
- **Known verify flag:** "balance != 500 + sum(closed pnl)". This comes from swap rounding of a few cents. It does not
  affect trades.
- **No errors:** no traceback or exception in any experiment log.
- **Queue limits:** never more than 3 heavy jobs ran at once, and all interruptions were resumed from saved state
  (`INTERRUPTIONS.md`).

## Reports
- `EXECUTION_BUG_FIX_REPORT.md`
- `QUARANTINE_RECOVERY_REPORT.md`
- `RISK_SIZING_REPORT.md`
- `ACCOUNT_RISK_REPORT.md`
- `MARKET_REGIME_REPORT.md`
- `STRATEGY_VALIDATION_REPORT.md`
- `EXPERIMENT_COMPARISON.md`
- `FINAL_RECOMMENDATION.md`
