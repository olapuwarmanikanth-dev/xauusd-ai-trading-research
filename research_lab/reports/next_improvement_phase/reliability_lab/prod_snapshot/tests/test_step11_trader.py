"""Step 11 (2026-12-07): autonomous paper cycle, journal, self-review, and the gated DEMO adapter."""

import re
from pathlib import Path
from types import SimpleNamespace as NS

import pandas as pd
import pytest

from agents.health_agent import HealthAgent
from agents.trader_agent import TraderAgent
from execution.demo_broker import DemoBroker
from xr import config
from xr.broker import OrderRequest, SimBroker
from xr.db import DB
from xr.risk import RiskEngine

ROOT = Path(__file__).resolve().parents[1]
SPEC = {"trade_contract_size": 100.0, "volume_min": 0.01, "volume_step": 0.01, "volume_max": 100.0,
        "trade_stops_level": 0, "trade_freeze_level": 0, "point": 0.01}
T0 = pd.Timestamp("2026-03-03 10:00", tz="UTC")


class FakeDE:
    def __init__(self, db):
        self.db, self.next = db, None

    def decide(self, now, mode, risk_state, price, spread):
        plan, sigs = self.next or (None, [])
        wait = [] if plan else ["C3 test wait"]
        action = ("BUY" if plan["side"] == 1 else "SELL") if plan else "WAIT"
        if plan:
            a = self.risk.approve(plan, risk_state)
            if not a.ok:
                action, wait, plan = "WAIT", list(a.reasons), None
            else:
                plan = {**plan, "lots": a.lots}
        i = self.db.insert("decisions", ts_utc=str(now), mode=mode, action=action, confidence=0.6,
                           strategy=(plan or {}).get("strategy"), plan_json=plan, evidence_json={}, added_utc="x")
        return {"id": i, "action": action, "plan": plan, "wait": wait, "confidence": 0.6,
                "evidence": {"1_market_condition": {"label": "weak_up / mid vol"},
                             "6_matching_strategies": {"signals_now": sigs}}}


class EmptyStore:
    def read(self, tf, start=None, end=None):
        return pd.DataFrame({"time": pd.Series([], dtype="datetime64[us, UTC]"), "close": []})


@pytest.fixture
def rig(tmp_path):
    s = config.load()
    s = config.Settings({**s.raw, "trader": {"min_review_trades": 2}}, tmp_path)
    s.raw["risk"] = config.load().raw["risk"]
    db = DB(tmp_path / "t.sqlite")
    risk = RiskEngine(s, SPEC, db, control_dir=tmp_path / "control", mode="paper")
    br = SimBroker(SPEC, balance=500.0, slip_max=0.0)
    br.quote(T0, 2000.0, 0.2)
    de = FakeDE(db)
    de.risk = risk
    tr = TraderAgent(s, db, EmptyStore(), de, risk, br, HealthAgent(s, db), "paper", state_dir=tmp_path / "trader")
    return tr, de, br, db


def test_only_paper_or_demo_modes(rig):
    tr = rig[0]
    with pytest.raises(ValueError):
        TraderAgent(tr.s, tr.db, tr.store, tr.de, tr.risk, tr.broker, mode="live")


def test_full_cycle_open_stop_out_journal_review(rig):
    tr, de, br, db = rig
    de.next = ({"side": 1, "entry": 2000.2, "stop": 1995.2, "target": 2010.2, "strategy": "x H1"}, [])
    out = tr.cycle(T0, price=2000.2, spread=0.2)
    assert out["execution"]["ok"] and out["execution"]["lots"] == 0.01          # $5 risk on $500 = 1 %
    assert db.query("SELECT status FROM orders")[0]["status"] == "open"
    de.next = None
    br.quote(T0 + pd.Timedelta(hours=1), 1995.0, 0.2)                            # stop hit at the broker
    out = tr.cycle(T0 + pd.Timedelta(hours=1))
    assert out["reconcile"]["ok"]
    j = tr.closed_trades()
    assert len(j) == 1 and j.r.iat[0] < -0.9 and j.reason.iat[0] == "SL"
    assert tr._load()["consecutive_losses"] == 1
    rev = tr.review()
    assert rev["closed"] == 1 and rev["brier"] == pytest.approx(0.36) and rev["rule_change_allowed"] is False


def test_second_trade_blocked_while_one_is_open_and_duplicate_refused(rig):
    tr, de, br, db = rig
    de.next = ({"side": 1, "entry": 2000.2, "stop": 1995.2, "target": 2010.2, "strategy": "x H1"}, [])
    tr.cycle(T0, price=2000.2)
    out = tr.cycle(T0 + pd.Timedelta(minutes=5), price=2000.2)
    assert out["decision"]["action"] == "WAIT" and "max_open_positions" in out["decision"]["wait"]
    dec = {"id": 1, "plan": {"side": 1, "lots": 0.01, "entry": 2000.2, "stop": 1995.2, "target": 2010.2,
                             "strategy": "x H1"}, "evidence": {}}
    assert tr.execute(dec, T0)["ok"] is False                                     # decision 1 already executed


def test_missed_signal_journaled(rig):
    tr, de, br, db = rig
    de.next = (None, [{"strategy": "x H1", "side": -1}])
    tr.cycle(T0)
    assert db.query("SELECT COUNT(*) n FROM trade_journal WHERE kind='missed'")[0]["n"] == 1


