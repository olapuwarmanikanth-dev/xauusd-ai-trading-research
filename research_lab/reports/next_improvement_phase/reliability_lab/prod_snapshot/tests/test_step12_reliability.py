"""Step 12 (2026-12-07): full backup + restore test, status snapshot."""

import sqlite3

import pandas as pd

from xr import backup, config
from xr.db import DB
from xr.status import trader_status


def mk_root(tmp_path):
    root = tmp_path / "proj"
    (root / "knowledge").mkdir(parents=True)
    (root / "knowledge" / "a.json").write_text('{"x": 1}')
    (root / "data" / "historical" / "H1").mkdir(parents=True)
    pd.DataFrame({"a": [1, 2]}).to_parquet(root / "data" / "historical" / "H1" / "2024.parquet")
    (root / "database").mkdir()
    db = DB(root / "database" / "r.sqlite3")
    db.log("t", "hello")
    return root, db


def test_full_backup_restores_and_detects_corruption(tmp_path):
    root, db = mk_root(tmp_path)
    b = backup.full_backup(root, db, tmp_path / "bk", include_history=True)
    r = backup.restore_test(b)
    assert r["ok"] and r["parquet_opened"] == 1 and r["files"] >= 1, r
    with sqlite3.connect(b / "database.sqlite3") as c:              # tamper -> restore test must fail
        c.execute("INSERT INTO agent_logs(agent, level, message, ts_utc) VALUES ('x','INFO','y','z')")
    assert backup.restore_test(b)["ok"] is False


def test_prune_keeps_newest_only_own_folders(tmp_path):
    root, db = mk_root(tmp_path)
    dest = tmp_path / "bk"
    for n in ("full_20260101_000000", "full_20260102_000000", "full_20260103_000000"):
        (dest / n).mkdir(parents=True)
        (dest / n / "MANIFEST.json").write_text("{}")
    (dest / "full_user_folder").mkdir()                              # no manifest -> never touched
    assert backup.prune(dest, keep=2) == ["full_20260101_000000"]
    assert (dest / "full_user_folder").exists()


def test_trader_status_snapshot(tmp_path):
    s = config.load()
    # 2026-12-10: the real config now enables DEMO orders - pin the flag so the status text is tested both ways
    s = config.Settings({**s.raw, "execution": {**(s.raw.get("execution") or {}), "demo_orders_enabled": False}}, tmp_path)
    db = DB(tmp_path / "t.sqlite")
    db.insert("trade_journal", kind="closed", ref="a", ts_utc="2026-01-01", strategy="x", regime="r",
              outcome_json={"r": -1.0, "pnl_usd": -5.0}, added_utc="2026-01-01")
    db.insert("trade_journal", kind="closed", ref="b", ts_utc="2026-01-02", strategy="x", regime="r",
              outcome_json={"r": 2.0, "pnl_usd": 10.0}, added_utc="2026-01-02")
    st = trader_status(s, db)
    assert st["journal"]["closed"] == 2 and st["journal"]["pnl_usd"] == 5.0 and st["emergency_stop"] is False
    assert "disabled" in st["mode"]
    s.raw["execution"]["demo_orders_enabled"] = True
    assert "ENABLED" in trader_status(s, db)["mode"] and "LIVE_TRADING = false" in trader_status(s, db)["mode"]
