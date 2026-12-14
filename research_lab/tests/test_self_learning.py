"""Tests for the self-learning layer (research copy): failure_intel, counterfactual, method_discovery, learning,
decision_policy. Unit + integration + parity + failure-recovery."""

import json

import numpy as np
import pandas as pd
import pytest

from xr.counterfactual import Path as MPath, base_frame, run_variant, tag_orders, variant_orders
from xr.decision_policy import decide, wilson
from xr.engine import Costs, Order
from xr.failure_intel import diagnose
from xr.learning import LearningLedger, LedgerError, Situation, SituationPlaybook, STAGES
from xr.method_discovery import Hypothesis, diagnostic_validity, evaluate, holm, max_dd, paired_bootstrap_p, \
    random_skip_pct

LOSS = {"strategy": "ema_pullback H4", "side": 1, "entry": 100.0, "stop": 98.0, "target": 105.0, "r": -1.0,
        "regime_dir": "strong_up", "vol": "mid", "cost_r": 0.02, "data_ok": True, "mfe_r": 0.1, "mae_r": 1.0,
        "minutes": 120, "target_r": 2.5}


# ------------------------------------------------------------------ failure intelligence / RCA
def test_clean_loss_is_good_decision_normal_variance():
    d = diagnose(LOSS)
    assert d.outcome == "LOSS" and d.decision_quality == "GOOD_DECISION_BAD_OUTCOME"
    assert d.rca["6_normal_variance"] and not d.rca["7_avoidable_with_entry_information"]
    assert d.rca["8_decision_correct_despite_loss"]
    assert "INCORRECT_DIRECTION" in [f.code for f in d.factors]          # path factor, hindsight only
    assert all(f.hindsight for f in d.factors if f.code == "INCORRECT_DIRECTION")


def test_multiple_factors_and_unknown():
    t = {**LOSS, "regime_dir": "strong_down", "vol": "high", "stop_then_target": True, "mfe_r": 0.5, "mae_r": 0.9,
         "regime_dir_exit": "strong_down", "news_in_trade": True}
    codes = [f.code for f in diagnose(t).factors]
    assert {"AGAINST_REGIME", "HIGH_VOL", "STOP_PLACEMENT", "POOR_ENTRY_TIMING", "NEWS_MOVE"} <= set(codes)
    bare = diagnose({"r": -1.0, "side": 1})
    assert [f.code for f in bare.factors] == ["UNKNOWN"] and "price path" in bare.not_assessed


def test_unvalidated_warning_does_not_make_loss_avoidable_but_validated_does():
    t = {**LOSS, "regime_dir": "strong_down"}
    assert not diagnose(t).rca["7_avoidable_with_entry_information"]
    d = diagnose(t, validated={"AGAINST_REGIME"})
    assert d.rca["7_avoidable_with_entry_information"] and d.decision_quality == "BAD_DECISION_BAD_OUTCOME"


def test_system_and_execution_factors_are_high_confidence():
    t = {**LOSS, "data_ok": False, "slippage": 0.9, "bars_missing": 3, "strategy_health": "DECAY"}
    d = diagnose(t)
    hi = {f.code for f in d.factors if f.confidence == "HIGH"}
    assert {"STALE_OR_GAPPED_DATA", "SLIPPAGE", "MISSING_CANDLES", "STRATEGY_DECAY"} <= hi
    assert d.rca["7_avoidable_with_entry_information"] and not d.rca["6_normal_variance"]


def test_bad_decision_good_outcome_is_flagged():
    d = diagnose({**LOSS, "r": 2.0, "data_ok": False})
    assert d.decision_quality == "BAD_DECISION_GOOD_OUTCOME" and d.rca["9_decision_incorrect_despite_profit"]


def test_hindsight_factors_never_change_decision_quality():
    a = diagnose(LOSS)
    b = diagnose({**LOSS, "stop_then_target": True, "regime_dir_exit": "strong_down", "vol_ratio_in_trade": 3.0})
    assert a.decision_quality == b.decision_quality


# ------------------------------------------------------------------ counterfactual (engine parity)
def m1_path(prices, start="2024-01-02 10:00"):
    t = pd.date_range(start, periods=len(prices), freq="1min", tz="UTC")
    p = np.asarray(prices, dtype=float)
    return pd.DataFrame({"time": t, "open": p, "high": p + 0.05, "low": p - 0.05, "close": p, "spread": 0})


