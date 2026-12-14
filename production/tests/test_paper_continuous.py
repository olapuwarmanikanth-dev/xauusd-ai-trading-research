"""Continuous paper trader (2026-12-07): persistence, restart, unexpected shutdown, DB recovery, controls, loop."""

import msvcrt

import numpy as np
import pandas as pd
import pytest

from agents import trader_agent as ta
from agents.trader_agent import TraderAgent
from tests.test_step11_trader import SPEC, T0, EmptyStore, FakeDE
from xr import config
from xr.broker import SimBroker
from xr.db import DB
from xr.risk import RiskEngine

PLAN = {"side": 1, "entry": 2000.2, "stop": 1995.2, "target": 2010.2, "strategy": "x H1"}


def settings(tmp_path):
    s = config.load()
    return config.Settings({**s.raw, "trader": {"min_review_trades": 2}, "risk": s.raw["risk"]}, tmp_path)


def make(tmp_path, db=None, store=None, evidence=True):
    s = settings(tmp_path)
    db = db or DB(tmp_path / "t.sqlite")
    risk = RiskEngine(s, SPEC, db, control_dir=tmp_path / "control", mode="paper")
    # these tests check paper MECHANICS (fills, exits, restart) with the 0.01-lot evidence profile they were written
    # for; since 2026-12-09 the live settings use real 1 % sizing (evidence_mode = false) - pinned here, not inherited
    risk.evidence = evidence
    br = SimBroker(SPEC, balance=500.0, slip_max=0.0)
    de = FakeDE(db)
    de.risk = risk
    tr = TraderAgent(s, db, store or EmptyStore(), de, risk, br, None, "paper")
    return tr, de, br, db


def opened(tmp_path):
    tr, de, br, db = make(tmp_path)
    br.quote(T0, 2000.0, 0.2)
    de.next = (PLAN, [])
    assert tr.cycle(T0, price=2000.2)["execution"]["ok"]
    return tr, de, br, db


def test_restart_restores_positions_and_never_duplicates(tmp_path):
    tr, de, br, db = opened(tmp_path)
    db.close()
    tr2, de2, br2, db2 = make(tmp_path, DB(tmp_path / "t.sqlite"))          # "new process"
    assert tr2.restore_broker()
    assert len(br2.positions()) == 1 and br2.balance == 500.0
    assert tr2.do_reconcile()["ok"]
    dec = {"id": 1, "plan": {**PLAN, "lots": 0.01}, "evidence": {}}
    assert tr2.execute(dec, T0)["ok"] is False                                # same decision -> refused
    from xr.broker import OrderRequest
    assert br2.submit(OrderRequest("xr-paper-1", 1, 0.01, stop=1990)).reason == "duplicate client id"
    de2.next = (PLAN, [])
    out = tr2.cycle(T0 + pd.Timedelta(minutes=15), price=2000.2)
    assert out["decision"]["action"] == "WAIT" and "max_open_positions" in out["decision"]["wait"]
    assert db2.query("SELECT COUNT(*) n FROM orders")[0]["n"] == 1


def test_stop_hit_while_down_is_journaled_after_restart(tmp_path):
    tr, de, br, db = opened(tmp_path)
    br.quote(T0 + pd.Timedelta(hours=1), 1995.0, 0.2)                          # SL hit, then crash before journal
    tr.persist()
    tr2, *_ = make(tmp_path, db)
    tr2.restore_broker()
    assert tr2.do_reconcile()["ok"]
    j = tr2.closed_trades()
    assert len(j) == 1 and j.reason.iat[0] == "SL"


def test_unexpected_shutdown_between_submit_and_save_blocks_entries(tmp_path):
    tr, de, br, db = make(tmp_path)
    db.insert("orders", client_id="xr-paper-9", decision_id=None, mode="paper", side=1, lots=0.01, entry=2000.0,
              stop=1995.0, target=2010.0, status="submitted", created_utc=str(T0))  # crash: broker never saved
    br.quote(T0, 2000.0, 0.2)
    rec = tr.do_reconcile()
    assert rec["ok"] is False and "xr-paper-9" in rec["uncertain"]
    de.next = (PLAN, [])
    out = tr.cycle(T0, price=2000.2)
    assert out["decision"]["action"] == "WAIT" and "not_reconciled_after_start" in out["decision"]["wait"]
    assert tr.resolve("xr-paper-9", "checked: never filled")
    assert tr.do_reconcile()["ok"]


