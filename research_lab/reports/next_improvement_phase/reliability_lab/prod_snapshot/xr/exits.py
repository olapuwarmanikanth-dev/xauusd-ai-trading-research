"""Advanced exit rules, each with its own backtest (Step 9, 2026-12-07).

A rule is checked on H1 CLOSES between a trade's entry and its original exit. If it fires at close t BEFORE the
original exit, the trade leaves at that close (minus spread / slippage); because the original exit came later,
neither the stop nor the target had been touched before t - so the replacement is exact at H1-close granularity.
Stops are never widened by any rule.

  time_exit        after `hours` without reaching +0.5 R
  invalidation     H1 close at or beyond -0.5 R (cut a failing idea before the full stop)
  momentum_fade    after +1 R was reached, RSI(14) H1 crosses 50 against the trade
  opposite_mss     an opposite market-structure shift (xr.price_action) on H1
A rule is ACCEPTED only if expectancy improves on validation AND OOS versus the unchanged trades."""

import numpy as np
import pandas as pd

from xr import indicators as ind
from xr.price_action import features

RULES = ("time_exit", "invalidation", "momentum_fade", "opposite_mss")


def prepare(h1: pd.DataFrame) -> pd.DataFrame:
    h = h1.reset_index(drop=True).copy()
    h["close_time"] = h.time + pd.Timedelta(hours=1)
    h["rsi"] = ind.rsi(h.close, 14)
    pa = features(h)
    h["mss_up"], h["mss_dn"] = pa.mss_up, pa.mss_dn
    return h


def apply(tr: pd.DataFrame, h: pd.DataFrame, rule: str, hours: int = 24, cost: float = 0.30) -> pd.Series:
    ct = h.close_time.dt.tz_convert(None).to_numpy().astype("datetime64[ns]")
    out = tr.r.to_numpy(dtype=float).copy()
    for k, t in enumerate(tr.itertuples()):
        risk = abs(t.entry - t.stop)
        if risk <= 0:
            continue
        a = np.searchsorted(ct, np.datetime64(pd.Timestamp(t.entry_utc).tz_convert(None), "ns"), side="right")
        b = np.searchsorted(ct, np.datetime64(pd.Timestamp(t.exit_utc).tz_convert(None), "ns"), side="left")
        if b <= a:
            continue
        seg = h.iloc[a:b]
        r_close = (seg.close.to_numpy() - t.entry) * t.direction / risk
        best = np.maximum.accumulate((np.where(t.direction == 1, seg.high, seg.low) - t.entry) * t.direction / risk)
        fire = np.zeros(len(seg), bool)
        if rule == "time_exit":
            age = (seg.close_time - pd.Timestamp(t.entry_utc)).dt.total_seconds().to_numpy() / 3600
            fire = (age >= hours) & (best < 0.5)
        elif rule == "invalidation":
            fire = r_close <= -0.5
        elif rule == "momentum_fade":
            rsi = seg.rsi.to_numpy()
            prev = np.r_[np.nan, rsi[:-1]]
            cross = (prev > 50) & (rsi <= 50) if t.direction == 1 else (prev < 50) & (rsi >= 50)
            fire = (best >= 1.0) & cross
        elif rule == "opposite_mss":
            fire = (seg.mss_dn.to_numpy() == 1) if t.direction == 1 else (seg.mss_up.to_numpy() == 1)
        if fire.any():
            i = int(np.argmax(fire))
            out[k] = r_close[i] - cost / risk
    return pd.Series(out, index=tr.index)


def study(tr: pd.DataFrame, h1: pd.DataFrame, split_col: str = "split") -> dict:
    h = prepare(h1)
    base = {s: float(tr[tr[split_col] == s].r.mean()) for s in ("train", "validation", "oos")}
    res = {}
    for rule in RULES:
        r = apply(tr, h, rule)
        e = {s: round(float(r[tr[split_col] == s].mean()), 4) for s in base}
        better = all(e[s] > base[s] for s in ("validation", "oos"))
        res[rule] = {"exp_r": e, "verdict": "ACCEPTED" if better else "REJECTED"}
    return {"base_exp_r": {k: round(v, 4) for k, v in base.items()}, "rules": res}
