"""Research memory: one SQLite file. Append-only by design - results are never overwritten; a re-run gets a new
row. Includes online backup / restore."""

import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS videos (
    id INTEGER PRIMARY KEY, video_id TEXT UNIQUE NOT NULL, url TEXT, title TEXT, channel TEXT, upload_date TEXT,
    duration_s INTEGER, language TEXT, family TEXT, status TEXT NOT NULL DEFAULT 'new', notes TEXT,
    added_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS transcripts (
    id INTEGER PRIMARY KEY, video_id TEXT NOT NULL REFERENCES videos(video_id), source TEXT NOT NULL,
    text TEXT NOT NULL, words INTEGER, added_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS strategies (
    id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, family TEXT NOT NULL, origin TEXT NOT NULL,
    source_video_id TEXT, description TEXT, added_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS strategy_versions (
    id INTEGER PRIMARY KEY, strategy_id INTEGER NOT NULL REFERENCES strategies(id), version INTEGER NOT NULL,
    spec_json TEXT NOT NULL, missing_rules_json TEXT, code_ref TEXT, added_utc TEXT NOT NULL,
    UNIQUE(strategy_id, version));
CREATE TABLE IF NOT EXISTS datasets (
    id INTEGER PRIMARY KEY, timeframe TEXT NOT NULL, source TEXT NOT NULL, broker_clock TEXT NOT NULL,
    first_utc TEXT, last_utc TEXT, rows INTEGER, sha256 TEXT, quality_json TEXT, added_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS backtest_runs (
    id INTEGER PRIMARY KEY, strategy_version_id INTEGER REFERENCES strategy_versions(id), config_json TEXT NOT NULL,
    config_hash TEXT NOT NULL, split TEXT, status TEXT NOT NULL, metrics_json TEXT, started_utc TEXT NOT NULL,
    finished_utc TEXT);
CREATE INDEX IF NOT EXISTS ix_runs_hash ON backtest_runs(config_hash);
CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL REFERENCES backtest_runs(id), entry_utc TEXT NOT NULL,
    exit_utc TEXT, direction INTEGER NOT NULL, entry REAL NOT NULL, exit REAL, stop REAL, target REAL,
    lots REAL, pnl_usd REAL, r_multiple REAL, exit_reason TEXT);
CREATE INDEX IF NOT EXISTS ix_trades_run ON trades(run_id);
CREATE TABLE IF NOT EXISTS optimization_trials (
    id INTEGER PRIMARY KEY, study TEXT NOT NULL, trial INTEGER NOT NULL, params_json TEXT NOT NULL,
    value REAL, run_id INTEGER REFERENCES backtest_runs(id), added_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS validations (
    id INTEGER PRIMARY KEY, strategy_version_id INTEGER REFERENCES strategy_versions(id), check_name TEXT NOT NULL,
    passed INTEGER NOT NULL, detail_json TEXT, added_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS failed_strategies (
    id INTEGER PRIMARY KEY, strategy_version_id INTEGER REFERENCES strategy_versions(id), reason TEXT NOT NULL,
    detail_json TEXT, added_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, path TEXT NOT NULL, summary TEXT, added_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, payload_json TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'queued',
    attempts INTEGER NOT NULL DEFAULT 0, error TEXT, created_utc TEXT NOT NULL, started_utc TEXT, finished_utc TEXT);
CREATE TABLE IF NOT EXISTS agent_logs (
    id INTEGER PRIMARY KEY, agent TEXT NOT NULL, level TEXT NOT NULL, message TEXT NOT NULL, ts_utc TEXT NOT NULL);
-- master directive (2026-12-07): additive tables only, nothing existing changes
CREATE TABLE IF NOT EXISTS edge_proofs (
    id INTEGER PRIMARY KEY, family TEXT NOT NULL, tf TEXT NOT NULL, params_json TEXT NOT NULL, passed INTEGER NOT NULL,
    checks_json TEXT NOT NULL, detail_json TEXT, added_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS walkforward_runs (
    id INTEGER PRIMARY KEY, family TEXT NOT NULL, tf TEXT NOT NULL, window TEXT NOT NULL, fit_start TEXT NOT NULL,
    fit_end TEXT NOT NULL, test_start TEXT NOT NULL, test_end TEXT NOT NULL, params_json TEXT, metrics_json TEXT,
    added_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY, ts_utc TEXT NOT NULL, mode TEXT NOT NULL, action TEXT NOT NULL, confidence REAL,
    strategy TEXT, plan_json TEXT, evidence_json TEXT NOT NULL, risk_json TEXT, added_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS risk_events (
    id INTEGER PRIMARY KEY, ts_utc TEXT NOT NULL, rule TEXT NOT NULL, severity TEXT NOT NULL, detail_json TEXT,
    added_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY, client_id TEXT UNIQUE NOT NULL, decision_id INTEGER REFERENCES decisions(id),
    mode TEXT NOT NULL, side INTEGER NOT NULL, lots REAL NOT NULL, entry REAL, stop REAL, target REAL,
    status TEXT NOT NULL, broker_ticket TEXT, detail_json TEXT, created_utc TEXT NOT NULL, updated_utc TEXT);
CREATE TABLE IF NOT EXISTS trade_journal (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, ref TEXT, ts_utc TEXT NOT NULL, strategy TEXT, regime TEXT,
    plan_json TEXT, outcome_json TEXT, review_json TEXT, added_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS trader_state (
    mode TEXT PRIMARY KEY, state_json TEXT NOT NULL, updated_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS paper_broker (
    mode TEXT PRIMARY KEY, snapshot_json TEXT NOT NULL, updated_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS strategy_health (
    id INTEGER PRIMARY KEY, strategy TEXT NOT NULL, state TEXT NOT NULL, reason TEXT, stats_json TEXT,
    added_utc TEXT NOT NULL);
"""

APPEND_ONLY = ("backtest_runs", "trades", "optimization_trials", "validations", "failed_strategies", "datasets",
               "strategy_versions", "agent_logs", "reports", "transcripts", "edge_proofs", "walkforward_runs",
               "decisions", "risk_events", "trade_journal", "strategy_health")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class DB:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(self.path, timeout=30)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.execute("PRAGMA foreign_keys=ON")
        self.con.executescript(SCHEMA)
        for table in APPEND_ONLY:                       # results are never changed or deleted in place
            self.con.execute(f"""CREATE TRIGGER IF NOT EXISTS no_delete_{table} BEFORE DELETE ON {table}
                                 BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END""")
        if "worker" not in [r[1] for r in self.con.execute("PRAGMA table_info(jobs)")]:   # helpers (2026-12-06)
            self.con.execute("ALTER TABLE jobs ADD COLUMN worker INTEGER NOT NULL DEFAULT 0")
        self.con.execute("INSERT OR IGNORE INTO meta(key, value) VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
        self.con.commit()

    @contextmanager
    def tx(self):
        try:
            yield self.con
            self.con.commit()
        except Exception:
            self.con.rollback()
            raise

    def insert(self, table: str, **values) -> int:
        cols = ", ".join(values)
        qs = ", ".join("?" for _ in values)
        vals = [json.dumps(v, default=str) if isinstance(v, (dict, list)) else v for v in values.values()]
        with self.tx() as c:
            return c.execute(f"INSERT INTO {table} ({cols}) VALUES ({qs})", vals).lastrowid

    def log(self, agent: str, message: str, level: str = "INFO") -> None:
        self.insert("agent_logs", agent=agent, level=level, message=message, ts_utc=now())

    def query(self, sql: str, params=()) -> list:
        return [dict(r) for r in self.con.execute(sql, params)]

    def counts(self) -> dict:
        tables = [r["name"] for r in self.query("SELECT name FROM sqlite_master WHERE type='table'")]
        return {t: self.query(f"SELECT COUNT(*) n FROM {t}")[0]["n"] for t in tables if t != "meta"}

    def backup(self, folder: Path) -> Path:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        if self.con.in_transaction:                   # a failed statement can leave one open -> backup would wait
            self.con.rollback()
        dest = folder / f"research_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.sqlite3"
        with closing(sqlite3.connect(dest)) as out:      # sqlite3's own `with` does not close the file
            self.con.backup(out)
        return dest

    @staticmethod
    def restore(backup_file: Path, target: Path) -> Path:
        """Copy a backup over `target` - the current file is first saved next to it (never lost)."""
        target, backup_file = Path(target), Path(backup_file)
        if target.exists():
            keep = target.with_suffix(f".before_restore_{datetime.now().strftime('%Y%m%d_%H%M%S')}.sqlite3")
            with closing(sqlite3.connect(target)) as src, closing(sqlite3.connect(keep)) as out:
                src.backup(out)
        with closing(sqlite3.connect(backup_file)) as src, closing(sqlite3.connect(target)) as out:
            src.backup(out)
        return target

    def close(self):
        self.con.close()