def test_database_recovery_from_backup_is_consistent(tmp_path):
    tr, de, br, db = opened(tmp_path)
    b = db.backup(tmp_path / "bk")
    de.next = None
    br.quote(T0 + pd.Timedelta(hours=1), 1995.0, 0.2)
    tr.cycle(T0 + pd.Timedelta(hours=1))                                       # later activity, then DB "corrupt"
    db.close()
    DB.restore(b, tmp_path / "t.sqlite")
    tr2, de2, br2, db2 = make(tmp_path, DB(tmp_path / "t.sqlite"))
    tr2.restore_broker()
    assert len(br2.positions()) == 1 and tr2.do_reconcile()["ok"]              # backup state is self-consistent
    assert list(dict(db2.query("PRAGMA integrity_check")[0]).values())[0] == "ok"


def test_pause_and_emergency_controls(tmp_path):
    tr, de, br, db = opened(tmp_path)
    ctl = tmp_path / "control"
    ctl.mkdir(exist_ok=True)
    (ctl / "PAPER_PAUSE").write_text("x")
    de.next = (PLAN, [])
    out = tr.cycle(T0 + pd.Timedelta(minutes=15), price=2000.2)
    assert out["decision"]["action"] == "PAUSED" and len(br.positions()) == 1   # open position still managed
    (ctl / "PAPER_PAUSE").unlink()
    (ctl / "EMERGENCY_STOP").write_text("x")
    out = tr.cycle(T0 + pd.Timedelta(minutes=30), price=2000.2)
    assert out["emergency_closed"] and not br.positions()
    assert out["decision"]["action"] == "WAIT" and "emergency_stop" in out["decision"]["wait"]


# ------------------------------------------------------------ the loop itself
class M1Store(EmptyStore):
    def __init__(self, m1):
        self.m1 = m1

    def read(self, tf, start=None, end=None):
        if tf != "M1":
            return super().read(tf)
        return self.m1[self.m1.time >= pd.Timestamp(start)] if start is not None else self.m1


def m1_bars(start, n, px=2000.0):
    t = pd.date_range(start, periods=n, freq="1min", tz="UTC").astype("datetime64[us, UTC]")
    return pd.DataFrame({"time": t, "open": px, "high": px + 0.3, "low": px - 0.3, "close": px, "spread": 20})


def loop_rig(tmp_path, monkeypatch, m1):
    store = M1Store(m1)
    tr, de, br, db = make(tmp_path, store=store)
    monkeypatch.setattr(ta, "build_paper", lambda s, d: (tr, SPEC, store))
    return tr, de, br, db, store


def test_loop_heartbeat_one_decision_per_m15_and_restart_does_not_redecide(tmp_path, monkeypatch):
    now = pd.Timestamp.now(tz="UTC").floor("min")
    m1 = m1_bars(now - pd.Timedelta(minutes=30), 30)
    tr, de, br, db, store = loop_rig(tmp_path, monkeypatch, m1)
    out = ta.run_paper(tr.s, db, cycles=3, sleep_s=0, feed=lambda *a, **k: {"M1": "ok"})
    assert out["errors"] == 0 and out["cycles"] == 3
    n_dec = db.query("SELECT COUNT(*) n FROM decisions")[0]["n"]
    assert n_dec == 1                                                          # same M15 bar -> decided once
    st = tr._load()
    assert st["heartbeat_utc"] and st["status"] == "stopped" and st["last_m15"]
    ta.run_paper(tr.s, db, cycles=1, sleep_s=0, feed=lambda *a, **k: {"M1": "ok"})   # restart, no new bar
    assert db.query("SELECT COUNT(*) n FROM decisions")[0]["n"] == n_dec


def test_loop_survives_errors_and_single_instance_lock(tmp_path, monkeypatch):
    now = pd.Timestamp.now(tz="UTC").floor("min")
    tr, de, br, db, store = loop_rig(tmp_path, monkeypatch, m1_bars(now - pd.Timedelta(minutes=5), 5))

    def boom(*a, **k):
        raise ConnectionError("feed down")
    out = ta.run_paper(tr.s, db, cycles=3, sleep_s=0, feed=boom)
    assert out["errors"] == 3 and out["cycles"] == 3                          # logged, loop kept going
    assert "feed down" in (tmp_path / "logs" / "papertrade.log").read_text(encoding="utf-8")
    f = open(tmp_path / "logs" / "papertrade.lock", "a+")
    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    try:
        assert "already running" in ta.run_paper(tr.s, db, cycles=1, sleep_s=0, feed=boom)["error"]
    finally:
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        f.close()


