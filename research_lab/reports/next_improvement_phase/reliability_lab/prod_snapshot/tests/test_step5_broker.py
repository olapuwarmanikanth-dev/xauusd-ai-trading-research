"""Step 5 (2026-12-07): realistic execution simulator."""

import json

import pytest

from xr.broker import BrokerError, OrderRequest, SimBroker, load_spec, reconcile, round_lots

SPEC = {"trade_contract_size": 100.0, "volume_min": 0.01, "volume_step": 0.01, "volume_max": 100.0,
        "trade_stops_level": 0, "trade_freeze_level": 0, "point": 0.01}


def b(**kw):
    x = SimBroker(SPEC, slip_max=0.0, **kw)
    x.quote("t0", 2000.0, 0.20)
    return x


def test_spec_must_exist_and_be_complete(tmp_path):
    with pytest.raises(BrokerError):
        load_spec(tmp_path / "none.json")
    (tmp_path / "s.json").write_text(json.dumps({"trade_contract_size": 100}))
    with pytest.raises(BrokerError):
        load_spec(tmp_path / "s.json")


def test_lot_rounding_uses_min_and_step():
    assert round_lots(0.017, SPEC) == 0.01 and round_lots(0.004, SPEC) == 0.0 and round_lots(250, SPEC) == 100.0


def test_market_buy_fills_at_ask_sell_at_bid_and_duplicates_refused():
    x = b()
    r = x.submit(OrderRequest("a", 1, 0.01, stop=1990, target=2020))
    assert r.ok and r.price == 2000.2
    assert x.submit(OrderRequest("a", 1, 0.01, stop=1990)).reason == "duplicate client id"
    s = x.submit(OrderRequest("b", -1, 0.01, stop=2010))
    assert s.price == 2000.0


def test_stop_and_target_exits_and_pnl():
    x = b()
    x.submit(OrderRequest("a", 1, 0.01, stop=1995, target=2005))
    x.quote("t1", 2005.0, 0.2)
    assert x.closed[-1]["reason"] == "TP" and x.closed[-1]["pnl"] == pytest.approx((2005 - 2000.2) * 1, abs=1e-6)
    assert not x.positions()


def test_requote_reject_latency_and_disconnect():
    x = b(latency_quotes=1)
    r = x.submit(OrderRequest("a", 1, 0.01, stop=1990, deviation=0.3))
    assert r.status == "placed"
    x.quote("t1", 2001.0, 0.2)                                    # price ran away during latency
    assert x.events[-1].status == "requote"
    y = b(reject_prob=1.0)
    assert y.submit(OrderRequest("a", 1, 0.01, stop=1990)).status == "rejected"
    z = b()
    z.connected = False
    assert z.submit(OrderRequest("a", 1, 0.01, stop=1990)).status == "disconnected"
    with pytest.raises(BrokerError):
        z.positions()


def test_partial_fill_and_pending_orders():
    x = b(partial_prob=1.0, partial_frac=0.5)
    r = x.submit(OrderRequest("a", 1, 0.04, stop=1990))
    assert r.status == "partial" and r.filled_lots == 0.02
    y = b()
    assert y.submit(OrderRequest("l", 1, 0.01, kind="limit", price=1995, stop=1990)).status == "placed"
    y.quote("t1", 1994.7, 0.2)                                     # ask 1994.9 <= limit -> filled
    assert len(y.positions()) == 1


def test_stops_can_only_be_tightened_and_spread_expansion():
    x = b()
    t = x.submit(OrderRequest("a", 1, 0.01, stop=1990)).ticket
    assert not x.modify(t, stop=1985).ok                           # widening refused
    assert x.modify(t, stop=1995).ok
    x.spread_mult = 3.0
    x.quote("t1", 2000.0, 0.2)
    assert round(x.ask - x.bid, 2) == 0.6


def test_margin_only_with_verified_leverage_and_reconcile():
    x = b(leverage=100)
    assert x.submit(OrderRequest("a", 1, 1.0, stop=1990)).reason.startswith("insufficient margin")
    y = b()
    y.submit(OrderRequest("a", 1, 0.01, stop=1990))
    rec = reconcile({"a": 0.01, "ghost": 0.01}, y.positions())
    assert not rec["ok"] and rec["missing_at_broker"] == ["ghost"]
    assert reconcile({"a": 0.01}, y.positions())["ok"]