def test_variants_use_the_engine_and_tighten_only():
    up = list(np.linspace(100, 103, 60)) + list(np.linspace(103, 97, 120))        # +1R then a full reversal
    m1 = m1_path(up)
    o = tag_orders([Order(pd.Timestamp("2024-01-02 10:00", tz="UTC"), 1, 98.0, 106.0,
                          pd.Timestamp("2024-01-02 14:00", tz="UTC"))], "x")
    base = base_frame(o, m1)
    assert base.r.iat[0] < -0.9                                                     # stopped
    be = run_variant(o, m1, base, "BE_1R")
    assert be.r.iat[0] > base.r.iat[0] and abs(be.r.iat[0]) < 0.2                   # break-even exit
    wide = variant_orders(o, base, "WIDE_1_5")[0]
    assert (base.entry.iat[0] - wide.stop) == pytest.approx(1.5 * (base.entry.iat[0] - 98.0))
    assert run_variant(o, m1, base, "WAIT").r.iat[0] == 0.0
    assert run_variant(o, m1, base, "HALF_SIZE").r.iat[0] == pytest.approx(0.5 * base.r.iat[0])
    d = variant_orders(o, base, "DELAY_1BAR")
    assert d == []                                  # delayed entry would start at the expiry -> dropped


def test_path_facts_and_invalidation():
    m1 = m1_path(list(np.linspace(100, 101, 30)) + list(np.linspace(101, 97, 200)) + list(np.linspace(97, 107, 100)))
    p = MPath(m1)
    f = p.facts(1, 100.0, 98.0, 106.0, m1.time.iat[0], m1.time.iat[200], m1.time.iat[-1])
    assert f["mfe_r"] > 0.4 and f["mae_r"] >= 0.9 and f["stop_then_target"]
    r = p.invalidation_r(1, 100.0, 98.0, m1.time.iat[0], m1.time.iat[250], -1.0)
    assert -1.1 <= r <= -0.4                        # hourly check: exits at the first H1 close <= -0.5R


# ------------------------------------------------------------------ method discovery statistics
def test_bootstrap_holm_random_and_dd():
    rng = np.random.default_rng(0)
    assert paired_bootstrap_p(rng.normal(0.3, 1, 400)) < 0.01
    assert paired_bootstrap_p(rng.normal(-0.3, 1, 400)) > 0.99
    h = holm({"a": 0.01, "b": 0.04, "c": 0.03})
    assert h["a"] == pytest.approx(0.03) and h["c"] == pytest.approx(0.06) and h["b"] == pytest.approx(0.06)
    r = np.array([-1.0] * 50 + [2.0] * 50)
    assert random_skip_pct(r, r < 0) == 1.0                        # skipping exactly the losers beats all masks
    assert max_dd([1, -2, 1, -3, 5]) == 4


def _frame(delta_by_period):
    rows = []
    for p, d in delta_by_period.items():
        for i in range(50):
            rows.append({"period": p, "base_r": 0.1, "var_r": 0.1 + d})
    return pd.DataFrame(rows)


def test_evaluate_rejects_unless_every_criterion_passes():
    h = Hypothesis("Hx", "pattern", "rule", "modification", "M1")
    good = _frame({"never_seen": 0.1, "train": 0.1, "validation": 0.1, "oos": 0.1, "forward": 0.0})
    assert evaluate(h, good, 0.01, 0.05, 10.0, 10.5).status == "CANDIDATE_FORWARD"
    v = evaluate(h, _frame({"never_seen": -0.1, "train": 0.1, "validation": 0.1, "oos": 0.1}), 0.01, 0.05, 10, 10)
    assert v.status == "REJECTED" and "4_never_seen_delta_ge_0" in v.failed
    assert evaluate(h, good, 0.2, 0.05, 10, 10).status == "REJECTED"           # multiple-testing failure
    assert evaluate(h, good, 0.01, 0.05, 10, 13).status == "REJECTED"          # DD worse
    f = Hypothesis("Hf", "p", "r", "filter", "x")
    assert evaluate(f, good, 0.01, 0.05, 10, 10, rand_pct=0.5).status == "REJECTED"   # not better than random


