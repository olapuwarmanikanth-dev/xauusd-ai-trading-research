"""xr/capital_scenario.py: production sizing, min-lot skip, halts, hard DD latch (never reset)."""
import tempfile
from pathlib import Path

import pandas as pd

from xr import config
from xr.broker import load_spec
from xr.capital_scenario import SCENARIOS, simulate_account, summarize
from xr.db import DB
from xr.risk import RiskEngine

S = config.load()
ENG = RiskEngine(S, load_spec(S.root / "data/context/broker_spec.json"), DB(Path(tempfile.mkdtemp()) / "t.sqlite3"),
                 mode="paper", control_dir=Path(tempfile.mkdtemp()))
LIM = S["risk"]


def trades(rs, stop_dist=20.0, start="2026-01-05 10:00", gap_h=48):
    rows = []
    for i, r in enumerate(rs):
        e = pd.Timestamp(start, tz="UTC") + pd.Timedelta(hours=gap_h * i)
        rows.append({"entry_utc": e, "exit_utc": e + pd.Timedelta(hours=4), "entry": 4000.0, "stop": 4000.0 - stop_dist,
                     "r": r, "pnl_usd": r * stop_dist})
    return pd.DataFrame(rows)


def test_scenarios_are_the_operator_choice():
    assert SCENARIOS == {"A_2500": 2500.0, "B_10000": 10000.0}


def test_sizing_is_production_lots_for_rounded_down_and_min_lot_skip():
    o, _ = simulate_account(trades([1.0]), 10000.0, ENG, LIM)
    assert o.lots.iat[0] == ENG.lots_for(4000.0, 3980.0, 10000.0)[0] == 0.05
    o, _ = simulate_account(trades([1.0], stop_dist=72.0), 2500.0, ENG, LIM)   # $72 per 0.01 > $25 budget
    assert not o.taken.iat[0] and o.why.iat[0] == "below_min_lot"


def test_hard_latch_stops_forever_and_is_reproducible():
    rs = [-1.0] * 22 + [3.0] * 10       # ~0.8 % losses (lots rounded down), 5 days apart -> 15 % DD latch
    a, lat = simulate_account(trades(rs, gap_h=120), 10000.0, ENG, LIM)
    assert lat is not None
    after = a[a.entry_utc > lat]
    assert len(after) and (after.why == "dd_latch").all() and not after.taken.any()   # never reset, wins ignored
    b, lat2 = simulate_account(trades(rs, gap_h=120), 10000.0, ENG, LIM)
    assert lat2 == lat and a.equals(b)                                                  # restart -> same state
    assert summarize(a, 10000.0, lat)["trading_allowed"] is False


def test_streak_pause_and_daily_limit():
    o, _ = simulate_account(trades([-1.0] * 5, gap_h=6), 10000.0, ENG, LIM)
    assert o.why.iat[4] in ("streak_pause", "daily_loss")
    assert not o.taken.iat[4]
