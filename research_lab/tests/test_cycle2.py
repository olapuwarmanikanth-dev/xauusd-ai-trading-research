"""Cycle 2: safety monitor, investigation dossier, preventability, repeated-pattern statistics, prevention research,
scenario independence, idempotency / restart recovery."""

import json
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from xr import config
from xr.broker import load_spec
from xr.capital_scenario import simulate_account
from xr.db import DB
from xr.investigation import build_dossier
from xr.learning import LearningLedger
from xr.prevention import binom_sf, detect_patterns, fisher_greater, holm_list, research_pattern
from xr.risk import RiskEngine
from xr.safety_monitor import APPROVED, SafetyState, check, market_open

S = config.load()


# ------------------------------------------------------------------ safety
class FakeStore:
    def __init__(self, m1, h1):
        self.m1, self.h1 = m1, h1

    def read(self, tf, lo, hi):
        d = self.m1 if tf == "M1" else self.h1
        return d[(d.time >= pd.Timestamp(lo)) & (d.time < pd.Timestamp(hi))]


def bars(start, n, freq):
    t = pd.date_range(start, periods=n, freq=freq, tz="UTC")
    return pd.DataFrame({"time": t, "open": 4000.0, "high": 4001.0, "low": 3999.0, "close": 4000.0, "spread": 25})


NOW = pd.Timestamp("2026-12-09 10:05", tz="UTC")       # Wednesday, market open
GOOD = FakeStore(bars("2026-12-09 04:00", 365, "1min"), bars("2026-12-03 00:00", 154, "1h"))


def test_market_hours_are_conservative():
    assert market_open(NOW)
    assert not market_open(pd.Timestamp("2026-12-06 23:00", tz="UTC"))     # Sunday before 23:30
    assert not market_open(pd.Timestamp("2026-12-09 21:30", tz="UTC"))     # daily break (summer/winter)
    assert not market_open(pd.Timestamp("2026-12-11 20:30", tz="UTC"))     # Friday close


def test_safety_passes_on_clean_inputs(tmp_path):
    r = check(GOOD, tmp_path, NOW, dict(APPROVED), {}, {})
    assert r["ok"], r["reasons"]


def test_safety_blocks_on_stale_data_bad_prices_weakened_risk(tmp_path):
    stale = FakeStore(bars("2026-12-09 04:00", 200, "1min"), GOOD.h1)          # M1 ends 07:19 -> stale
    assert any("old while the market is open" in x for x in check(stale, tmp_path, NOW, dict(APPROVED), {}, {})["reasons"])
    m1 = GOOD.m1.copy()
    m1.loc[m1.index[-1], "close"] = 4300.0
    assert any("jump" in x for x in check(FakeStore(m1, GOOD.h1), tmp_path, NOW, dict(APPROVED), {}, {})["reasons"])
    weak = {**APPROVED, "max_drawdown_pct": 25.0}
    assert any("risk: max_drawdown_pct" in x for x in check(GOOD, tmp_path, NOW, weak, {}, {})["reasons"])


def test_latch_is_never_reset_and_block_resume_cycle(tmp_path):
    prev = {"latches": {"B_10000": "2026-05-01 10:00:00+00:00"}}
    r = check(GOOD, tmp_path, NOW, dict(APPROVED), {"B_10000": {"dd_latch_utc": None, "balance": 9000}}, prev)
    assert not r["ok"] and r["latches"]["B_10000"] == prev["latches"]["B_10000"]
    st = SafetyState(tmp_path)
    s1 = st.update({"ts": "2026-12-09 10:00:00+00:00", "ok": False, "reasons": ["data: x"], "latches": {}})
    assert s1["blocked"] and SafetyState.blocked_at(s1, "2026-12-09 11:00:00+00:00")
    s2 = st.update({"ts": "2026-12-09 14:00:00+00:00", "ok": True, "reasons": [], "latches": {}})
    assert not s2["blocked"] and not SafetyState.blocked_at(s2, "2026-12-09 15:00:00+00:00")
    assert SafetyState.blocked_at(s2, "2026-12-09 12:00:00+00:00")             # history kept
    assert "BLOCKED" in (tmp_path / "ALERTS.md").read_text() and "RESUMED" in (tmp_path / "ALERTS.md").read_text()
    assert st.journal.verify() == (True, 2)