def test_diagnostic_validity_requires_all_periods():
    rows = []
    for p in ("train", "validation", "oos", "never_seen"):
        for i in range(40):
            rows.append({"period": p, "r": -0.5 if i < 20 else 0.5, "f": i < 20})
    assert diagnostic_validity(pd.DataFrame(rows), "f")["valid"]
    df = pd.DataFrame(rows)
    df.loc[df.period == "never_seen", "f"] = ~df.loc[df.period == "never_seen", "f"]
    assert not diagnostic_validity(df, "f")["valid"]


# ------------------------------------------------------------------ learning ledger + playbook (incl. recovery)
EV = {"x": 1}


def walk(led, item, upto):
    for st in STAGES[:STAGES.index(upto) + 1]:
        kw = {"operator_approval": {"approved_by": "operator", "date": "2027-03-10"}} if st == "ACTIVE" else {}
        ev = {"forward_trades": 40} if st == "PAPER_FORWARD" else EV
        led.advance(item, st, "r", ev, **kw)


def test_ledger_enforces_order_evidence_forward_and_approval(tmp_path):
    led = LearningLedger(tmp_path / "l.jsonl")
    led.advance("m", "OBSERVE", "r", EV)
    with pytest.raises(LedgerError):
        led.advance("m", "BACKTEST", "skip", EV)                    # no skipping
    with pytest.raises(LedgerError):
        led.advance("m", "DIAGNOSE", "r", {})                       # evidence required
    walk(led, "n", "OUT_OF_SAMPLE")
    with pytest.raises(LedgerError):
        led.advance("n", "PAPER_FORWARD", "r", {"forward_trades": 5})
    walk(led, "k", "PROPOSE_ACTIVATION")
    with pytest.raises(LedgerError):
        led.advance("k", "ACTIVE", "r", EV)                         # no approval
    with pytest.raises(LedgerError):
        led.advance("k", "ACTIVE", "r", EV, operator_approval={"approved_by": "agent", "date": "x"})
    led.advance("k", "ACTIVE", "r", EV, operator_approval={"approved_by": "operator", "date": "2027-03-10"})
    assert led.active_items() == ["k"]
    led.advance("k", "REJECTED", "rollback", EV)
    assert led.active_items() == []


def test_ledger_fails_closed_on_tampering(tmp_path):
    led = LearningLedger(tmp_path / "l.jsonl")
    walk(led, "k", "ACTIVE")
    assert led.active_items() == ["k"]
    p = tmp_path / "l.jsonl"
    lines = p.read_text().splitlines()
    lines[0] = lines[0].replace('"r"', '"tampered"')
    p.write_text("\n".join(lines) + "\n")
    assert led.active_items() == []                                 # fail closed
    with pytest.raises(LedgerError):
        led.state()


def test_playbook_versions_match_rollback_and_corruption(tmp_path):
    pb = SituationPlaybook(tmp_path / "pb")
    s1 = Situation("chop", {"regime_dir": ["choppy"]}, action="WAIT", status="VALIDATED_ACTIVE")
    s2 = Situation("cand", {"vol": ["high"]}, status="CANDIDATE_FORWARD")
    s3 = Situation("dead", {"vol": ["high"]}, status="REJECTED")
    v1 = pb.save([s1], "first", "e")
    v2 = pb.save([s1, s2, s3], "second", "e")
    m = pb.match({"regime_dir": "choppy", "vol": "high"})
    assert m["version"] == v2 and [s.sid for s in m["active"]] == ["chop"] and [s.sid for s in m["candidates"]] == ["cand"]
    assert pb.match({"vol": "high"})["active"] == []                # missing feature never matches
    pb.rollback(v1)
    assert pb.match({"regime_dir": "choppy", "vol": "high"})["candidates"] == []
    pb._point(v2)
    (tmp_path / "pb" / f"v{v2:04d}.json").write_text("{broken")
    assert pb.load()[0] == v1                                       # damaged version -> previous readable
    (tmp_path / "pb" / f"v{v1:04d}.json").write_text("{broken")
    assert pb.load() == (0, [])                                     # nothing readable -> empty (fail closed)


# ------------------------------------------------------------------ decision policy (integration)
REC = {"action": "BUY", "plan": {"strategy": "ema_pullback H4", "status": "UNPROVEN", "lots": 0.02, "stop": 98},
       "evidence": {"13_why": "signal"}, "wait": []}
SNAP = {"regime_dir": "strong_up", "vol": "mid"}


