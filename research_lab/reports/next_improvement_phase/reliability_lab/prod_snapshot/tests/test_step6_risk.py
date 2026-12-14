"""Step 6 (2026-12-07): deterministic risk engine cannot be raised or bypassed."""

import dataclasses

import pandas as pd
import pytest

from xr import config
from xr.risk import ABSOLUTE, RiskConfigError, RiskEngine, RiskLimits, RiskState

SPEC = {"trade_contract_size": 100.0, "volume_min": 0.01, "volume_step": 0.01, "volume_max": 100.0}


def eng(tmp_path, mode="paper", **over):
    s = config.load()
    raw = {**s.raw, "risk": {**s.raw["risk"], "evidence_mode": False, **over}}   # normal (money) mode tests
    return RiskEngine(config.Settings(raw, s.root), SPEC, control_dir=tmp_path, mode=mode)


def st(**kw):
    base = dict(balance=500, equity=500, peak_equity=500, day_start_equity=500, week_start_equity=500, reconciled=True,
                now=pd.Timestamp("2026-03-03 10:00", tz="UTC"))
    return RiskState(**{**base, **kw})


def test_limits_above_hard_caps_refuse_to_start(tmp_path):
    for k in ("risk_per_trade_pct", "daily_loss_pct", "max_open_positions", "max_drawdown_pct"):
        with pytest.raises(RiskConfigError):
            eng(tmp_path, **{k: ABSOLUTE[k] * 2})
    with pytest.raises(RiskConfigError):
        eng(tmp_path, news_block_minutes=5)                      # minimums cannot be lowered either


def test_limits_are_frozen_at_run_time(tmp_path):
    e = eng(tmp_path)
    with pytest.raises(dataclasses.FrozenInstanceError):
        e.limits.risk_per_trade_pct = 5.0


def test_size_from_stop_distance_rounded_down_never_up(tmp_path):
    e = eng(tmp_path)
    a = e.approve({"side": 1, "entry": 2000.0, "stop": 1995.0}, st())
    assert a.ok and a.lots == 0.01 and a.risk_usd == 5.0          # $5 / ($5 x 100) = 0.01
    b = e.approve({"side": 1, "entry": 2000.0, "stop": 1990.0}, st())
    assert not b.ok and "below_min_lot_for_risk" in b.reasons     # 0.005 lot is never rounded up


@pytest.mark.parametrize("state,reason", [
    (dict(equity=484), "daily_loss_limit"), (dict(equity=470, day_start_equity=470), "weekly_loss_limit"),
    (dict(equity=420, day_start_equity=420, week_start_equity=420), "max_drawdown"),
    (dict(open_positions=1), "max_open_positions"), (dict(spread_usd=2.0), "spread_too_wide"),
    (dict(connected=False), "broker_disconnected"), (dict(reconciled=False), "not_reconciled_after_start"),
    (dict(emergency=True), "emergency_stop"), (dict(free_margin_pct=10), "margin_protection"),
    (dict(consecutive_losses=4, last_loss_time=pd.Timestamp("2026-03-03 08:00", tz="UTC")), "consecutive_losses_pause"),
])
def test_each_rule_blocks(tmp_path, state, reason):
    a = eng(tmp_path).approve({"side": 1, "entry": 2000.0, "stop": 1995.0}, st(**state))
    assert not a.ok and reason in a.reasons


def test_news_window_emergency_file_and_missing_stop(tmp_path):
    e = eng(tmp_path)
    news = [pd.Timestamp("2026-03-03 10:30", tz="UTC")]
    assert "news_window" in e.approve({"side": 1, "entry": 2000.0, "stop": 1995.0}, st(), news).reasons
    assert "plan_incomplete_no_stop" in e.approve({"side": 1, "entry": 2000.0}, st()).reasons
    (tmp_path / "EMERGENCY_STOP").write_text("operator")
    assert "emergency_stop" in e.approve({"side": 1, "entry": 2000.0, "stop": 1995.0}, st()).reasons


def test_slippage_restriction(tmp_path):
    e = eng(tmp_path)
    assert e.check_fill(2000.0, 2000.3, 1) and not e.check_fill(2000.0, 2001.0, 1)


def test_project_risk_settings_load():
    assert RiskLimits.from_settings(config.load()).max_open_positions == 1


def test_evidence_mode_min_lot_no_money_halts_but_safety_kept(tmp_path):
    e = eng(tmp_path, evidence_mode=True)
    wide = {"side": 1, "entry": 3760.0, "stop": 3660.0}                       # $100 stop: normal mode rejects it
    a = e.approve(wide, st())
    assert a.ok and a.lots == 0.01 and a.risk_usd == 100.0
    assert e.approve(wide, st(equity=400, peak_equity=500, day_start_equity=500, consecutive_losses=9,
                              last_loss_time=pd.Timestamp("2026-03-03 09:00", tz="UTC"))).ok   # no money halts
    assert not e.approve({"side": 1, "entry": 3760.0}, st()).ok                 # still needs a stop
    assert not e.approve(wide, st(open_positions=1)).ok                         # still one position
    assert not e.approve(wide, st(spread_usd=5.0)).ok                           # spread still checked
    assert not e.approve(wide, st(reconciled=False)).ok
    (tmp_path / "EMERGENCY_STOP").write_text("x")
    assert not e.approve(wide, st()).ok
    assert not eng(tmp_path).approve(wide, st()).ok                             # normal mode: below min lot


def test_evidence_mode_refused_when_live(tmp_path):
    s = config.load()
    raw = {**s.raw, "safety": {"LIVE_TRADING": True}, "risk": {**s.raw["risk"], "evidence_mode": True}}
    with pytest.raises(RiskConfigError):
        RiskEngine(config.Settings(raw, s.root), SPEC, control_dir=tmp_path)


def test_evidence_mode_is_paper_only_broker_engine_uses_strict_profile(tmp_path):
    """2026-12-07 hardening: the evidence flag never relaxes a broker-facing (demo) engine; demo is the default."""
    wide = {"side": 1, "entry": 3760.0, "stop": 3660.0}
    demo = eng(tmp_path, mode="demo", evidence_mode=True)
    assert demo.evidence_requested and not demo.evidence
    assert not demo.approve(wide, st()).ok                                      # 1 % sizing -> below min lot
    tight = {"side": 1, "entry": 3760.0, "stop": 3758.0}
    assert demo.approve(tight, st()).ok
    assert "daily_loss_limit" in demo.approve(tight, st(equity=480, day_start_equity=500)).reasons
    s = config.load()
    raw = {**s.raw, "risk": {**s.raw["risk"], "evidence_mode": True}}
    assert RiskEngine(config.Settings(raw, s.root), SPEC, control_dir=tmp_path).evidence is False   # default demo
    with pytest.raises(RiskConfigError):
        RiskEngine(config.Settings(raw, s.root), SPEC, control_dir=tmp_path, mode="live")


def test_demo_trader_refuses_an_evidence_engine(tmp_path):
    from agents.trader_agent import TraderAgent
    paper = eng(tmp_path, evidence_mode=True)
    with pytest.raises(ValueError):
        TraderAgent(config.load(), None, None, None, paper, None, mode="demo")    # paper engine on a broker trader
    demo = eng(tmp_path, mode="demo", evidence_mode=True)
    with pytest.raises(ValueError):
        TraderAgent(config.load(), None, None, None, demo, None, mode="paper")    # mode mismatch