def test_gap_with_open_position_blocks_entries_until_resolved(tmp_path, monkeypatch):
    tr, de, br, db = opened(tmp_path)
    tr.update_state(last_m1=str(pd.Timestamp("2026-03-03 10:00", tz="UTC")), last_m15="x")
    m1 = m1_bars("2026-03-03 18:00", 20)                                       # 8 h of weekday data missing
    store = M1Store(m1)
    tr.store = store
    monkeypatch.setattr(ta, "build_paper", lambda s, d: (tr, SPEC, store))
    ta.run_paper(tr.s, db, cycles=1, sleep_s=0, feed=lambda *a, **k: {"M1": "ok"})
    assert any(u.startswith("price-gap") for u in tr.uncertain())
    assert tr.do_reconcile()["ok"] is False
    tr.resolve("price-gap", "checked chart")
    assert tr.do_reconcile()["ok"]


def test_stop_file_prevents_start(tmp_path, monkeypatch):
    tr, de, br, db, store = loop_rig(tmp_path, monkeypatch, m1_bars("2026-03-03 10:00", 5))
    (tmp_path / "control").mkdir(exist_ok=True)
    (tmp_path / "control" / "PAPER_STOP").write_text("x")
    assert ta.run_paper(tr.s, db, cycles=1, sleep_s=0, feed=lambda *a, **k: {})["stopped"]


def test_market_gap_ignores_weekend():
    fri = pd.Timestamp("2026-03-06 20:50", tz="UTC")
    assert not ta._market_gap(fri, pd.Timestamp("2026-03-08 22:05", tz="UTC"))
    assert ta._market_gap(pd.Timestamp("2026-03-03 10:00", tz="UTC"), pd.Timestamp("2026-03-03 18:00", tz="UTC"))


def test_mt5_readiness_script_is_read_only():
    import re
    from pathlib import Path
    text = (Path(__file__).resolve().parents[1] / "scripts" / "mt5_readiness.py").read_text(encoding="utf-8")
    calls = set(re.findall(r"mt5\.(\w+)\(", text))
    assert calls <= {"initialize", "terminal_info", "account_info", "symbol_info", "symbol_select", "symbol_info_tick",
                     "last_error", "shutdown"}, calls
    assert "order_send" not in text and "positions_get" not in text and "mt5.login" not in text


def test_large_demo_balance_is_traded_as_a_500_account(tmp_path):
    tr, de, br, db = make(tmp_path)
    tr.s.raw["trader"] = {"risk_capital_usd": 500}
    br.balance = 100000.0
    br.quote(T0, 2000.0, 0.2)
    rs = tr.risk_state(T0)
    assert rs.equity == 500.0 and rs.balance == 500.0                    # $100k account seen as $500
    de.next = (PLAN, [])
    out = tr.cycle(T0, price=2000.2)
    assert out["execution"]["lots"] == 0.01                               # $5 risk, not $1,000
    br.balance = 99990.0                                                   # a $10 loss
    assert tr.risk_state(T0).equity == pytest.approx(490.0, abs=1)        # limits see -2 % of $500
    tr.s.raw["trader"] = {"risk_capital_usd": 500}
    br2 = SimBroker(SPEC, balance=300.0)                                   # smaller real account: never inflated
    tr.broker = br2
    tr.update_state(capital_baseline=300.0)
    assert tr.risk_state(T0).equity == 300.0


# ------------------------------------------------------------ 2026-12-07 hardening: corrupt / inconsistent records
@pytest.mark.parametrize("raw", ["{not json", '{"balance": "nan", "n": 0}', '{"balance": 500, "n": 1, "positions": '
                                 '[{"ticket": "1", "client_id": "x", "side": 1, "lots": 0.01, "entry": 2000, '
                                 '"stop": 2005, "target": 2010}]}'])
