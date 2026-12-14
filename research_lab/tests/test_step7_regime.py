"""Step 7 (2026-12-07): one causal regime definition; rules must beat the baseline on validation AND OOS."""

import numpy as np
import pandas as pd

from xr.regime import classify, latest


def bars(close, start="2020-01-01"):
    t = pd.date_range(start, periods=len(close), freq="4h", tz="UTC")
    c = pd.Series(close, dtype=float)
    o = c.shift().fillna(c.iloc[0])
    rng = np.random.default_rng(1)
    w = rng.uniform(0.5, 1.5, len(c))
    return pd.DataFrame({"time": t, "open": o, "high": np.maximum(o, c) + w, "low": np.minimum(o, c) - w, "close": c})


def test_trend_and_choppy_are_recognised():
    n = 900
    up = bars(1000 + np.arange(n) * 2.0 + np.random.default_rng(2).normal(0, 1, n))
    assert classify(up).direction.iloc[-1] == "strong_up"
    chop = bars(1000 + np.random.default_rng(3).normal(0, 3, n))
    assert classify(chop).direction.iloc[-200:].isin(["choppy", "range"]).mean() > 0.8


def test_labels_are_causal():
    x = bars(1000 + np.cumsum(np.random.default_rng(4).normal(0, 3, 900)))
    full = classify(x)
    part = classify(x.iloc[:700].reset_index(drop=True))
    cols = ["direction", "vol", "vol_change", "trend"]
    assert full.loc[:699, cols].reset_index(drop=True).equals(part[cols])


def test_news_and_shock_mark_abnormal():
    x = bars(1000 + np.cumsum(np.random.default_rng(5).normal(0, 3, 900)))
    ev = [x.time.iloc[800] + pd.Timedelta(hours=5)]                 # 1 h after bar 800 becomes available
    b = classify(x, events=ev)
    assert b.abnormal.iloc[800] == 1 and b.abnormal.iloc[700] == 0
    assert "label" in latest(x)


def test_regime_rule_is_rejected_when_it_does_not_help_out_of_sample():
    from agents.regime_lab import RegimeLab
    lab = RegimeLab.__new__(RegimeLab)
    t = pd.date_range("2015-01-01", periods=600, freq="7D", tz="UTC")
    split = np.where(t < pd.Timestamp("2022-01-01", tz="UTC"), "train",
                     np.where(t < pd.Timestamp("2024-01-01", tz="UTC"), "validation", "oos"))
    choppy = np.arange(600) % 3 == 0
    r = np.where(choppy & (split == "train"), -1.0, 0.5)              # bad in train only ...
    r = np.where(choppy & (split != "train"), 2.0, r)                 # ... but GOOD later -> must be rejected
    tr = pd.DataFrame({"entry_utc": t, "exit_utc": t + pd.Timedelta(days=1), "r": r, "split": split,
                       "direction": np.where(choppy, "choppy", "strong_up"), "prio": 0.0})
    rules = lab.regime_rules(tr)
    assert rules and rules[0]["rule"] == "skip direction=choppy" and rules[0]["verdict"] == "REJECTED"