def test_scenarios_independent_and_safety_block_skips_entries():
    eng = RiskEngine(S, load_spec(S.root / "data/context/broker_spec.json"), DB(Path(tempfile.mkdtemp()) / "x.sqlite3"),
                     mode="paper", control_dir=Path(tempfile.mkdtemp()))
    t = pd.DataFrame({"entry_utc": pd.date_range("2026-03-02 10:00", periods=3, freq="3D", tz="UTC"),
                      "exit_utc": pd.date_range("2026-03-02 14:00", periods=3, freq="3D", tz="UTC"),
                      "entry": 4000.0, "stop": 3960.0, "r": [1.0, -1.0, 2.0], "pnl_usd": [40.0, -40.0, 80.0],
                      "swap_001": [-0.5, -0.5, -0.5]})
    a, _ = simulate_account(t, 2500.0, eng, S["risk"])
    b, _ = simulate_account(t, 10000.0, eng, S["risk"])
    assert (a.why == "below_min_lot").all() and b.taken.all()                  # A cannot affect B and vice versa
    assert b.pnl.iat[0] == pytest.approx((40.0 - 0.5) * b.lots.iat[0] / 0.01)    # swap scaled with lots
    blk, _ = simulate_account(t, 10000.0, eng, S["risk"],
                              blocked=lambda ts: ts == pd.Timestamp("2026-03-05 10:00", tz="UTC"))
    assert list(blk.why) == ["", "safety_block", ""]


# ------------------------------------------------------------------ investigation
T0 = {"strategy": "ema_pullback H4", "tag": "x|1", "tf": "H4", "signal_utc": "2026-03-02 08:00:00+00:00",
      "entry_utc": pd.Timestamp("2026-03-02 08:00", tz="UTC"), "exit_utc": pd.Timestamp("2026-03-04 08:00", tz="UTC"),
      "side": 1, "entry": 4000.0, "stop": 3960.0, "target": 4100.0, "reason": "SL", "r": -1.0, "pnl_usd": -40.0,
      "spread_entry": 0.25}
KW = dict(regime_in={"direction": "strong_up", "vol": "mid", "atr": 30.0}, regime_out={"direction": "strong_up", "atr": 31.0},
          path={"mfe_r": 0.5, "mae_r": 1.0, "minutes": 2880, "stop_then_target": False, "gap_through_stop": False},
          costs={"spread_floor": 0.2, "slippage_entry": 0.05, "slippage_stop": 0.1},
          swaps={"long": -12.6, "short": -4.6, "triple": 2},
          scenario_rows={"A_2500": {"taken": False, "why": "below_min_lot", "lots": 0, "pnl": 0, "equity": 2500},
                         "B_10000": {"taken": True, "why": "", "lots": 0.02, "pnl": -80, "equity": 9920}},
          alternatives={"WAIT": 0.0, "DELAY_1BAR": -0.4, "BE_1R": -1.0, "WIDE_1_5": -0.67, "INVALIDATION_diag": -0.6,
                        "HALF_SIZE": -0.5})


