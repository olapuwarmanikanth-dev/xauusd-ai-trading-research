"""Step 1 (2026-12-07): OOS lock, causal volatility rank, doctor safety, app-owned cleanup, disk-full recovery."""

import hashlib
import os
import time
from pathlib import Path

import pytest

from agents.optimization_agent import OptimizationAgent
from tests.test_phase2_8 import env  # noqa: F401  (shared synthetic environment fixture)
from xr import config, resources
from xr.guard import OOSLockError, assert_fit_range

REAL = Path(__file__).resolve().parents[1]
PROTECTED = ("agents", "strategies", "xr", "config")


def _hash_tree():
    h = {}
    for d in PROTECTED:
        for f in sorted((REAL / d).rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts:
                h[str(f)] = hashlib.sha256(f.read_bytes()).hexdigest()
    return h


def test_oos_lock_refuses_fitting_on_locked_splits():
    s = config.load()
    assert_fit_range(s, "2014-01-01", "2022-01-01", "t")                      # train: allowed
    assert_fit_range(s, "2014-01-01", "2024-01-01", "t")                      # train + validation: allowed
    for a, b in (("2014-01-01", "2024-06-01"), ("2024-01-01", "2025-01-01"), ("2026-02-01", "2026-03-01")):
        with pytest.raises(OOSLockError):
            assert_fit_range(s, a, b, "t")


def test_optimizer_cannot_be_pointed_at_oos(env):  # noqa: F811
    s, db, st = env
    oos_a, oos_b = s.splits["oos"]
    with pytest.raises(OOSLockError):
        OptimizationAgent(s, db).optimize("ema_cross", "H1", 2, oos_a, oos_b)
    assert not db.query("SELECT 1 FROM optimization_trials WHERE study LIKE 'ema_cross|H1|20210308%'")


def test_validation_volatility_rank_is_causal(env):  # noqa: F811
    """The old version ranked ATR among the trades of the same calendar year, so a LATER trade could change an
    earlier trade's label. Now a label depends only on bars before the entry."""
    import pandas as pd
    from agents import validation_agent as va
    s, db, st = env
    t = pd.to_datetime(["2021-02-01 10:00", "2021-02-03 10:00", "2021-02-05 10:00"], utc=True)
    tr = pd.DataFrame({"entry_utc": t, "exit_utc": t + pd.Timedelta(hours=5), "direction": [1, -1, 1],
                       "r": [1.0, -1.0, 0.5]})
    more = pd.concat([tr, pd.DataFrame({"entry_utc": pd.to_datetime(["2021-02-26 10:00"], utc=True),
                                        "exit_utc": pd.to_datetime(["2021-02-26 15:00"], utc=True),
                                        "direction": [1], "r": [3.0]})], ignore_index=True)
    calls, orig = [], va.pd.merge_asof

    def spy(left, right, **kw):
        out = orig(left, right, **kw)
        calls.append(out)
        return out
    va.pd.merge_asof = spy
    try:
        va.regimes(tr, st, "H1")
        va.regimes(more, st, "H1")
    finally:
        va.pd.merge_asof = orig
    first, second = calls
    assert first.vol_rank.round(9).tolist() == second.vol_rank.iloc[:3].round(9).tolist()


def test_doctor_cannot_modify_strategy_code_settings_or_risk(env, monkeypatch):  # noqa: F811
    from agents.doctor import Doctor
    s, db, st = env
    before = _hash_tree()
    d = Doctor(s, db)
    monkeypatch.setattr(d, "start_scheduler", lambda: None)
    monkeypatch.setattr(d, "_scheduler_pids", lambda *a: [])
    monkeypatch.setattr(resources, "disk_free_gb", lambda *_: 0.1)          # force the disk-full branch
    d.run(tests=False)
    assert _hash_tree() == before
    src = (REAL / "agents" / "doctor.py").read_text(encoding="utf-8")
    for bad in ("settings.toml", "risk_per_trade", "write_year(", "strategies/library", "TEMP\"", "pip\", \"cache"):
        assert bad not in src, bad


def test_cleanup_only_removes_old_app_owned_files_and_logs_them(env, monkeypatch, tmp_path):  # noqa: F811
    from agents.doctor import Doctor
    s, db, st = env
    old = time.time() - 10 * 86400
    own = s.root / "tmp" / "junk.bin"
    fresh = s.root / "tmp" / "fresh.bin"
    data = s.root / "hist" / "keep.parquet"
    foreign = tmp_path / "user_temp_file.txt"                               # stands for the user's %TEMP%
    for f in (own, fresh, data, foreign):
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"x" * 1000)
    for f in (own, data, foreign):
        os.utime(f, (old, old))
    monkeypatch.setenv("TEMP", str(tmp_path))
    d = Doctor(s, db)
    dry = d.cleanup(dry_run=True)
    assert dry["files"] == 1 and own.exists()                               # dry run deletes nothing
    real = d.cleanup()
    assert real["files"] == 1 and not own.exists()
    assert fresh.exists() and data.exists() and foreign.exists()
    log = (s.path("logs") / "cleanup.log").read_text(encoding="utf-8")
    assert "DRY-RUN delete" in log and "junk.bin" in log


def test_disk_full_recovery_keeps_the_doctor_running(env, monkeypatch):  # noqa: F811
    from agents.doctor import Doctor
    s, db, st = env
    monkeypatch.setattr(resources, "disk_free_gb", lambda *_: 0.0)
    d = Doctor(s, db)
    monkeypatch.setattr(d, "start_scheduler", lambda: None)
    monkeypatch.setattr(d, "_scheduler_pids", lambda *a: [])
    r = d.run(tests=False)
    assert any(c["check"] == "disk" and "low" in c["status"] for c in r["notes"])
