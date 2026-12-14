"""2026-12-10 (operator explicit): DEMO trading - allowlist, MT5 close journaling, per-mode controls, run_demo loop.
Everything runs against a FAKE MetaTrader5 module: no terminal, no account, no order leaves the machine."""

from pathlib import Path
from types import SimpleNamespace as NS

import pandas as pd
import pytest

import agents.trader_agent as ta
from agents.health_agent import HealthAgent
from agents.trader_agent import TraderAgent
from execution.demo_broker import MAGIC, DemoBroker
from xr import config
from xr.db import DB
from xr.risk import RiskEngine

SPEC = {"trade_contract_size": 100.0, "volume_min": 0.01, "volume_step": 0.01, "volume_max": 100.0,
        "trade_stops_level": 0, "trade_freeze_level": 0, "point": 0.01}
LOGIN = 1234567  # placeholder demo login for the FAKE MT5 in tests
# 2026-07-01 12:00 UTC = 15:00 server (EET summer, UTC+3)
SERVER_15H = int(pd.Timestamp("2026-07-01 15:00").timestamp())


class FakeMT5:
    ACCOUNT_TRADE_MODE_DEMO, ACCOUNT_TRADE_MODE_REAL = 0, 2
    TRADE_ACTION_DEAL, TRADE_ACTION_SLTP, ORDER_TYPE_BUY, ORDER_TYPE_SELL = 1, 6, 0, 1
    ORDER_TIME_GTC, ORDER_FILLING_IOC, TRADE_RETCODE_DONE, POSITION_TYPE_BUY = 0, 1, 10009, 0
    DEAL_ENTRY_IN, DEAL_ENTRY_OUT, DEAL_ENTRY_OUT_BY, DEAL_TYPE_BUY, DEAL_TYPE_SELL = 0, 1, 3, 0, 1
    DEAL_REASON_SL, DEAL_REASON_TP, DEAL_REASON_SO = 4, 5, 6

    def __init__(self, mode=0, login=LOGIN):
        self.mode, self.login, self.sent, self.pos, self.deals, self.inits = mode, login, [], [], [], 0
        self.balance = 100000.0
        self.algo = True
        self.windows = []

    def initialize(self, path=None, portable=False):
        self.inits += 1
        return True

    def last_error(self): return (0, "")
    def terminal_info(self): return NS(trade_allowed=self.algo, connected=True)
    def account_info(self): return NS(trade_mode=self.mode, login=self.login, server="MetaQuotes-Demo",
                                      balance=self.balance, equity=self.balance, margin_free=self.balance)
    def positions_get(self, symbol=None): return tuple(self.pos)

    def history_deals_get(self, a, b):
        self.windows.append((a, b))
        return tuple(self.deals)

    def symbol_info_tick(self, s): return NS(bid=2000.0, ask=2000.2)

    def order_send(self, req):
        self.sent.append(req)
        return NS(retcode=10009, volume=req.get("volume", 0.0), price=req.get("price"), order=42, comment="done")


def settings(tmp_path, enabled=True, allow=("ema_stack_pullback H4",)):
    s = config.load()
    raw = {**s.raw, "execution": {"demo_orders_enabled": enabled, "demo_login": LOGIN,
                                  "terminal_path": "<MT5_TERMINAL_DIR>/terminal64.exe",
                                  "demo_strategies": list(allow)},
           "trader": {"min_review_trades": 2, "risk_capital_usd": 10000}}
    return config.Settings(raw, tmp_path)


def deal(entry, pid, comment, price, profit=0.0, reason=0, magic=MAGIC, typ=1, t=SERVER_15H, **kw):
    return NS(entry=entry, position_id=pid, comment=comment, price=price, profit=profit, reason=reason, magic=magic,
              type=typ, time=t, time_msc=t * 1000, volume=0.02, swap=kw.get("swap", 0.0),
              commission=kw.get("commission", 0.0), fee=0.0, symbol="XAUUSD")