def test_loss_dossier_answers_a_to_g_and_separates_counterfactual():
    d = build_dossier(T0, **KW, alt_status={"BE_1R": "REJECTED"}, alt_history={"BE_1R": -0.04})
    p = d["preventability"]
    assert d["verdict"] == "UNAVOIDABLE_NORMAL_VARIANCE"
    assert p["A_recognisable_before_entry"]["answer"] is False
    assert p["B_wait_would_avoid"]["saved_r"] == 1.0
    assert p["C_better_validated_strategy"]["answer"] is False
    assert p["D_delayed_entry"]["delta_r"] == pytest.approx(0.6)
    assert p["E_different_validated_exit"]["answer"] is False
    assert p["F_normal_uncertainty"] is True
    assert p["G_cost_on_other_trades"]["history_2004_2026"] == {"BE_1R": -0.04}
    assert d["counterfactual"]["label"].startswith("diagnostic")
    assert d["actual"]["scenarios"]["A_2500"]["skip_reason"] == "below_min_lot"
    assert d["actual"]["costs_model"]["swap_usd_per_0.01lot"] < 0                 # 2 nights long swap
    json.dumps(d, default=str)


def test_avoidance_grade_sign_makes_loss_potentially_avoidable_caution_does_not():
    kw = {**KW, "regime_in": {"direction": "strong_up", "vol": "high", "atr": 30.0}}
    assert build_dossier(T0, **kw, caution_signs={"HIGH_VOL"})["verdict"] == "UNAVOIDABLE_NORMAL_VARIANCE"
    assert build_dossier(T0, **kw, avoidance_signs={"HIGH_VOL"})["verdict"] == "POTENTIALLY_AVOIDABLE"


def test_winner_dossier_and_gap_verdict():
    w = build_dossier({**T0, "r": 2.5, "reason": "TP"}, **KW)
    assert w["verdict"] == "NOT_A_LOSS" and w["preventability"] is None
    g = build_dossier({**T0, "r": -1.6}, **{**KW, "path": {**KW["path"], "gap_through_stop": True}})
    assert g["verdict"] == "EXECUTION_OR_GAP_IMPACT"


# ------------------------------------------------------------------ pattern statistics
def test_exact_tests():
    assert binom_sf(0, 10, 0.3) == 1.0
    assert binom_sf(10, 10, 0.5) == pytest.approx(0.5 ** 10)
    assert fisher_greater(8, 0, 0, 8) < 0.001 and fisher_greater(0, 8, 8, 0) == pytest.approx(1.0)
    h = holm_list({"a": 0.01, "b": 0.02})
    assert h["a"] == pytest.approx(0.02) and h["b"] == pytest.approx(0.02)


def fwd_frame(n_flag_loss, n_flag_win, n_other_loss, n_other_win, code="CHOPPY_OR_RANGE"):
    rows = [{"outcome": "LOSS", "codes": [code]}] * n_flag_loss + [{"outcome": "WIN", "codes": [code]}] * n_flag_win + \
           [{"outcome": "LOSS", "codes": ["X"]}] * n_other_loss + [{"outcome": "WIN", "codes": []}] * n_other_win
    return pd.DataFrame(rows)


def test_pattern_needs_evidence_not_one_or_two_losses():
    p = {r["code"]: r for r in detect_patterns(fwd_frame(2, 0, 1, 2), {"CHOPPY_OR_RANGE": 0.45})}
    assert p["CHOPPY_OR_RANGE"]["status"] == "INSUFFICIENT"


def test_pattern_random_vs_significant():
    rnd = {r["code"]: r for r in detect_patterns(fwd_frame(9, 11, 11, 9), {"CHOPPY_OR_RANGE": 0.45, "X": 0.5})}
    assert rnd["CHOPPY_OR_RANGE"]["status"] == "RANDOM"
    sig = {r["code"]: r for r in detect_patterns(fwd_frame(20, 0, 2, 18), {"CHOPPY_OR_RANGE": 0.30, "X": 0.5})}
    assert sig["CHOPPY_OR_RANGE"]["status"] == "SIGNIFICANT"
    dec = detect_patterns(fwd_frame(1, 1, 1, 1), {}, sprt={"s": {"sprt_verdict": "DECAY"}})
    assert dec[0]["code"] == "STRATEGY_DECAY:s" and dec[0]["status"] == "SIGNIFICANT"


