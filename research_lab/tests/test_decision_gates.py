"""Tests for xr/decision_gates.py (research copy). One test per decision rule + parity + journal integrity."""

import pandas as pd
import pytest

from xr.decision_gates import (DecisionJournal, ExecutionQuality, Fill, apply_gates, classify_trade,
                               data_integrity_gate, expected_net_r)


def bars(n=50, start="2026-12-07 00:00", freq="1h"):
    t = pd.date_range(start, periods=n, freq=freq, tz="UTC")
    return pd.DataFrame({"time": t, "open": 4000.0, "high": 4002.0, "low": 3998.0, "close": 4001.0})


NOW = pd.Timestamp("2026-12-09 02:05", tz="UTC")       # Wed; last bar 01:00 closes 02:00
REC = {"ts_utc": str(NOW), "mode": "research", "action": "BUY", "confidence": 0.4, "strategy": "ema_pullback H4",
       "plan": {"side": 1, "entry": 4000.0, "stop": 3960.0, "target": 4100.0}, "evidence": {"x": 1}, "wait": [],
       "risk": None}


def test_g1_clean_bars_pass():
    ok, r = data_integrity_gate(bars(), NOW, 60)
    assert ok and r == []


def test_g1_duplicate_out_of_order_bad_price_stale_and_gap():
    b = bars()
    assert not data_integrity_gate(pd.concat([b, b.tail(1)]), NOW, 60)[0]
    assert "G1 bar times out of order" in data_integrity_gate(b.iloc[::-1], NOW, 60)[1]
    b2 = b.copy(); b2.loc[10, "close"] = float("nan")
    assert not data_integrity_gate(b2, NOW, 60)[0]
    b3 = b.copy(); b3.loc[5, "high"] = 3990.0
    assert "G1 high below low" in data_integrity_gate(b3, NOW, 60)[1]
    assert any("old" in x for x in data_integrity_gate(b, NOW + pd.Timedelta(hours=5), 60)[1])
    gap = b.drop(index=range(8, 14))                    # 7 h hole at 07:00 on a weekday
    assert any("gap" in x for x in data_integrity_gate(gap, NOW, 60)[1])
    assert data_integrity_gate(None, NOW, 60) == (False, ["G1 no bars"])


