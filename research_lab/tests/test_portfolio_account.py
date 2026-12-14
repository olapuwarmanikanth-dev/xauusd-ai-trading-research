import numpy as np
import pandas as pd
import pytest

from xr.capital_scenario import simulate_account
from xr.portfolio_account import simulate

LIM = {"risk_per_trade_pct": 1.0, "daily_loss_pct": 3.0, "weekly_loss_pct": 6.0, "max_drawdown_pct": 15.0,
       "max_total_risk_pct": 1.0, "max_consecutive_losses": 4, "pause_hours_after_streak": 24}
T0 = pd.Timestamp("2025-01-06 08:00", tz="UTC")


def tr(i, hours=2, pnl=10.0, dist=20.0, strat="a", gap_h=24, status="CLOSED", start=T0):
    e = start + pd.Timedelta(hours=gap_h * i)
    return {"entry_utc": e, "exit_utc": e + pd.Timedelta(hours=hours), "entry": 2000.0, "stop": 2000.0 - dist,
            "pnl_usd": pnl, "strategy": strat, "status": status}


def test_one_position_blocks_overlap():
    t = pd.DataFrame([tr(0, hours=10), {**tr(0, hours=1), "entry_utc": T0 + pd.Timedelta(hours=1),
                                         "exit_utc": T0 + pd.Timedelta(hours=2), "strategy": "b"}])
    out, s, _ = simulate(t, 10000, LIM, "ONE")
    assert s["taken"] == 1 and out.why.tolist() == ["", "slots_full"]


def test_below_min_lot_is_skipped_never_rounded_up():
    out, s, _ = simulate(pd.DataFrame([tr(0, dist=200.0)]), 1000, LIM)   # $10 risk, 0.01 lot needs $200
    assert s["taken"] == 0 and out.why.iat[0] == "below_min_lot"


def test_split3_never_exceeds_total_risk_and_three_slots():
    t = pd.DataFrame([{**tr(0, hours=50, strat=f"s{k}"), "entry_utc": T0 + pd.Timedelta(minutes=k)} for k in range(5)])
    out, s, _ = simulate(t, 10000, LIM, "SPLIT3")
    tk = out[out.taken]
    assert len(tk) == 3 and tk.risk_usd.sum() <= 100.0 + 1e-6 and (out.why == "slots_full").sum() == 2


def test_hard_latch_is_never_reset():
    rows = [tr(i, pnl=-20.0, gap_h=200) for i in range(25)] + [tr(25 + i, pnl=+200.0, gap_h=200) for i in range(10)]
    out, s, _ = simulate(pd.DataFrame(rows), 10000, {**LIM, "max_consecutive_losses": 99}, "ONE")
    assert s["dd_latch_utc"] is not None and not s["trading_allowed"]
    after = out[out.entry_utc > pd.Timestamp(s["dd_latch_utc"])]
    assert len(after) and (after.why == "dd_latch").all()


def test_open_trade_blocks_slot_and_adds_no_pnl():
    t = pd.DataFrame([tr(0, status="OPEN", pnl=-500.0), tr(1)])
    out, s, _ = simulate(t, 10000, LIM, "ONE")
    assert s["open"] == 1 and s["net"] == 0.0 and out.why.tolist() == ["", "slots_full"]


def test_streak8_quarantines_only_that_strategy():
    rows = [tr(i, pnl=-1.0, strat="bad", gap_h=30) for i in range(9)] + [tr(9, strat="good", gap_h=30)]
    out, s, _ = simulate(pd.DataFrame(rows), 10000, {**LIM, "max_consecutive_losses": 99}, "ONE", "STREAK8")
    assert "bad" in s["quarantined"] and out.why.iat[8] == "quarantined_streak8" and out.taken.iat[9]
    _, s2, _ = simulate(pd.DataFrame(rows), 10000, {**LIM, "max_consecutive_losses": 99}, "ONE", "NONE")
    assert s2["quarantined"] == {} and s2["taken"] == 10


def test_bad_variant_rejected():
    with pytest.raises(ValueError):
        simulate(pd.DataFrame([tr(0)]), 10000, LIM, "UNLIMITED")


def test_parity_with_capital_scenario_on_one_position_trades():
    class Eng:
        def lots_for(self, entry, stop, equity):
            raw = equity * 0.01 / (abs(entry - stop) * 100)
            lots = np.floor(raw / 0.01 + 1e-9) * 0.01
            return (round(lots, 8), 0.0) if lots >= 0.01 else (0.0, 0.0)
    rng = np.random.default_rng(3)
    rows = [tr(i, pnl=float(rng.choice([-20.0, 40.0])), dist=float(rng.uniform(5, 40)), gap_h=30) for i in range(120)]
    t = pd.DataFrame(rows)
    t["r"] = 0.0
    a, _ = simulate_account(t, 10000.0, Eng(), {**LIM, "max_consecutive_losses": 4})
    _, s, cl = simulate(t, 10000.0, LIM, "ONE")
    assert a.taken.sum() == s["taken"]
    assert abs(a[a.taken].equity.iloc[-1] - s["balance"]) < 1e-6