# ------------------------------------------------------------------ allowlist (decision engine)
def test_demo_allowlist_only_listed_strategies_and_paper_unchanged(tmp_path, monkeypatch):
    from agents import regime_lab
    from agents.decision_engine import DecisionEngine
    cands = [{"family": "ema_stack_pullback", "tf": "H4", "params": {}}, {"family": "dual_thrust", "tf": "M15", "params": {}}]
    monkeypatch.setattr(regime_lab.RegimeLab, "__init__", lambda self, *a, **k: None)
    monkeypatch.setattr(regime_lab.RegimeLab, "candidates", lambda self: cands)
    s = settings(tmp_path)
    (tmp_path / "knowledge").mkdir()
    (tmp_path / "knowledge" / "edge_proof.json").write_text('{"proven": ["dual_thrust M15"]}')
    db = DB(tmp_path / "t.sqlite")
    de = DecisionEngine.__new__(DecisionEngine)
    de.s, de.db, de.health, de.cfg = s, db, None, {"allow_unproven_in_paper": False}
    demo = de.eligible("demo")
    assert [c["name"] for c in demo] == ["ema_stack_pullback H4"]          # PROVEN-but-unlisted excluded too
    assert demo[0]["status"] == "DEMO_ALLOWLIST"                            # never labelled PROVEN
    assert [c["name"] for c in de.eligible("paper")] == ["dual_thrust M15"]  # paper: proven only (Config A)
    s.raw["execution"]["demo_strategies"] = []
    assert de.eligible("demo") == []                                        # empty allowlist -> nothing trades


def test_recent_activity_is_scoped_per_mode(tmp_path):
    from agents.decision_engine import DecisionEngine
    db = DB(tmp_path / "t.sqlite")
    de = DecisionEngine.__new__(DecisionEngine)
    de.db = db
    db.insert("trade_journal", kind="closed", ref="xr-paper-7", ts_utc="2026-07-01 11:00:00+00:00", strategy="x",
              regime=None, plan_json=None, outcome_json={"r": -1.0, "side": -1, "reason": "SL"}, added_utc="x")
    db.insert("decisions", ts_utc="2026-07-01 10:00:00+00:00", mode="paper", action="SELL", confidence=0.5,
              strategy="x", plan_json=None, evidence_json={}, added_utc="x")
    now = pd.Timestamp("2026-07-01 12:00", tz="UTC")
    assert de.recent_activity(now, "demo") == {"trades_today": 0, "last_loss_utc": None, "last_loss_side": None,
                                               "last_loss_reason": None}
    p = de.recent_activity(now, "paper")
    assert p["trades_today"] == 1 and p["last_loss_reason"] == "SL"
    assert de.recent_activity(now)["trades_today"] == 1                      # legacy all-modes call unchanged


# ------------------------------------------------------------------ DemoBroker: history, magic, reconnect
def test_closed_records_from_mt5_history_with_costs_reason_and_utc(tmp_path):
    m = FakeMT5()
    b = DemoBroker(settings(tmp_path), SPEC, mt5=m)
    m.deals = [deal(0, 7, "xr-demo-11", 2000.0, typ=1, commission=-0.4),
               deal(1, 7, "[sl 2010.00]", 2010.0, profit=-20.0, reason=4, typ=0, swap=-1.1),
               deal(0, 8, "manual", 1990.0, magic=0),                       # not ours (manual)
               deal(1, 8, "", 1995.0, profit=10.0, magic=0)]
    rec = b.closed
    assert len(rec) == 1
    r = rec[0]
    assert r["client_id"] == "xr-demo-11" and r["side"] == -1 and r["reason"] == "SL"
    assert r["pnl_price"] == -20.0 and r["pnl"] == -21.5 and r["costs"] == -1.5
    assert str(r["time"]) == "2026-07-01 12:00:00+00:00"                      # server 15:00 EEST -> 12:00 UTC
    m.deals = [deal(0, 9, "xr-demo-12", 2000.0), deal(1, 9, "close EXPIRE", 1999.0, profit=1.0, reason=3)]
    assert b.closed[0]["reason"] == "EXPIRE"
    m.deals = None
    m.history_deals_get = lambda a, b_: None
    with pytest.raises(ConnectionError):                                      # never journal from a guess
        b.closed


