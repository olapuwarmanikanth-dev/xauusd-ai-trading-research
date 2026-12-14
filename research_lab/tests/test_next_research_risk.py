"""NEXT phase research risk module: risk-based sizing and the latched account guard (research copy only)."""

import json

import pandas as pd
import pytest

from tests.test_step11_trader import SPEC
from xr import config
from xr.research_risk import AccountGuard, ResearchRiskEngine, RiskSizer, SizingSpec
from xr.risk import RiskConfigError, RiskLimits, RiskState

T = pd.Timestamp("2026-03-03 10:00", tz="UTC")
BSPEC = {**SPEC, "currency_profit": "USD", "point": 0.01, "trade_contract_size": 100.0, "volume_min": 0.01,
         "volume_step": 0.01, "volume_max": 100.0}


def st(**kw):
    base = dict(balance=500, equity=500, peak_equity=500, day_start_equity=500, week_start_equity=500, reconciled=True,
                spread_usd=0.30, now=T)
    return RiskState(**{**base, **kw})


def sizer(**kw):
    return RiskSizer(SizingSpec.from_broker_spec(BSPEC, **kw), 0.05, 0.10, 50.0)


def test_tick_value_and_currency_conversion():
    sz = SizingSpec.from_broker_spec(BSPEC)
    assert sz.tick_size == 0.01 and sz.tick_value == pytest.approx(1.0)       # $1 per 0.01 per lot
    assert sz.volume_max == 0.10                                              # DEMO adapter cap
    with pytest.raises(RiskConfigError):
        SizingSpec.from_broker_spec(BSPEC, account_currency="EUR")            # no silent conversion
    eur = SizingSpec.from_broker_spec(BSPEC, account_currency="EUR", quote_to_account=0.9)
    assert eur.tick_value == pytest.approx(0.9)


def test_effective_distance_includes_spread_for_buy_and_slippage_for_both():
    s = sizer()
    assert s.effective_distance(1, 2000.0, 1990.0, 0.30) == pytest.approx(10.0 + 0.30 + 0.15)
    assert s.effective_distance(-1, 2000.0, 2010.0, 0.30) == pytest.approx(10.0 + 0.15)


def test_lots_are_rounded_down_never_up_and_below_min_is_rejected():
    s = sizer()
    r = s.size(1, 2000.0, 1997.0, 0.20, equity=1000, risk_pct=1.0)          # $10 / (3.35 x 100) = 0.0298
    assert r["lots"] == 0.02 and r["risk_usd"] <= 10.0
    r = s.size(1, 2000.0, 1990.0, 0.20, equity=500, risk_pct=1.0)           # $5 / 1035 = 0.0048 -> reject
    assert r["lots"] == 0 and r["reason"] == "below_min_lot_for_risk"
    r = s.size(-1, 2000.0, 2004.85, 0.20, equity=500, risk_pct=1.0)         # $5 / 500 = exactly 0.01
    assert r["lots"] == 0.01 and r["risk_usd"] == pytest.approx(5.0)


def test_maximum_lot_and_margin_are_enforced():
    s = sizer()
    r = s.size(1, 2000.0, 1999.0, 0.0, equity=1_000_000, risk_pct=1.0)
    assert r["lots"] == 0.10                                                  # capped, not more
    tight = RiskSizer(SizingSpec.from_broker_spec(BSPEC, leverage=1.0), 0.05, 0.10, 50.0)
    r = tight.size(1, 2000.0, 1999.0, 0.0, equity=1000, risk_pct=1.0)       # 0.01 lot needs $2000 margin at 1:1
    assert r["lots"] == 0 and r["reason"] == "margin_insufficient"


def eng(tmp_path, **kw):
    s = config.load()
    return ResearchRiskEngine(s, BSPEC, None, control_dir=tmp_path, **kw)


