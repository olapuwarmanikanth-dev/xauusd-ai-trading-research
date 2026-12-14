"""NEXT phase: controlled strategy lifecycle ACTIVE -> QUARANTINED -> COOLDOWN -> REVALIDATION -> APPROVED/REJECTED."""

import json

import numpy as np
import pandas as pd
import pytest

from agents.health_agent import HealthAgent
from agents.strategy_lifecycle import LifecycleHealth
from xr import config
from xr.db import DB

T0 = pd.Timestamp("2018-01-01", tz="UTC")
NAME = "demo_strat H4"
BASE = {"exp_r": 0.2, "std_r": 1.2, "max_dd_r": 8.0}


def lab_file(tmp_path, post_r, pre_n=60, start_post=T0 + pd.Timedelta(days=1), gap_days=5):
    rng = np.random.default_rng(1)
    pre_t = pd.date_range("2014-01-01", periods=pre_n, freq="10D", tz="UTC")
    pre = pd.DataFrame({"entry_utc": pre_t, "exit_utc": pre_t + pd.Timedelta(days=2),
                        "r": rng.choice([-1.0, 2.0], pre_n), "entry": 1300.0, "stop": 1290.0})
    post_t = pd.date_range(start_post, periods=len(post_r), freq=f"{gap_days}D")
    post = pd.DataFrame({"entry_utc": post_t, "exit_utc": post_t + pd.Timedelta(days=2), "r": post_r,
                         "entry": 1300.0, "stop": 1290.0})
    d = tmp_path / "lab"
    d.mkdir(exist_ok=True)
    pd.concat([pre, post]).to_parquet(d / "trades_demo_strat_H4.parquet")
    return d


def agent(tmp_path, post_r, stable=True, db=None, gap_days=5, **life):
    s = config.load()
    db = db or DB(tmp_path / "h.sqlite")
    return LifecycleHealth(s, db, lab_file(tmp_path, post_r, gap_days=gap_days), {NAME: stable}, life), db


def quarantine(h):
    r = np.r_[np.full(5, 1.0), np.full(8, -1.0)]               # 8 consecutive losses -> Q2
    times = pd.date_range("2017-10-01", periods=len(r), freq="3D", tz="UTC")
    return h.update(NAME, r, BASE, times=times, now=T0)


def states(db):
    return [r["state"] for r in db.query("SELECT state FROM strategy_health WHERE strategy=? ORDER BY id", (NAME,))]


def test_quarantine_goes_to_cooldown_and_blocks_trading(tmp_path):
    h, db = agent(tmp_path, np.tile([2.0, -1.0, 1.5], 20))
    out = quarantine(h)
    assert out["state"] == "COOLDOWN" and h.blocked(NAME)
    assert states(db) == ["QUARANTINED", "COOLDOWN"]
    assert h.tick(T0 + pd.Timedelta(days=30)) == {}           # no early reactivation during the cool-down
    assert h.blocked(NAME)


def test_strong_post_quarantine_evidence_is_approved_after_cooldown(tmp_path):
    post = np.tile([2.0, -1.0, 1.5, 1.0], 25)                  # 100 trades, clearly positive
    h, db = agent(tmp_path, post, gap_days=1)
    quarantine(h)
    out = h.tick(T0 + pd.Timedelta(days=120))
    assert out == {NAME: "ACTIVE"} and not h.blocked(NAME)
    assert states(db)[-4:] == ["REVALIDATION", "REVALIDATION", "APPROVED", "ACTIVE"]
    ev = json.loads(db.query("SELECT stats_json FROM strategy_health WHERE state='APPROVED'")[0]["stats_json"])["evidence"]
    assert ev["result"] == "pass" and ev["window"][0] == str(T0)  # evidence only from after the quarantine


def test_old_good_period_before_quarantine_never_counts(tmp_path):
    h, db = agent(tmp_path, np.array([]))                     # nothing after the quarantine
    quarantine(h)
    for d in (91, 200, 400, 700, 900):
        h.tick(T0 + pd.Timedelta(days=d))
    assert h.state(NAME) == "REJECTED"                         # max_wait_days without evidence -> permanent


def test_weak_evidence_is_rejected_after_max_attempts(tmp_path):
    post = np.tile([1.0, -1.0, 0.5, -0.6], 40)                 # mean ~ -0.03 R
    h, db = agent(tmp_path, post, gap_days=1)
    quarantine(h)
    for d in (91, 181, 271, 361):
        h.tick(T0 + pd.Timedelta(days=d))
    assert h.state(NAME) == "REJECTED"
    assert db.query("SELECT COUNT(*) n FROM strategy_health WHERE reason LIKE 'attempt %: fail%'")[0]["n"] == 3


def test_parameter_instability_blocks_approval(tmp_path):
    post = np.tile([2.0, -1.0, 1.5, 1.0], 25)
    h, db = agent(tmp_path, post, stable=False, gap_days=1)
    quarantine(h)
    h.tick(T0 + pd.Timedelta(days=120))
    assert h.blocked(NAME)
    ev = json.loads(db.query("SELECT stats_json FROM strategy_health WHERE reason LIKE 'attempt 1%'")[0]["stats_json"])
    assert ev["evidence"]["checks"]["parameter_stability"] is False


def test_lifecycle_survives_restart(tmp_path):
    h, db = agent(tmp_path, np.tile([2.0, -1.0, 1.5, 1.0], 25), gap_days=1)
    quarantine(h)
    db.close()
    h2, db2 = agent(tmp_path, np.tile([2.0, -1.0, 1.5, 1.0], 25), db=DB(tmp_path / "h.sqlite"), gap_days=1)
    assert h2.state(NAME) == "COOLDOWN" and h2.blocked(NAME)
    assert h2.tick(T0 + pd.Timedelta(days=120)) == {NAME: "ACTIVE"}


def test_after_approval_only_new_trades_are_judged(tmp_path):
    h, db = agent(tmp_path, np.tile([2.0, -1.0, 1.5, 1.0], 25), gap_days=1)
    quarantine(h)
    h.tick(T0 + pd.Timedelta(days=120))
    old = np.full(8, -1.0)
    old_t = pd.date_range("2017-12-01", periods=8, freq="1D", tz="UTC")
    new = np.array([1.0, -1.0])
    new_t = pd.date_range(T0 + pd.Timedelta(days=130), periods=2, freq="1D")
    res = h.update(NAME, np.r_[old, new], BASE, times=np.r_[old_t, new_t], now=T0 + pd.Timedelta(days=140))
    assert res["state"] == "ACTIVE"                            # the old streak cannot re-quarantine it


def test_no_duplicate_rows_for_a_persistent_state(tmp_path):
    s = config.load()
    db = DB(tmp_path / "b.sqlite")
    h = HealthAgent(s, db)
    r = np.full(9, -1.0)
    for _ in range(20):
        h.update(NAME, r, BASE)
    assert db.query("SELECT COUNT(*) n FROM strategy_health")[0]["n"] == 1
    assert h.blocked(NAME)