def test_positions_ignore_foreign_magic_and_duplicate_window_covers_server_time(tmp_path):
    m = FakeMT5()
    b = DemoBroker(settings(tmp_path), SPEC, mt5=m)
    m.pos = [NS(ticket=1, comment="xr-demo-1", type=0, volume=0.01, price_open=2000.0, sl=1990.0, tp=2020.0,
                time=SERVER_15H, swap=0.0, magic=MAGIC),
             NS(ticket=2, comment="manual", type=1, volume=0.05, price_open=2000.0, sl=0.0, tp=0.0,
                time=SERVER_15H, swap=0.0, magic=0)]
    ps = b.positions()
    assert [p.client_id for p in ps] == ["xr-demo-1"] and str(ps[0].open_time) == "2026-07-01 12:00:00+00:00"
    b._already_sent("zzz")
    a, z = m.windows[-1]
    assert z - pd.Timestamp.now(tz="UTC").to_pydatetime() > pd.Timedelta(hours=20)   # server-time deals included


def test_reconnect_reruns_every_guard(tmp_path):
    m = FakeMT5()
    b = DemoBroker(settings(tmp_path), SPEC, mt5=m)
    assert b.reconnect()["login"] == LOGIN and m.inits == 1
    assert b.reconnect() and m.inits == 2                                     # re-attached after the feed's shutdown
    m.mode = m.ACCOUNT_TRADE_MODE_REAL
    from execution.demo_broker import DemoGuardError
    with pytest.raises(DemoGuardError, match="NOT demo"):
        b.reconnect()
    m.mode, m.login = 0, 123
    with pytest.raises(DemoGuardError, match="not the approved"):
        b.reconnect()
    m.login, m.algo = LOGIN, False                                          # Algo Trading button OFF
    with pytest.raises(DemoGuardError, match="Algo Trading"):
        b.reconnect()
    assert b.submit(__import__("xr.broker", fromlist=["x"]).OrderRequest("c", 1, 0.01, stop=1990.0)).status == "refused"
    assert not m.sent


# ------------------------------------------------------------------ trader in DEMO mode
class FakeDE:
    def __init__(self, db):
        self.db, self.next, self.calls = db, None, []

    def decide(self, now, mode, risk_state, price, spread):
        self.calls.append({"mode": mode, "price": price, "spread": spread, "rs": risk_state})
        plan = self.next
        action = "WAIT"
        if plan:
            a = self.risk.approve(plan, risk_state)
            if a.ok:
                plan, action = {**plan, "lots": a.lots}, ("BUY" if plan["side"] == 1 else "SELL")
            else:
                plan = None
        i = self.db.insert("decisions", ts_utc=str(now), mode=mode, action=action, confidence=0.6,
                           strategy=(plan or {}).get("strategy"), plan_json=plan, evidence_json={}, added_utc="x")
        return {"id": i, "action": action, "plan": plan, "wait": [] if plan else ["C3 test wait"], "confidence": 0.6,
                "evidence": {"1_market_condition": {"label": "x"}, "6_matching_strategies": {"signals_now": []}}}


class BarStore:
    def __init__(self):
        self.m1 = pd.DataFrame({"time": [pd.Timestamp.now(tz="UTC").floor("min") - pd.Timedelta(minutes=1)],
                                "close": [2000.0], "spread": [20]})

    def read(self, tf, start=None, end=None):
        if tf == "M1":
            return self.m1
        return pd.DataFrame({"time": pd.Series([], dtype="datetime64[us, UTC]"), "close": []})


def demo_rig(tmp_path, enabled=True):
    s = settings(tmp_path, enabled)
    s.raw["risk"] = config.load().raw["risk"]
    db = DB(tmp_path / "t.sqlite")
    m = FakeMT5()
    br = DemoBroker(s, SPEC, mt5=m)
    risk = RiskEngine(s, dict(SPEC, volume_max=br.max_lots), db, control_dir=tmp_path / "control", mode="demo")
    de = FakeDE(db)
    de.risk = risk
    tr = TraderAgent(s, db, BarStore(), de, risk, br, HealthAgent(s, db), "demo", state_dir=tmp_path / "trader")
    return tr, de, m, db, s


PLAN = {"side": -1, "entry": 2000.1, "stop": 2030.0, "target": 1920.0, "strategy": "ema_stack_pullback H4",
        "expire": "2099-01-01 00:00:00+00:00", "signal_close": "2026-07-01 08:00"}