def test_disconnect_means_not_reconciled_and_no_trade(rig):
    tr, de, br, db = rig
    br.connected = False
    out = tr.cycle(T0, price=2000.2)
    assert out["reconcile"]["ok"] is False


# ------------------------------------------------------------ DEMO adapter
class FakeMT5:
    ACCOUNT_TRADE_MODE_DEMO, ACCOUNT_TRADE_MODE_REAL = 0, 2
    TRADE_ACTION_DEAL, TRADE_ACTION_SLTP, ORDER_TYPE_BUY, ORDER_TYPE_SELL = 1, 6, 0, 1
    ORDER_TIME_GTC, ORDER_FILLING_IOC, TRADE_RETCODE_DONE, POSITION_TYPE_BUY = 0, 1, 10009, 0

    def __init__(self, mode=0, login=111):
        self.mode, self.login, self.sent, self.pos = mode, login, [], []

    def initialize(self, path=None, portable=False):
        self.path, self.portable = path, portable
        return True
    def last_error(self): return (0, "")
    def account_info(self): return NS(trade_mode=self.mode, login=self.login, server="X-Demo", balance=500.0,
                                      equity=500.0, margin_free=500.0)
    def positions_get(self, symbol=None): return tuple(self.pos)
    def history_deals_get(self, a, b): return ()
    def symbol_info_tick(self, s): return NS(bid=2000.0, ask=2000.2)

    def order_send(self, req):
        self.sent.append(req)
        return NS(retcode=10009, volume=req.get("volume", 0.0), price=req.get("price"), order=42, comment="done")


def demo(enabled=True, login=111, mode=0):
    s = config.load()
    raw = {**s.raw, "execution": {"demo_orders_enabled": enabled, "demo_login": login,
                                   "terminal_path": "<MT5_TERMINAL_DIR>/terminal64.exe"}}
    m = FakeMT5(mode=mode)
    return DemoBroker(config.Settings(raw, s.root), SPEC, mt5=m), m


REQ = lambda cid="c1": OrderRequest(cid, 1, 0.01, stop=1995.0, target=2010.0)  # noqa: E731


def test_demo_adapter_off_by_default_and_never_on_real_account():
    b, m = demo(enabled=False)
    assert b.submit(REQ()).status == "refused" and not m.sent
    b, m = demo(login=0)
    assert b.submit(REQ()).status == "refused" and not m.sent
    b, m = demo(mode=2)                                            # REAL account -> refused, nothing sent
    r = b.submit(REQ())
    assert r.status == "refused" and "NOT demo" in r.reason and not m.sent
    s0 = config.load()                                             # no pinned terminal -> refused
    b0 = DemoBroker(config.Settings({**s0.raw, "execution": {"demo_orders_enabled": True, "demo_login": 111}},
                                    s0.root), SPEC, mt5=FakeMT5())
    assert "terminal_path" in b0.submit(REQ()).reason
    b, m = demo(login=999)                                         # a different (unapproved) account
    assert b.submit(REQ()).status == "refused" and not m.sent


def test_demo_adapter_sends_on_verified_demo_and_guards_stops_and_duplicates():
    b, m = demo()
    assert b.submit(OrderRequest("c0", 1, 0.01)).status == "refused"            # no stop -> refused
    r = b.submit(REQ())
    assert r.ok and m.sent[-1]["symbol"] == "XAUUSD" and m.sent[-1]["comment"] == "c1"
    assert m.path.endswith("terminal64.exe") and "MT5_Lab" in m.path                 # attached to the pinned terminal only
    m.pos = [NS(ticket=42, comment="c1", type=0, volume=0.01, price_open=2000.2, sl=1995.0, tp=2010.0, time=0, swap=0.0)]
    assert b.submit(REQ()).reason.startswith("duplicate")
    assert b.modify("42", stop=1990.0).reason == "widening a stop is forbidden"
    assert b.modify("42", stop=1998.0).ok


def test_order_calls_exist_only_in_the_demo_adapter():
    for f in list(ROOT.glob("execution/*.py")) + list(ROOT.glob("xr/**/*.py")) + list(ROOT.glob("agents/*.py")):
        text = f.read_text(encoding="utf-8")
        if f.name in ("demo_broker.py", "safety.py"):
            continue
        assert "order_send" not in text, f
    text = (ROOT / "execution" / "demo_broker.py").read_text(encoding="utf-8")
    assert "ACCOUNT_TRADE_MODE_DEMO" in text and len(re.findall(r"self\._guarded\(", text)) >= 3


def test_demo_adapter_independent_lot_cap_and_portable_terminal():
    """2026-12-07 hardening: DemoBroker refuses oversize orders itself (defence in depth) and starts MT5_Lab portable."""
    b, m = demo()
    r = b.submit(OrderRequest("big", 1, 0.5, stop=1995.0, target=2010.0))
    assert r.status == "refused" and "cap" in r.reason and not m.sent
    s = config.load()
    raw = {**s.raw, "execution": {"demo_orders_enabled": True, "demo_login": 111, "max_lots_per_order": 5.0,
                                   "terminal_path": "<MT5_TERMINAL_DIR>/terminal64.exe"}}
    assert DemoBroker(config.Settings(raw, s.root), SPEC, mt5=FakeMT5()).max_lots == 0.10   # config cannot raise it
    assert b.submit(REQ()).ok and m.portable is True