def test_engine_risk_pct_and_fixed_min(tmp_path):
    e = eng(tmp_path, sizing="risk_pct", risk_pct=0.5)
    a = e.approve({"side": -1, "entry": 2000.0, "stop": 2002.0}, st(equity=5000, balance=5000))
    assert a.ok and a.lots == 0.10                                            # 0.116 -> cap 0.10
    b = e.approve({"side": 1, "entry": 2000.0, "stop": 1960.0}, st())
    assert not b.ok and "below_min_lot_for_risk" in b.reasons
    f = eng(tmp_path / "f", sizing="fixed_min")
    c = f.approve({"side": 1, "entry": 2000.0, "stop": 1960.0}, st())
    assert c.ok and c.lots == 0.01


def test_risk_limits_cannot_be_raised(tmp_path):
    with pytest.raises(RiskConfigError):
        eng(tmp_path, sizing="risk_pct", risk_pct=2.0)
    with pytest.raises(RiskConfigError):
        eng(tmp_path, sizing="fixed_min", account_guard=True, dd_stop_pct=20)


def test_dd_stop_latches_and_survives_restart(tmp_path):
    e = eng(tmp_path, sizing="fixed_min", account_guard=True, dd_stop_pct=10)
    p = {"side": 1, "entry": 2000.0, "stop": 1990.0}
    assert e.approve(p, st(equity=600, balance=600, peak_equity=600, day_start_equity=600, week_start_equity=600)).ok
    a = e.approve(p, st(equity=535, balance=535, peak_equity=600, day_start_equity=535, week_start_equity=535,
                        now=T + pd.Timedelta(days=10)))
    assert not a.ok and "account_dd_stop_latched" in a.reasons
    e2 = eng(tmp_path, sizing="fixed_min", account_guard=True, dd_stop_pct=10)     # "restart"
    later = st(equity=700, balance=700, peak_equity=700, day_start_equity=700, week_start_equity=700,
               now=T + pd.Timedelta(days=60))
    assert "account_dd_stop_latched" in e2.approve(p, later).reasons          # equity recovery does not unlatch
    (tmp_path / AccountGuard.RESUME_FILE).write_text("operator reviewed")
    assert e2.approve(p, later).ok                                            # only the explicit resume does


def test_daily_and_weekly_halts_recover_only_on_the_next_period(tmp_path):
    e = eng(tmp_path, sizing="fixed_min", account_guard=True, dd_stop_pct=15)
    p = {"side": 1, "entry": 2000.0, "stop": 1990.0}
    a = e.approve(p, st(equity=484, balance=484))                             # -3.2 % today
    assert "daily_loss_limit" in a.reasons
    same_day = st(equity=500, balance=500, day_start_equity=500, now=T + pd.Timedelta(hours=3))
    assert "daily_loss_limit" in e.approve(p, same_day).reasons               # still halted today
    assert e.approve(p, st(now=T + pd.Timedelta(days=1))).ok                   # next day
    w = e.approve(p, st(equity=468, balance=468, day_start_equity=468, now=T + pd.Timedelta(days=2)))
    assert "weekly_loss_limit" in w.reasons
    assert "weekly_loss_limit" in e.approve(p, st(now=T + pd.Timedelta(days=3))).reasons
    assert e.approve(p, st(now=T + pd.Timedelta(days=6))).ok                   # next ISO week (Monday)


def test_streak_pause_and_emergency(tmp_path):
    e = eng(tmp_path, sizing="fixed_min", account_guard=True, dd_stop_pct=15)
    p = {"side": 1, "entry": 2000.0, "stop": 1990.0}
    a = e.approve(p, st(consecutive_losses=4, last_loss_time=T - pd.Timedelta(hours=2)))
    assert "consecutive_losses_pause" in a.reasons
    assert e.approve(p, st(consecutive_losses=4, last_loss_time=T - pd.Timedelta(hours=30))).ok
    (tmp_path / "EMERGENCY_STOP").write_text("x")
    assert "emergency_stop" in e.approve(p, st()).reasons