def test_g1_weekend_and_daily_break_are_not_gaps():
    fri = pd.date_range("2026-12-04 18:00", "2026-12-04 21:00", freq="1h", tz="UTC")
    mon = pd.date_range("2026-12-06 23:00", "2026-12-07 03:00", freq="1h", tz="UTC")
    t = fri.append(mon)
    b = pd.DataFrame({"time": t, "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0})
    assert data_integrity_gate(b, pd.Timestamp("2026-12-07 04:10", tz="UTC"), 60)[0]


def _hourly(*spans):
    t = pd.DatetimeIndex([]).tz_localize("UTC")
    for x, y in spans:
        t = t.append(pd.date_range(x, y, freq="1h", tz="UTC"))
    return pd.DataFrame({"time": t, "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0})


def test_g1_holiday_closures_are_not_gaps():
    early = _hourly(("2026-05-25 10:00", "2026-05-25 18:00"), ("2026-05-25 22:00", "2026-05-26 03:00"))
    assert data_integrity_gate(early, pd.Timestamp("2026-05-26 04:10", tz="UTC"), 60)[0]          # holiday early close
    easter = _hourly(("2026-04-02 10:00", "2026-04-02 19:00"), ("2026-04-05 22:00", "2026-04-06 03:00"))
    assert data_integrity_gate(easter, pd.Timestamp("2026-04-06 04:10", tz="UTC"), 60)[0]         # Good Friday
    xmas = _hourly(("2025-12-24 08:00", "2025-12-24 18:00"), ("2025-12-25 23:00", "2025-12-26 05:00"))
    assert data_integrity_gate(xmas, pd.Timestamp("2025-12-26 06:10", tz="UTC"), 60)[0]           # Christmas day
    night = _hourly(("2025-07-02 10:00", "2025-07-03 00:00"), ("2025-07-03 09:00", "2025-07-03 12:00"))
    assert not data_integrity_gate(night, pd.Timestamp("2025-07-03 13:10", tz="UTC"), 60)[0]      # real 9 h hole
    midday = _hourly(("2026-05-26 01:00", "2026-05-26 09:00"), ("2026-05-26 14:00", "2026-05-26 18:00"))
    assert not data_integrity_gate(midday, pd.Timestamp("2026-05-26 19:10", tz="UTC"), 60)[0]     # real hole


def test_g2_expected_net_r_only_extra_costs():
    e = expected_net_r(0.20, 4000, 3960, live_spread=0.24, model_spread=0.24)
    assert e["net_r"] == 0.20 and e["extra_cost_r"] == 0.0
    e = expected_net_r(0.20, 4000, 3996, live_spread=0.64, model_spread=0.24)   # +0.40 on a $4 stop = 0.1R
    assert e["net_r"] == pytest.approx(0.10)
    e = expected_net_r(0.20, 4000, 3999, live_spread=0.24, model_spread=0.24, extra_swap_usd_per_lot=-50, nights=2)
    assert e["net_r"] == pytest.approx(0.20 - 1.0)
    assert expected_net_r(None, 4000, 3960, 0.2, 0.2)["net_r"] is None


def test_parity_gates_disabled_returns_identical_record():
    assert apply_gates(REC, {"enabled": False}, bars=None) == REC
    assert apply_gates(REC, None) == REC


def test_gates_turn_trade_into_wait_but_never_create_one():
    out = apply_gates(REC, {"enabled": True}, bars=bars(), lab_exp_r=0.01, live_spread=0.24, now=NOW)
    assert out["action"] == "WAIT" and out["plan"] is None and any("G2" in w for w in out["wait"])
    ok = apply_gates(REC, {"enabled": True}, bars=bars(), lab_exp_r=0.20, live_spread=0.24, now=NOW)
    assert ok["action"] == "BUY" and ok["plan"] == REC["plan"]          # size/stop untouched
    w = apply_gates({**REC, "action": "WAIT", "plan": None}, {"enabled": True}, bars=bars(), lab_exp_r=0.5, now=NOW)
    assert w["action"] == "WAIT"
    stale = apply_gates(REC, {"enabled": True}, bars=bars(), lab_exp_r=0.5, now=NOW + pd.Timedelta(hours=6))
    assert stale["action"] == "WAIT"


def fill(slip=0.05, spread=0.25, lat=200, filled=True):
    return Fill("2026-12-09", 1, 4000.0, 4000.0 + slip if filled else None, spread, lat, 0.24, 0.05)


def test_g3_no_evidence_does_not_block():
    q = ExecutionQuality()
    for _ in range(5):
        q.record(fill(slip=5.0))
    assert q.entries_allowed() == (True, []) and q.stats()["status"] == "NO_EVIDENCE"


def test_g3_blocks_on_deterioration_and_recovers():
    q = ExecutionQuality(window=10, min_fills=10)
    for _ in range(10):
        q.record(fill())
    assert q.entries_allowed()[0]
    for _ in range(10):
        q.record(fill(slip=0.30))
    ok, r = q.entries_allowed()
    assert not ok and any("slippage" in x for x in r)
    q2 = ExecutionQuality(window=10, min_fills=10)
    for i in range(10):
        q2.record(fill(filled=i % 3 != 0))
    assert any("reject" in x for x in q2.entries_allowed()[1])
    q3 = ExecutionQuality(window=10, min_fills=10)
    for _ in range(10):
        q3.record(fill(spread=0.60, lat=3000))
    r3 = q3.entries_allowed()[1]
    assert any("spread" in x for x in r3) and any("latency" in x for x in r3)
    out = apply_gates(REC, {"enabled": True}, bars=bars(), lab_exp_r=0.5, exec_q=q, now=NOW)
    assert out["action"] == "WAIT"


@pytest.mark.parametrize("t,label", [
    ({"r": 1.2}, "WIN"),
    ({"r": -1, "slippage": 0.9}, "EXECUTION_FAILURE"),
    ({"r": -1, "side": 1, "regime_entry_dir": -1}, "INVALID_THESIS"),
    ({"r": -1, "side": 1, "regime_entry_dir": 1, "mfe_r": 0.1, "minutes": 30}, "POOR_ENTRY"),
    ({"r": -1, "side": 1, "regime_entry_dir": 1, "regime_exit_dir": -1, "mfe_r": 0.5, "minutes": 600},
     "REGIME_CHANGE"),
    ({"r": -1, "side": 1, "regime_entry_dir": 1, "regime_exit_dir": 1, "mfe_r": 1.5, "minutes": 900},
     "STOP_TARGET_EFFECT"),
    ({"r": -1, "side": 1, "regime_entry_dir": 0, "regime_exit_dir": 0, "mfe_r": 0.5, "minutes": 900},
     "NORMAL_VARIANCE"),
])
def test_postmortem_labels(t, label):
    assert classify_trade(t)["label"] == label


def test_journal_chain_detects_tampering(tmp_path):
    j = DecisionJournal(tmp_path / "j.jsonl")
    for i in range(3):
        j.append({"i": i, "action": "WAIT"})
    assert j.verify() == (True, 3)
    lines = (tmp_path / "j.jsonl").read_text().splitlines()
    lines[1] = lines[1].replace('"WAIT"', '"BUY"')
    (tmp_path / "j.jsonl").write_text("\n".join(lines) + "\n")
    assert j.verify() == (False, 2)