# ------------------------------------------------------------------ prevention research
def research_frame(seed=0, bad_effect=0.0):
    rng = np.random.default_rng(seed)
    rows = []
    for period, n in (("never_seen", 400), ("train", 400), ("validation", 150), ("oos", 150), ("forward", 40)):
        for i in range(n):
            flag = rng.random() < 0.3
            r = float(rng.choice([-1.0, 2.5], p=[0.62, 0.38])) - (bad_effect if flag else 0.0)
            rows.append({"period": period, "entry_utc": pd.Timestamp("2014-01-01", tz="UTC") + pd.Timedelta(hours=len(rows)),
                         "r": r, "r_stress": r - 0.02, "r_BE_1R": r, "r_WIDE_1_5": r, "r_DELAY_1BAR": r,
                         "rs_BE_1R": r - 0.02, "rs_WIDE_1_5": r - 0.02, "rs_DELAY_1BAR": r - 0.02,
                         "f_CHOPPY_OR_RANGE": flag, "f_AGAINST_REGIME": False, "f_HIGH_VOL": False,
                         "f_REGIME_TRANSITION": False, "f_HIGH_COST": False, "outcome": "LOSS" if r < 0 else "WIN"})
    return pd.DataFrame(rows)


def test_research_preregisters_then_rejects_useless_filter(tmp_path):
    led = LearningLedger(tmp_path / "l.jsonl")
    pat = {"code": "CHOPPY_OR_RANGE", "status": "SIGNIFICANT"}
    res = research_pattern(pat, research_frame(), led, 6, "2026-06-01", 1)
    st = led.state()
    assert set(res["solutions"]) == {"SKIP_WHEN", "HALF_SIZE_WHEN", "DELAY_WHEN", "BE_WHEN"}
    for s, v in res["solutions"].items():
        hist = st[f"cycle2_CHOPPY_OR_RANGE_{s}_fb1"]["history"]
        assert hist.index("HYPOTHESIS") < hist.index("BACKTEST")        # registered before results
        assert v["status"] == "REJECTED" and "opportunity_cost" in v
    assert res["solutions"]["SKIP_WHEN"]["opportunity_cost"]["winners_rejected"] > 0
    again = research_pattern(pat, research_frame(), led, 10, "2026-06-02", 1)
    assert "skipped" in again                                          # no duplicate research at the same evidence


def test_research_can_find_a_real_effect_but_never_activates(tmp_path):
    led = LearningLedger(tmp_path / "l.jsonl")
    res = research_pattern({"code": "CHOPPY_OR_RANGE", "status": "SIGNIFICANT"}, research_frame(bad_effect=3.0),
                           led, 6, "2026-06-01", 1)
    skip = res["solutions"]["SKIP_WHEN"]
    assert skip["status"] == "CANDIDATE_FORWARD" and skip["decision"].startswith("LEARN_CANDIDATE")
    assert led.active_items() == []                                    # never ACTIVE without the operator


def test_unknown_cause_is_not_forced():
    d = build_dossier(T0, **KW)
    assert d["cause"] == "UNKNOWN" and d["verdict"] == "UNAVOIDABLE_NORMAL_VARIANCE"
    d2 = build_dossier(T0, **{**KW, "path": {**KW["path"], "mfe_r": 0.1}})
    assert "INCORRECT_DIRECTION" in d2["cause"]


def test_one_position_tie_break_is_deterministic():
    from xr.cycle2_pipeline import one_position
    t = pd.DataFrame({"strategy": ["atr_breakout H4", "ema_pullback H4"], "tag": ["a|1", "e|7"],
                      "entry_utc": [pd.Timestamp("2026-01-29 18:00", tz="UTC")] * 2,
                      "exit_utc": [pd.Timestamp("2026-02-02", tz="UTC"), pd.Timestamp("2026-01-30", tz="UTC")],
                      "status": ["CLOSED", "CLOSED"]})
    for order in ([0, 1], [1, 0]):
        assert list(one_position(t.iloc[order]).tag) == ["e|7"]          # E6 priority, whatever the input order
