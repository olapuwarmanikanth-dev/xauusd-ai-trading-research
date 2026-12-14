"""End-to-end PAPER pipeline on REAL historical bars (2026-12-07 hardening).

market data (read-only parquet store) -> features / MTF / regime / scenario (the real DecisionEngine) -> BUY / SELL /
WAIT -> RiskEngine (paper evidence profile) -> TraderAgent -> SimBroker fill -> M1 replay to SL / TP -> journal.

Nothing is forced: the cases are bars where the backtest (data/processed/regime_lab) recorded a trade for
ema_stack_pullback H4, and the live decision path must find the SAME signal at that bar close by itself. The
candidate is injected only because no strategy is PROVEN (paper allows UNPROVEN; the test pins one candidate so
the result does not depend on which strategies the research scheduler ranks highest today). Every write goes to a
temporary database; the historical store and the project database are only read."""

import json

import pandas as pd
import pytest

from agents.decision_engine import DecisionEngine
from agents.trader_agent import TraderAgent, paper_broker, replay
from xr import config
from xr.broker import SimBroker, load_spec
from xr.data.store import Store
from xr.db import DB
from xr.risk import RiskEngine

S = config.load()
LAB = S.root / "data" / "processed" / "regime_lab"
CAND = {"family": "ema_stack_pullback", "tf": "H4", "name": "ema_stack_pullback H4", "status": "UNPROVEN",
        "params": {"e1": 11, "e2": 26, "e3": 46, "e4": 243, "max_hold": 53, "rr": 2.6700388279547087,
                   "sl_atr": 1.8540679457709333}}
CASES = [("2026-08-27 17:00", 1, "BUY"), ("2026-11-03 18:00", -1, "SELL")]

pytestmark = pytest.mark.skipif(not (S.path("historical").exists() and (LAB / "trades_ema_stack_pullback_H4.parquet")
                                     .exists()), reason="historical store / regime lab not present")


def build(tmp_path):
    spec = load_spec(S.root / "data" / "context" / "broker_spec.json")
    store = Store(S.path("historical"))
    db = DB(tmp_path / "e2e.sqlite")
    risk = RiskEngine(S, spec, db, control_dir=tmp_path / "control", mode="paper")
    risk.evidence = True        # this test checks the paper EVIDENCE profile pipeline (live settings: 1 % since 2026-12-09)
    de = DecisionEngine(S, db, store, risk)
    de.eligible = lambda mode: [dict(CAND)]
    broker = paper_broker(S, spec)                                     # exactly the production paper broker
    tr = TraderAgent(S, db, store, de, risk, broker, None, "paper", state_dir=tmp_path / "state")
    tr.control = tmp_path / "control"                                 # never read the live control folder
    tr.notify_file = tmp_path / "notifications.jsonl"                 # never write the live notification log
    return tr, spec, store, db


def bt_trade(entry_utc):
    t = pd.read_parquet(LAB / "trades_ema_stack_pullback_H4.parquet")
    t = t[pd.to_datetime(t.entry_utc, utc=True) == pd.Timestamp(entry_utc, tz="UTC")]
    assert len(t) == 1, "backtest reference trade missing"
    return t.iloc[0]


def open_at(tr, spec, store, when):
    """The decision cycle one minute after the H4 close, at the real M1 price."""
    now = pd.Timestamp(when, tz="UTC") + pd.Timedelta(minutes=1)
    m1 = store.read("M1", now - pd.Timedelta(minutes=30))
    m1 = m1[m1.time + pd.Timedelta(minutes=1) <= now]
    px = float(m1.close.iat[-1])
    spread = max(float(m1.spread.iat[-1]) * spec["point"], S["costs"]["spread_floor"])
    tr.broker.quote(now, px, spread)
    return now, px, spread, tr.cycle(now, price=px, spread=spread)


@pytest.mark.parametrize("when,side,action", CASES)
def test_historical_signal_trades_through_the_whole_paper_pipeline(tmp_path, when, side, action):
    tr, spec, store, db = build(tmp_path)
    bt = bt_trade(when)
    now, px, spread, out = open_at(tr, spec, store, when)

    # 1. the live path found the signal itself and decided the right side
    assert out["decision"]["action"] == action, out["decision"]
    dec = db.query("SELECT * FROM decisions ORDER BY id DESC LIMIT 1")[0]
    plan = json.loads(dec["plan_json"])
    assert plan["side"] == side and plan["strategy"] == CAND["name"]

    # 2. entry / SL / TP / size: same stop as the backtest, entry = the decision price, evidence lot 0.01
    assert plan["stop"] == pytest.approx(bt.stop, abs=0.01)
    assert plan["entry"] == pytest.approx(px, abs=0.01)
    assert abs(plan["entry"] - bt.entry) < 2.0                       # planned vs backtest entry (bar close + costs)
    assert (plan["target"] - plan["entry"]) * side > 0 and (plan["stop"] - plan["entry"]) * side < 0
    assert plan["lots"] == 0.01

    # 3. fill: market order filled within the slippage limit, ask for BUY / bid for SELL
    ex = out["execution"]
    assert ex["ok"] and ex["lots"] == 0.01
    ref = px + spread if side == 1 else px
    assert ex["price"] == pytest.approx(ref + side * S["costs"]["slippage_entry"], abs=0.006)   # fixed, as backtest
    o = db.query("SELECT * FROM orders")[0]
    assert o["status"] == "open" and o["client_id"] == f"xr-paper-{dec['id']}"

    # 4. duplicate: the same decision can never be executed twice
    again = tr.execute({"id": dec["id"], "plan": plan, "evidence": {}}, now)
    assert again["ok"] is False and "duplicate" in again["reason"]

    # 5. replay the real M1 path until the position closes; the outcome must match the backtest (both hit the SL)
    m1 = store.read("M1", now - pd.Timedelta(minutes=1))
    m1 = m1[(m1.time + pd.Timedelta(minutes=1) > now) & (m1.time <= pd.Timestamp(bt.exit_utc) + pd.Timedelta(days=2))]
    for i in range(0, len(m1), 240):
        replay(tr, spec, m1.iloc[i:i + 240], S["costs"]["spread_floor"])
        if not tr.broker.positions():
            break
    assert not tr.broker.positions()
    rec = tr.do_reconcile()
    assert rec["ok"], rec
    j = tr.closed_trades()
    assert len(j) == 1
    bt_reason = "SL" if bt.r < 0 else "TP"
    assert j.reason.iat[0] == bt_reason
    assert abs(pd.Timestamp(j.exit_utc.iat[0]) - pd.Timestamp(bt.exit_utc)) <= pd.Timedelta(minutes=2)
    assert j.r.iat[0] == pytest.approx(bt.r, abs=0.1)                # same R within costs / entry difference
    bt_exit = bt.entry + bt.r * abs(bt.entry - bt.stop) * bt.direction
    assert j.exit.iat[0] == pytest.approx(bt_exit, abs=0.011)          # parity: SL fill = backtest SL fill
    kinds = [r["kind"] for r in db.query("SELECT kind FROM trade_journal ORDER BY id")]
    assert kinds == ["opened", "closed"]
    assert db.query("SELECT status FROM orders")[0]["status"] == "closed"