def test_corrupt_snapshot_never_crashes_and_blocks_entries(tmp_path, raw):
    tr, de, br, db = opened(tmp_path)
    with db.tx() as c:
        c.execute("UPDATE paper_broker SET snapshot_json = ? WHERE mode = 'paper'", (raw,))
    tr2, de2, br2, db2 = make(tmp_path, db)
    assert tr2.restore_broker() is False                                         # no crash, no guess
    assert br2.positions() == [] and br2.balance == 500.0                        # clean broker, nothing half-loaded
    st = tr2._load()
    assert st["snapshot_corrupt"] and st["corrupt_snapshot_raw"] == raw          # raw text kept for the operator
    assert db2.query("SELECT COUNT(*) n FROM risk_events WHERE rule='paper_snapshot_corrupt'")[0]["n"] == 1
    br2.quote(T0 + pd.Timedelta(minutes=15), 2000.0, 0.2)
    de2.next = (PLAN, [])
    out = tr2.cycle(T0 + pd.Timedelta(minutes=15), price=2000.2)
    assert out["decision"]["action"] == "WAIT" and "execution" not in out          # entries blocked
    ref = next(u for u in tr2.uncertain() if u.startswith("snapshot-corrupt"))
    assert tr2.resolve(ref)
    assert not any(u.startswith("snapshot-corrupt") for u in tr2.uncertain())


def test_inconsistent_records_block_entries(tmp_path):
    """Broker holds a position the orders table never recorded -> not reconciled -> no new entries."""
    tr, de, br, db = make(tmp_path)
    br.quote(T0, 2000.0, 0.2)
    from xr.broker import OrderRequest
    assert br.submit(OrderRequest("ghost", 1, 0.01, stop=1995.0, target=2010.0)).ok
    rec = tr.do_reconcile()
    assert rec["ok"] is False and rec["unknown_at_broker"] == ["ghost"]
    de.next = (PLAN, [])
    out = tr.cycle(T0, price=2000.2)
    assert out["decision"]["action"] == "WAIT" and "execution" not in out
    assert "not_reconciled_after_start" in out["decision"]["wait"]


# ------------------------------------------------------------ 2026-12-07 hardening: health wired into the loop
def health_rig(tmp_path):
    from agents.health_agent import HealthAgent
    tr, de, br, db = make(tmp_path)
    tr.health = HealthAgent(tr.s, db)
    tr._baselines = {"x H1": {"exp_r": 0.2, "std_r": 1.5, "max_dd_r": 3.0, "n": 200}}
    return tr, db


def close_rows(db, n, r=-1.0, name="x H1"):
    for i in range(n):
        db.insert("trade_journal", kind="closed", ref=f"c{i}", ts_utc=str(T0), strategy=name, regime="up/normal",
                  plan_json={}, outcome_json={"r": r, "pnl_usd": r * 10, "win": int(r > 0), "reason": "SL",
                                              "confidence": 0.4}, added_utc=str(T0))


def test_baselines_use_train_and_validation_only():
    from agents.trader_agent import TraderAgent
    lab = config.load().root / "data" / "processed" / "regime_lab" / "trades_ema_stack_pullback_H4.parquet"
    if not lab.exists():
        pytest.skip("regime lab not present")
    tr = TraderAgent(config.load(), None, None, None, None, None)
    b = tr.baselines()["ema_stack_pullback H4"]
    t = pd.read_parquet(lab)
    assert b["n"] == int((pd.to_datetime(t.entry_utc, utc=True) < pd.Timestamp("2024-01-01", tz="UTC")).sum())
    assert b["max_dd_r"] > 0 and b["std_r"] > 0


def test_health_quarantine_is_deterministic_and_alerts_once(tmp_path):
    tr, db = health_rig(tmp_path)
    close_rows(db, 8)                                                        # 8 R drawdown > 1.5 x 3 R, streak 8
    out = tr.health_check(T0, T0 - pd.Timedelta(minutes=1))
    assert out["strategies"]["x H1"] == "QUARANTINED" and tr.health.state("x H1") == "QUARANTINED"
    assert "strategy x H1 QUARANTINED" in out["alerts"]
    tr.health_check(T0 + pd.Timedelta(minutes=15), T0 + pd.Timedelta(minutes=14))   # same problem -> no new alert
    assert db.query("SELECT COUNT(*) n FROM risk_events WHERE rule='health_alert'")[0]["n"] == 1
    n_hist = len(tr.health.history("x H1"))
    tr.health_check(T0 + pd.Timedelta(minutes=30), T0 + pd.Timedelta(minutes=29))    # no new trade -> no re-write
    assert len(tr.health.history("x H1")) == n_hist
    close_rows(db, 3, r=2.0, name="x H1")                                    # good trades never lift a quarantine
    assert tr.health_check(T0 + pd.Timedelta(hours=1), T0)["strategies"]["x H1"] == "QUARANTINED"