def test_demo_risk_is_deterministic_not_evidence_and_controls_are_separate(tmp_path):
    tr, de, m, db, s = demo_rig(tmp_path)
    assert tr.risk.mode == "demo" and tr.risk.evidence is False
    (tmp_path / "control").mkdir(exist_ok=True)
    tr.control = tmp_path / "control"
    (tr.control / "PAPER_STOP").write_text("x")
    assert tr.control_flags() == {"paused": False, "stopped": False, "emergency": False}   # paper files != demo
    (tr.control / "DEMO_PAUSE").write_text("x")
    (tr.control / "EMERGENCY_STOP").write_text("x")
    assert tr.control_flags() == {"paused": True, "stopped": False, "emergency": True}     # emergency is shared


def test_demo_open_then_sl_at_broker_is_journaled_from_history(tmp_path):
    tr, de, m, db, s = demo_rig(tmp_path)
    tr.control = tmp_path / "control"
    de.next = PLAN
    now = pd.Timestamp.now(tz="UTC")
    out = tr.cycle(now, price=2000.1, spread=0.2)
    assert out["execution"]["ok"], out
    req = m.sent[-1]
    assert req["type"] == m.ORDER_TYPE_SELL and req["sl"] == 2030.0 and req["magic"] == MAGIC
    # virtual $10k at 1 % = $100 budget / ($29.9 x 100) -> 0.03 lot (never the $100k demo balance)
    assert req["volume"] == pytest.approx(0.03)
    cid = req["comment"]
    m.pos = [NS(ticket=42, comment=cid, type=1, volume=0.03, price_open=2000.0, sl=2030.0, tp=1920.0,
                time=SERVER_15H, swap=0.0, magic=MAGIC)]
    de.next = None
    assert tr.cycle(now, price=2000.0, spread=0.2)["reconcile"]["ok"]
    m.pos = []                                                               # SL hit at the broker
    m.deals = [deal(0, 42, cid, 2000.0, typ=1), deal(1, 42, "[sl 2030.00]", 2030.0, profit=-90.0, reason=4, typ=0)]
    rec = tr.cycle(now, price=2030.0, spread=0.2)["reconcile"]
    assert rec["ok"] and rec["missing_at_broker"] == []
    j = db.query("SELECT outcome_json FROM trade_journal WHERE kind='closed' AND ref=?", (cid,))
    assert j and '"reason": "SL"' in j[0]["outcome_json"]
    assert db.query("SELECT status FROM orders WHERE client_id=?", (cid,))[0]["status"] == "closed"
    assert tr._load()["consecutive_losses"] == 1


def test_demo_missing_close_record_stays_unknown_and_blocks(tmp_path):
    tr, de, m, db, s = demo_rig(tmp_path)
    tr.control = tmp_path / "control"
    de.next = PLAN
    now = pd.Timestamp.now(tz="UTC")
    cid = None
    assert tr.cycle(now, price=2000.1, spread=0.2)["execution"]["ok"]
    cid = m.sent[-1]["comment"]
    de.next = None
    rec = tr.cycle(now, price=2000.0, spread=0.2)["reconcile"]             # gone, no history -> never guessed
    assert not rec["ok"] and cid in rec["uncertain"]


# ------------------------------------------------------------------ run_demo loop
def test_run_demo_disabled_never_starts(tmp_path, monkeypatch):
    tr, de, m, db, s = demo_rig(tmp_path, enabled=False)
    monkeypatch.setattr(ta, "build_demo", lambda *a, **k: (tr, SPEC, tr.store))
    out = ta.run_demo(s, db, cycles=1, sleep_s=0, feed=lambda *a, **k: {"M1": {}})
    assert out.get("error") == "demo_orders_enabled is false" and not m.sent and tr._load() == {}