def test_no_signal_bar_waits_and_wide_spread_is_rejected(tmp_path):
    tr, spec, store, db = build(tmp_path)
    # WAIT 1: an hour after the H4 close there is no new strategy signal -> WAIT, no order, no journal
    now, px, spread, out = open_at(tr, spec, store, "2026-08-27 18:00")
    assert out["decision"]["action"] == "WAIT" and "execution" not in out
    # WAIT 2: the real signal bar, but a spread above the risk limit -> the RiskEngine rejects, nothing is sent
    now = pd.Timestamp("2026-08-27 17:01", tz="UTC")
    tr.broker.quote(now, 4614.89, 5.0)
    out = tr.cycle(now, price=4614.89, spread=5.0)
    assert out["decision"]["action"] == "WAIT" and "execution" not in out
    assert any("spread" in str(w) for w in out["decision"]["wait"]), out["decision"]["wait"]
    assert db.query("SELECT COUNT(*) n FROM orders")[0]["n"] == 0
    missed = db.query("SELECT strategy FROM trade_journal WHERE kind='missed'")
    assert missed and missed[0]["strategy"] == CAND["name"]           # the skipped signal is journaled for review


def test_calibrated_regime_merge_regression():
    """2026-12-07 bug: the trade `direction` column clashed with the regime `direction` in the merge, so every live
    signal raised AttributeError in calibrated() and the paper trader could never trade."""
    de = DecisionEngine(S, None, None, None)
    for cell in ("up/normal", "down/high", "flat/low"):
        r = de.calibrated(CAND["name"], cell)
        assert set(r) >= {"win_rate", "n"}


# ------------------------------------------------------------ R1 2026-12-07: max_hold expiry parity on real bars
TRIANGLE = {"family": "triangle_breakout", "tf": "H1", "name": "triangle_breakout H1", "status": "UNPROVEN",
            "params": {"k": 6, "life": 72, "max_hold": 49, "rr": 3.617756636751297, "sl_atr": 2.073909048491007}}


@pytest.mark.parametrize("cand,when", [(CAND, "2026-10-02 17:00"),            # expiry falls on a Sunday (closed)
                                       (TRIANGLE, "2026-11-24 16:00")])
def test_live_max_hold_expiry_matches_the_backtest_exit(tmp_path, cand, when):
    f, tf = cand["name"].split()
    if not (LAB / f"trades_{f}_{tf}.parquet").exists():
        pytest.skip("regime lab not present")
    tr, spec, store, db = build(tmp_path)
    tr.de.eligible = lambda mode: [dict(cand)]
    t = pd.read_parquet(LAB / f"trades_{f}_{tf}.parquet")
    bt = t[pd.to_datetime(t.entry_utc, utc=True) == pd.Timestamp(when, tz="UTC")].iloc[0]
    now, px, spread, out = open_at(tr, spec, store, when)
    assert out["execution"]["ok"], out["decision"]
    plan = json.loads(db.query("SELECT detail_json FROM orders")[0]["detail_json"])["plan"]
    step = pd.Timedelta(hours=4 if tf == "H4" else 1)
    assert pd.Timestamp(plan["expire"]) == pd.Timestamp(when, tz="UTC") + step * cand["params"]["max_hold"]
    m1 = store.read("M1", now - pd.Timedelta(minutes=1))
    m1 = m1[(m1.time + pd.Timedelta(minutes=1) > now) & (m1.time <= pd.Timestamp(bt.exit_utc) + pd.Timedelta(days=3))]
    for i in range(0, len(m1), 240):
        replay(tr, spec, m1.iloc[i:i + 240], S["costs"]["spread_floor"])
        if not tr.broker.positions():
            break
    assert tr.do_reconcile()["ok"]
    j = tr.closed_trades()
    bt_exit = bt.entry + bt.r * abs(bt.entry - bt.stop) * bt.direction
    assert j.reason.iat[0] == "EXPIRE"
    assert pd.Timestamp(j.exit_utc.iat[0]) == pd.Timestamp(bt.exit_utc) + pd.Timedelta(minutes=1)   # bar close label
    assert j.exit.iat[0] == pytest.approx(bt_exit, abs=0.01)                    # same bar, same costs
