"""Step 9 (2026-12-07): decision engine - as-of data only, conflict rules, risk engine as final gate, audit record."""

import pandas as pd

from tests.test_phase2_8 import env  # noqa: F401
from agents.decision_engine import AsOfStore, DecisionEngine
from xr.risk import RiskEngine, RiskState

SPEC = {"trade_contract_size": 100.0, "volume_min": 0.01, "volume_step": 0.01, "volume_max": 100.0}
NOW = pd.Timestamp("2021-02-26 12:00", tz="UTC")


def mk(env, monkeypatch, sigs):  # noqa: F811
    s, db, st = env
    s.raw.setdefault("risk", __import__("xr.config", fromlist=["load"]).load().raw["risk"])
    s.raw["discipline"] = {"min_h4_bars": 150, "min_h1_bars": 200, "max_bar_age_minutes": 10 ** 6}
    de = DecisionEngine(s, db, st, RiskEngine(s, SPEC, db, control_dir=s.root / "control"))
    monkeypatch.setattr(de, "eligible", lambda mode: [{"name": "x H1", "status": "UNPROVEN"}])
    monkeypatch.setattr(de, "signals", lambda st_, c: [dict(x) for x in sigs])
    monkeypatch.setattr(de, "calibrated", lambda *a: {"win_rate": 0.45, "n": 80, "exp_r": 0.2})
    return de


def rs():
    return RiskState(balance=500, equity=500, peak_equity=500, day_start_equity=500, week_start_equity=500,
                     reconciled=True)


def test_as_of_store_hides_unclosed_and_future_bars(env):  # noqa: F811
    s, db, st = env
    v = AsOfStore(st, NOW)
    h1 = v.read("H1", "2021-01-01")
    assert (h1.time + pd.Timedelta(hours=1)).max() <= NOW


def test_opposite_signals_wait_and_record_has_13_answers(env, monkeypatch):  # noqa: F811
    de = mk(env, monkeypatch, [{"strategy": "a", "status": "UNPROVEN", "side": 1, "stop": 1700.0, "target": 1900.0},
                               {"strategy": "b", "status": "UNPROVEN", "side": -1, "stop": 1900.0, "target": 1700.0}])
    r = de.decide(NOW, "paper", rs())
    assert r["action"] == "WAIT" and any(w.startswith("C4") for w in r["wait"])
    assert all(any(k.startswith(f"{i}_") for k in r["evidence"]) for i in range(1, 14))
    assert de.db.query("SELECT action FROM decisions WHERE id=?", (r["id"],))[0]["action"] == "WAIT"


def test_no_account_state_means_no_trade(env, monkeypatch):  # noqa: F811
    s, db, st = env
    px = float(AsOfStore(st, NOW).read("H1", "2021-02-01").close.iat[-1])
    de = mk(env, monkeypatch, [{"strategy": "a", "status": "UNPROVEN", "side": 1, "stop": px - 5, "target": px + 20}])
    monkeypatch.setattr("agents.decision_engine.regime.latest", lambda *a, **k: {"direction": "strong_up",
                        "volatility": "mid", "abnormal": 0, "label": "x"})
    r = de.decide(NOW, "paper", None, record=False)
    assert r["action"] == "WAIT" and any(w.startswith("C10") for w in r["wait"])


def test_clean_setup_is_sized_by_the_risk_engine(env, monkeypatch):  # noqa: F811
    s, db, st = env
    px = float(AsOfStore(st, NOW).read("H1", "2021-02-01").close.iat[-1])
    exp = {"tf": "H1", "max_hold": 10, "signal_close": str(NOW), "expire": str(NOW + pd.Timedelta(hours=10))}
    de = mk(env, monkeypatch, [{"strategy": "a", "status": "UNPROVEN", "side": 1, "stop": px - 5, "target": px + 20, **exp},
                               {"strategy": "c", "status": "UNPROVEN", "side": 1, "stop": px - 5, "target": px + 20, **exp}])
    monkeypatch.setattr("agents.decision_engine.regime.latest", lambda *a, **k: {"direction": "strong_up",
                        "volatility": "mid", "abnormal": 0, "label": "x"})
    r = de.decide(NOW, "paper", rs(), price=px, record=False)
    assert r["action"] == "BUY", r["wait"]
    assert r["plan"]["expire"] == exp["expire"] and r["plan"]["max_hold"] == 10 and r["plan"]["tf"] == "H1"
    assert r["plan"]["lots"] == 0.01 and r["plan"]["risk_usd"] == 5.0          # duplicates -> ONE sized trade
    st_ = rs()
    st_.emergency = True
    r2 = de.decide(NOW, "paper", st_, price=px, record=False)
    assert r2["action"] == "WAIT" and any("emergency_stop" in w for w in r2["wait"])


def test_signal_without_validated_expiry_is_blocked(env, monkeypatch):  # noqa: F811
    """R1 2026-12-07: no max_hold expiry -> no entry (never a default holding time)."""
    s, db, st = env
    px = float(AsOfStore(st, NOW).read("H1", "2021-02-01").close.iat[-1])
    de = mk(env, monkeypatch, [{"strategy": "a", "status": "UNPROVEN", "side": 1, "stop": px - 5, "target": px + 20}])
    monkeypatch.setattr("agents.decision_engine.regime.latest", lambda *a, **k: {"direction": "strong_up",
                        "volatility": "mid", "abnormal": 0, "label": "x"})
    r = de.decide(NOW, "paper", rs(), price=px, record=False)
    assert r["action"] == "WAIT" and any("max_hold" in w for w in r["wait"]) and r["plan"] is None


def test_candidate_with_missing_or_invalid_max_hold_is_blocked(env):  # noqa: F811
    s, db, st = env
    de = DecisionEngine(s, db, st, None)
    v = AsOfStore(st, NOW)
    for bad in (None, 0, -3, 2.5, "48", True):
        params = {"sl_atr": 2.0, "rr": 2.0, **({} if bad is None else {"max_hold": bad})}
        out = de.signals(v, [{"family": "ema_cross", "tf": "H1", "params": params, "name": "ema_cross H1",
                              "status": "UNPROVEN"}])
        assert out == [] and "max_hold" in de.blocked["ema_cross H1"], bad


def test_no_unproven_entries_when_switch_off_and_nothing_proven(env, monkeypatch):  # noqa: F811
    """2026-12-10 recovery decision 3: allow_unproven_in_paper = false and edge_proof "proven" empty -> no eligible
    strategy -> every new entry is WAIT (open positions are managed before decide())."""
    import agents.regime_lab as rl
    s, db, st = env
    cands = [{"family": f, "tf": "H4", "params": {"max_hold": 10}} for f in ("ichimoku", "asian_range_breakout")]
    monkeypatch.setattr(rl.RegimeLab, "__init__", lambda self, *a, **k: None)
    monkeypatch.setattr(rl.RegimeLab, "candidates", lambda self, *a, **k: cands)
    s.raw["discipline"] = {"allow_unproven_in_paper": False}
    assert DecisionEngine(s, db, st, None).eligible("paper") == []
    s.raw["discipline"] = {}
    assert len(DecisionEngine(s, db, st, None).eligible("paper")) == 2      # default unchanged (parity)