def test_small_sample_does_not_quarantine(tmp_path):
    tr, db = health_rig(tmp_path)
    close_rows(db, 3)
    assert tr.health_check(T0, T0)["strategies"]["x H1"] == "ACTIVE" and tr.health_check(T0, T0)["alerts"] == []


def test_data_freshness_and_execution_health_alerts(tmp_path):
    tr, db = health_rig(tmp_path)
    tue = pd.Timestamp("2026-03-03 15:00", tz="UTC")
    assert tr.data_freshness(tue, tue - pd.Timedelta(hours=1))["ok"]
    assert not tr.data_freshness(tue, tue - pd.Timedelta(hours=5))["ok"]                # 5 h of market time
    sun = pd.Timestamp("2026-03-08 22:30", tz="UTC")
    assert tr.data_freshness(sun, pd.Timestamp("2026-03-06 20:59", tz="UTC"))["ok"]      # weekend is not stale
    out = tr.health_check(tue, tue - pd.Timedelta(hours=5))
    assert any(a.startswith("data stale") for a in out["alerts"])
    for _ in range(3):
        tr.risk._event("order_failed", "WARNING", {"x": 1}, tue)
    out = tr.health_check(tue, tue)
    assert not out["execution"]["ok"] and any(a.startswith("execution") for a in out["alerts"])
    assert tr.health_check(tue + pd.Timedelta(days=2), tue + pd.Timedelta(days=2))["execution"]["ok"]   # 24 h window


def test_daily_review_recorded_once_per_day(tmp_path):
    tr, db = health_rig(tmp_path)
    assert "closed" in tr.daily_review(T0)
    assert tr.daily_review(T0 + pd.Timedelta(hours=3)) == {}
    assert "closed" in tr.daily_review(T0 + pd.Timedelta(days=1))
    assert db.query("SELECT COUNT(*) n FROM trade_journal WHERE kind='review'")[0]["n"] == 2


def test_loop_runs_health_and_daily_review(tmp_path, monkeypatch):
    from agents.health_agent import HealthAgent
    now = pd.Timestamp.now(tz="UTC").floor("min")
    tr, de, br, db, store = loop_rig(tmp_path, monkeypatch, m1_bars(now - pd.Timedelta(minutes=30), 30))
    tr.health = HealthAgent(tr.s, db)
    out = ta.run_paper(tr.s, db, cycles=2, sleep_s=0, feed=lambda *a, **k: {"M1": "ok"})
    assert out["errors"] == 0
    st = tr._load()
    assert st["health_utc"] and st["last_review_day"] == str(now.date()) and "health" in st
    assert db.query("SELECT COUNT(*) n FROM trade_journal WHERE kind='review'")[0]["n"] == 1



def test_aborted_start_never_wipes_the_broker_snapshot(tmp_path, monkeypatch):
    """2026-12-10 D1 production incident: PAPER_STOP present -> start refused -> the saved position must survive."""
    tr, de, br, db = opened(tmp_path)
    tr.persist()
    before = db.query("SELECT snapshot_json FROM paper_broker")[0]["snapshot_json"]
    assert "xr-paper-1" in before
    tr2, de2, br2, db2 = make(tmp_path, db)                      # new process, broker not restored yet
    store = M1Store(m1_bars(pd.Timestamp.now(tz="UTC").floor("min") - pd.Timedelta(minutes=5), 5))
    monkeypatch.setattr(ta, "build_paper", lambda s, d: (tr2, SPEC, store))
    (tmp_path / "control").mkdir(exist_ok=True)
    (tmp_path / "control" / "PAPER_STOP").write_text("x")
    out = ta.run_paper(tr2.s, db, cycles=1, sleep_s=0, feed=lambda *a, **k: {"M1": "ok"})
    assert out.get("stopped") is True
    assert db.query("SELECT snapshot_json FROM paper_broker")[0]["snapshot_json"] == before