def test_policy_precedence():
    assert decide(REC, snapshot=SNAP)["action"] == "BUY"
    assert decide(REC, snapshot=SNAP, data_ok=False, data_reasons=["gap"])["action"] == "SUSPEND_TRADING"
    assert decide(REC, snapshot=SNAP, risk_halts=["max_drawdown"])["action"] == "SUSPEND_TRADING"
    assert decide(REC, snapshot=SNAP, exec_ok=False, exec_reasons=["slip"])["action"] == "SUSPEND_TRADING"
    out = decide(REC, snapshot=SNAP, health={"ema_pullback H4": "DECAY"})
    assert out["action"] == "WAIT" and out["suspend_strategies"] == ["ema_pullback H4"]
    assert decide(REC, snapshot={"regime_dir": "alien", "vol": "mid"})["action"] == "WAIT"     # unknown situation
    assert decide(REC, snapshot=SNAP, mode="demo")["action"] == "WAIT"                         # demo needs PROVEN
    assert decide({**REC, "plan": {**REC["plan"], "lots": 0}}, snapshot=SNAP)["action"] == "WAIT"
    pm = {"version": 3, "active": [Situation("x", {}, action="WAIT", wait_conditions="chop", status="VALIDATED_ACTIVE")],
          "candidates": []}
    assert decide(REC, snapshot=SNAP, playbook_match=pm)["action"] == "WAIT"
    pm2 = {"version": 3, "active": [], "candidates": [Situation("c", {}, action="WAIT")]}
    out = decide(REC, snapshot=SNAP, playbook_match=pm2)
    assert out["action"] == "BUY" and out["playbook_candidates_matched"] == ["c"]           # candidates only log


def test_policy_positions_hold_exit_never_reduce():
    now = pd.Timestamp("2026-12-09 10:00", tz="UTC")
    pos = [{"ticket": 1, "strategy": "a", "expire": "2026-12-09 09:00:00+00:00"},
           {"ticket": 2, "strategy": "a", "expire": "2026-12-10 09:00:00+00:00", "invalidation_triggered": True},
           {"ticket": 3, "strategy": "b", "expire": "2026-12-10 09:00:00+00:00", "invalidation_triggered": True}]
    out = decide({"action": "WAIT"}, positions=pos, now=now, validated_exit_rules={"b": ["invalidation"]})
    acts = {p["ticket"]: p["action"] for p in out["position_actions"]}
    assert acts == {1: "EXIT", 2: "HOLD", 3: "EXIT"} and "REDUCE" not in acts.values()
    em = decide({"action": "WAIT"}, positions=pos, now=now, risk_halts=["emergency_stop"])
    assert {p["action"] for p in em["position_actions"]} == {"EXIT"}


def test_confidence_is_measured_not_invented():
    assert wilson(10, 20)["status"] == "INSUFFICIENT"
    w = wilson(40, 100)
    assert w["win_rate"] == 0.4 and w["ci95"][0] < 0.4 < w["ci95"][1]
    out = decide(REC, snapshot=SNAP, calibration={"ema_pullback H4": {"wins": 400, "n": 1000}})
    assert out["confidence"]["status"] == "CALIBRATED"
    assert decide(REC, snapshot=SNAP)["confidence"]["status"] == "INSUFFICIENT"


def test_policy_never_changes_size_or_stop():
    out = decide(REC, snapshot=SNAP)
    assert out["plan"] == REC["plan"]
    assert json.dumps(out, default=str)


def test_delay_keeps_order_when_expiry_allows():
    m1 = m1_path(list(np.linspace(100, 101, 600)))
    o = tag_orders([Order(pd.Timestamp("2024-01-02 10:00", tz="UTC"), 1, 98.0, 106.0,
                          pd.Timestamp("2024-01-03 10:00", tz="UTC"))], "x")
    d = variant_orders(o, base_frame(o, m1), "DELAY_1BAR")
    assert len(d) == 1 and d[0].time == o[0].time + pd.Timedelta(hours=4) and d[0].stop == 98.0


def test_variant_with_no_surviving_order_returns_empty_frame():
    m1 = m1_path(list(np.linspace(100, 101, 120)))
    o = tag_orders([Order(pd.Timestamp("2024-01-02 10:00", tz="UTC"), 1, 98.0, 106.0,
                          pd.Timestamp("2024-01-02 12:00", tz="UTC"))], "x")
    out = run_variant(o, m1, base_frame(o, m1), "DELAY_1BAR")
    assert out.empty and list(out.columns) == ["tag", "r", "reason"]
