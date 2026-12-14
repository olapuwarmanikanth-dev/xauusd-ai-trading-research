"""Step 9 (2026-12-07): price-action rules are explicit and causal."""

import numpy as np
import pytest
import pandas as pd

from xr.price_action import confirmed_swings, features, summary


def walk(n=600, seed=7):
    rng = np.random.default_rng(seed)
    c = 2000 + np.cumsum(rng.normal(0, 2, n))
    o = np.r_[c[0], c[:-1]]
    w = rng.uniform(0.2, 2.5, (2, n))
    return pd.DataFrame({"time": pd.date_range("2024-01-01", periods=n, freq="1h", tz="UTC"), "open": o,
                         "high": np.maximum(o, c) + w[0], "low": np.minimum(o, c) - w[1], "close": c,
                         "tick_volume": rng.integers(50, 300, n)})


def test_every_feature_is_causal():
    d = walk()
    full = features(d)
    part = features(d.iloc[:450].reset_index(drop=True))
    for col in full.columns:
        a, b = full[col].iloc[:450].reset_index(drop=True), part[col]
        assert a.astype(str).equals(b.astype(str)), col


def test_swings_become_known_only_after_confirmation():
    d = walk(50)
    d.loc[20, "high"] = 3000.0
    s = confirmed_swings(d, 2)
    assert s.swing_high.iloc[21] != 3000.0 and s.swing_high.iloc[22] == 3000.0


def test_rejection_and_failed_breakout_and_zone():
    d = walk(300)
    i = 299
    d.loc[i, ["open", "close", "high", "low"]] = [2000.0, 2001.0, 2001.5, 1990.0]   # long lower wick, close on top
    f = features(d)
    assert f.rejection_up.iloc[i] == 1
    hi = f.range_hi.iloc[-2]
    d2 = d.copy()
    d2.loc[i, ["open", "high", "low", "close"]] = [hi - 1, hi + 3, hi - 2, hi - 1.5]   # pokes above, closes below
    assert features(d2).failed_breakout_up.iloc[i] == 1
    s = summary(d)
    assert s["zone"] in ("premium", "discount", "equilibrium") and isinstance(s["recent_events"], list)


def test_exit_rule_replaces_only_trades_that_fire_before_the_original_exit():
    from xr.exits import apply, prepare
    d = walk(300)
    d["close"] = 2000.0
    d["open"], d["high"], d["low"] = 2000.0, 2000.5, 1999.5
    d.loc[100:, ["open", "high", "low", "close"]] = [1996.0, 1996.5, 1995.5, 1996.0]   # -0.8 R from bar 100
    h = prepare(d)
    tr = pd.DataFrame({"entry_utc": [d.time[90]], "exit_utc": [d.time[150]], "direction": [1], "entry": [2000.0],
                       "stop": [1995.0], "target": [2010.0], "r": [-1.0]})
    r = apply(tr, h, "invalidation", cost=0.0)
    assert r.iat[0] == pytest.approx(-0.8)                      # cut at -0.8 R instead of the full -1 R
    late = tr.assign(exit_utc=[d.time[95]])                       # original exit before the rule could fire
    assert apply(late, h, "invalidation").iat[0] == -1.0
