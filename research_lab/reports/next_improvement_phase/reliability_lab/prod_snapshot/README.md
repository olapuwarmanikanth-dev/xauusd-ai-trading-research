# XAUUSD AI RESEARCH

Local, research-only XAUUSD strategy research system (8 agents, built in 8 phases). No live trading, no broker
orders, no paid AI at runtime. Independent of `MyLwcProject` (trading engine) and `xau_strategy_lab` (data source,
read-only). Progress / resume point: `PROGRESS.md`.

## Commands
```
python main.py status                     machine, data coverage, database counts
python main.py data import-lab [TF ...]   import xau_strategy_lab history (server clock -> UTC) into data/historical
python main.py data import-csv FILE TF    import an MT5 CSV export
python main.py data report                reports/data_quality.md
python main.py db backup                  database/backups/research_<UTC>.sqlite3
python -m pytest -q tests                 test suite
```

## Design (Phase 1)
- `config/settings.toml`: splits (validated: chronological, no overlap), costs, account, resource limits;
  `LIVE_TRADING=false` is enforced at every start (`xr/safety.py`).
- Data: `data/historical/<TF>/year=YYYY/part.parquet`, bar OPEN time in UTC, BID prices; read one year at a time
  (8 GB RAM). MT5 server time (EET/EEST) converted at import (`xr/clock.py`).
- Research memory: `database/research.sqlite3` (WAL). Result tables are append-only (DELETE blocked by
  triggers); online backup and safe restore (`xr/db.py`).
- Engine (`xr/engine.py`): M1 execution, ask/bid, spread floor, slippage, gap fills, SL-first in ambiguous bars,
  no fill before the decision time.
- Agent 4 (`agents/data_agent.py`): import, quality checks (`xr/data/quality.py`), provenance (sha256).

## All commands (phases 2-8)
See `python main.py` (no arguments) for the full list: video add/file, extract, develop, library register,
backtest, optimize, walkforward, validate, report, cycle, scheduler run|start|pause|resume|stop|status, dashboard.
Typical research: `python main.py cycle "donchian_breakout,ema_pullback" "H1,M15" 8` then
`python main.py scheduler run` (stop with `python main.py scheduler stop` or the dashboard).
Verification: docs/VERIFICATION.md.
