"""NEXT phase (2026-12-08): symmetric BUY / SELL execution-price conventions for the post-fill slippage guard.

Slippage = (fill - executable quote) x side, where the executable quote is the ASK for a BUY and the BID for a SELL.
The spread is never slippage. Adverse slippage above max_slippage_usd closes the position for BOTH sides; favourable
slippage is always accepted."""

import json

import pandas as pd
import pytest

from agents.trader_agent import TraderAgent, replay
from tests.test_paper_continuous import EmptyStore, FakeDE, settings
from tests.test_r1_r2_exits import EXP, T0, bars
from tests.test_step11_trader import SPEC
from xr.broker import SimBroker
from xr.db import DB
from xr.risk import RiskEngine


def plan(side, bid=2000.0):
    stop, target = (bid - 10, bid + 30) if side == 1 else (bid + 10, bid - 30)
    return {"side": side, "entry": bid, "stop": stop, "target": target, "strategy": "x H1", "tf": "H1",
            "max_hold": 10, "signal_close": str(T0), "expire": str(EXP)}


def run(tmp_path, side, spread, slip, bid=2000.0, quote=True):
    s = settings(tmp_path)
    db = DB(tmp_path / "t.sqlite")
    risk = RiskEngine(s, SPEC, db, control_dir=tmp_path / "control", mode="paper")
    br = SimBroker(SPEC, balance=500.0, slip_max=0.0, slip_fixed=slip)
    de = FakeDE(db)
    de.risk = risk
    tr = TraderAgent(s, db, EmptyStore(), de, risk, br, None, "paper")
    if quote:
        br.quote(T0, bid, spread)
    de.next = (plan(side, bid), [])
    out = tr.cycle(T0, price=bid, spread=spread)
    return tr, br, db, out


def opened_journal(db):
    r = db.query("SELECT outcome_json FROM trade_journal WHERE kind='opened'")
    return json.loads(r[0]["outcome_json"]) if r else None


@pytest.mark.parametrize("side", [1, -1])
@pytest.mark.parametrize("spread", [0.20, 0.46, 0.60, 0.79])
def test_spread_is_never_counted_as_slippage(tmp_path, side, spread):
    tr, br, db, out = run(tmp_path, side, spread, slip=0.05)
    assert out["execution"]["ok"], out                       # old code closed every BUY with spread >= 0.46
    assert len(br.positions()) == 1
    o = opened_journal(db)
    assert o["slippage"] == pytest.approx(0.05, abs=1e-9)
    assert o["spread"] == pytest.approx(spread, abs=1e-9)
    assert o["exec_ref"] == pytest.approx(2000.0 + spread if side == 1 else 2000.0)
    assert o["fill"] == pytest.approx((2000.0 + spread + 0.05) if side == 1 else 2000.0 - 0.05)
    assert not db.query("SELECT 1 FROM risk_events WHERE rule='slippage_breach'")


@pytest.mark.parametrize("side", [1, -1])
def test_adverse_slippage_above_limit_closes_both_sides(tmp_path, side):
    tr, br, db, out = run(tmp_path, side, 0.30, slip=0.60)      # 0.60 > max_slippage_usd 0.50
    assert out["execution"]["status"] == "closed_bad_fill"
    assert br.positions() == []
    assert db.query("SELECT COUNT(*) n FROM risk_events WHERE rule='slippage_breach'")[0]["n"] == 1
    c = json.loads(db.query("SELECT outcome_json FROM trade_journal WHERE kind='closed'")[0]["outcome_json"])
    assert c["reason"] == "slippage_guard"


@pytest.mark.parametrize("side", [1, -1])
def test_slippage_at_the_limit_is_accepted_and_favourable_slippage_is_accepted(tmp_path, side):
    tr, br, db, out = run(tmp_path, side, 0.30, slip=0.50)
    assert out["execution"]["ok"] and len(br.positions()) == 1
    tr2, br2, db2, out2 = run(tmp_path / "fav", side, 0.30, slip=-0.20)   # price improvement
    assert out2["execution"]["ok"]
    assert opened_journal(db2)["slippage"] == pytest.approx(-0.20, abs=1e-9)


@pytest.mark.parametrize("side", [1, -1])
def test_wide_spread_is_rejected_by_the_risk_engine_for_both_sides(tmp_path, side):
    # in production the RiskEngine check runs inside DecisionEngine C10, before any order exists
    s = settings(tmp_path)
    e = RiskEngine(s, SPEC, None, control_dir=tmp_path / "control", mode="paper")
    from xr.risk import RiskState
    st = RiskState(balance=500, equity=500, peak_equity=500, day_start_equity=500, week_start_equity=500,
                   reconciled=True, spread_usd=1.20, now=T0)
    a = e.approve(plan(side), st)
    assert not a.ok and "spread_too_wide" in a.reasons
    st.spread_usd = 0.60
    assert e.approve(plan(side), st).ok


def test_exits_use_the_correct_side_of_the_quote(tmp_path):
    # BUY exits on the bid, SELL exits on the ask (+ spread), SL fills at the level - slippage_stop (parity model)
    for side in (1, -1):
        tr, br, db, out = run(tmp_path / str(side), side, 0.30, slip=0.05)
        m1 = bars(T0, 30, px=2000.0)
        hit = m1.index[5]
        if side == 1:
            m1.loc[hit, "low"] = 1985.0                            # through the BUY stop 1990
        else:
            m1.loc[hit, "high"] = 2015.0                           # through the SELL stop 2010 (high + spread)
        replay(tr, SPEC, m1, 0.2)
        tr.do_reconcile()
        c = json.loads(db.query("SELECT outcome_json FROM trade_journal WHERE kind='closed'")[0]["outcome_json"])
        assert c["reason"] == "SL"
        assert c["exit"] == pytest.approx(1990.0 - br.slippage_stop if side == 1 else 2010.0 + br.slippage_stop)


def test_gap_through_stop_fills_at_the_gap_open_for_both_sides(tmp_path):
    for side in (1, -1):
        tr, br, db, out = run(tmp_path / str(side), side, 0.30, slip=0.05)
        m1 = bars(T0, 30, px=2000.0)
        g = m1.index[5]
        gap_open = 1980.0 if side == 1 else 2020.0
        m1.loc[g, ["open", "high", "low", "close"]] = [gap_open, gap_open + 0.5, gap_open - 0.5, gap_open]
        replay(tr, SPEC, m1, 0.2)
        tr.do_reconcile()
        c = json.loads(db.query("SELECT outcome_json FROM trade_journal WHERE kind='closed'")[0]["outcome_json"])
        assert c["reason"] == "SL"
        sp = float(m1.spread.iat[5]) * SPEC["point"] if "spread" in m1 else 0.2
        exp = gap_open - br.slippage_stop if side == 1 else gap_open + max(sp, 0.2) + br.slippage_stop
        assert c["exit"] == pytest.approx(exp, abs=0.011)


def test_without_a_broker_quote_the_planned_entry_is_used_fail_closed(tmp_path):
    tr, br, db, out = run(tmp_path, 1, 0.30, slip=0.05)
    class NoQuote:
        pass
    tr.broker = NoQuote()
    assert tr._exec_ref(1, 1999.0) == 1999.0 and tr._exec_ref(-1, 1999.0) == 1999.0