def test_run_demo_cycles_guard_refusal_and_stop(tmp_path, monkeypatch):
    tr, de, m, db, s = demo_rig(tmp_path)
    tr.control = tmp_path / "control"
    tr.control.mkdir(exist_ok=True)
    monkeypatch.setattr(ta, "build_demo", lambda *a, **k: (tr, SPEC, tr.store))
    out = ta.run_demo(s, db, cycles=2, sleep_s=0, feed=lambda *a, **k: {"M1": {}})
    st = tr._load()
    assert out["errors"] == 0 and len(out["decisions"]) == 1                 # one M15 bar -> one decision
    assert de.calls[-1]["mode"] == "demo" and de.calls[-1]["price"] == pytest.approx(2000.1)
    assert st["status"] == "stopped" and st["guard"] == "ok" and st["virtual"]["balance"] == 10000.0
    m.mode = m.ACCOUNT_TRADE_MODE_REAL                                        # account switched -> refuse, no trade
    st0 = len(de.calls)
    tr.update_state(last_m15=None)
    ta.run_demo(s, db, cycles=2, sleep_s=0, feed=lambda *a, **k: {"M1": {}})
    assert len(de.calls) == st0 and not m.sent
    notes = (tmp_path / "logs" / "notifications.jsonl").read_text(encoding="utf-8")
    assert notes.count('"demo_guard_refused"') == 1                          # one alert per refusal streak
    (tr.control / "DEMO_STOP").write_text("x")
    assert ta.run_demo(s, db, cycles=2, sleep_s=0, feed=lambda *a, **k: {"M1": {}}).get("stopped")


def test_build_demo_caps_volume_and_uses_demo_profile(tmp_path):
    s = settings(tmp_path)
    s.raw["risk"] = config.load().raw["risk"]
    ctx = tmp_path / "data" / "context"
    ctx.mkdir(parents=True)
    import json
    (ctx / "broker_spec.json").write_text(json.dumps(SPEC))
    db = DB(tmp_path / "t.sqlite")
    tr, rspec, store = ta.build_demo(s, db, mt5=FakeMT5())
    assert rspec["volume_max"] == 0.10 and tr.mode == "demo" and tr.risk.mode == "demo" and not tr.risk.evidence


def test_alert_text_names_the_demo_account():
    from xr.alerts import format_line
    d = format_line({"mode": "demo", "kind": "opened", "severity": "INFO", "strategy": "ema_stack_pullback H4", "side": -1})
    assert "ESP H4 (DEMO) NEW TRADE - XAUUSD SELL" in d and "PAPER" not in d
    assert "(PAPER) TRADE CLOSED" in format_line({"mode": "paper", "kind": "closed", "severity": "INFO"})
    assert "DEMO demo_guard_refused" in format_line({"mode": "demo", "kind": "demo_guard_refused", "severity": "CRITICAL"})


def test_run_demo_never_writes_the_bar_store_by_default(tmp_path, monkeypatch):
    """2026-12-10 WinError 32: only the paper trader's feed writes the parquet store."""
    import xr.data.mt5_feed as mf
    tr, de, m, db, s = demo_rig(tmp_path)
    tr.control = tmp_path / "control"
    monkeypatch.setattr(ta, "build_demo", lambda *a, **k: (tr, SPEC, tr.store))
    monkeypatch.setattr(mf, "update", lambda *a, **k: pytest.fail("DEMO trader must not run the writing feed"))
    out = ta.run_demo(s, db, cycles=1, sleep_s=0)
    assert out["errors"] == 0 and tr._load()["feed"].startswith("shared")


def test_d1_trend_gate_matches_the_study_definition():
    """C11: no entry against the D1 trend (last closed D1 close vs EMA50 adjust=False); fail closed without data."""
    import inspect
    from agents.decision_engine import DecisionEngine
    up = pd.DataFrame({"close": [100.0 + i for i in range(80)]})
    dn = pd.DataFrame({"close": [200.0 - i for i in range(80)]})
    g = DecisionEngine.d1_gate
    assert g(up, 1) is None and "against" in g(up, -1)
    assert g(dn, -1) is None and "against" in g(dn, 1)
    assert "unknown" in g(up.head(30), 1) and "unknown" in g(None, -1)
    src = inspect.getsource(DecisionEngine.decide)
    assert 'self.cfg.get("d1_trend_gate")' in src and "self.d1_gate(d1, side)" in src
    from xr import config
    assert config.load().raw["discipline"]["d1_trend_gate"] is True
