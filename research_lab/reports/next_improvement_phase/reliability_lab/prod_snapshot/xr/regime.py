"""ONE regime definition for the whole project (Step 7, 2026-12-07). Used by the regime lab (history) and the analyst /
autonomous trader (live). Every feature is causal: the value of a bar uses that bar and earlier bars only.

Per H4 bar:
  direction   strong_up / strong_down (ADX >= 25, price on the EMA200 side, EMA50 slope agrees)
              weak_up / weak_down     (20 <= ADX < 25, or ADX >= 25 without full agreement)
              range                   (ADX < 20, efficiency ratio >= choppy_er)
              choppy                  (ADX < 20 and Kaufman efficiency ratio over 20 bars < choppy_er)
  volatility  low / mid / high        (ATR% percentile among the previous 500 bars: < 1/3, < 2/3, >= 2/3)
  vol_change  expansion / contraction / steady (ATR(5) / ATR(50) > 1.25 / < 0.80)
  abnormal    1 when an H1 bar in the last 4 h had a range >= 3 x ATR, or a scheduled FOMC / NFP is within 2 h
Legacy columns kept for earlier code: trend (up / down / range) and vol (low / mid / high)."""

import numpy as np
import pandas as pd

from xr import indicators as ind

CHOPPY_ER = 0.25


def adx(df: pd.DataFrame, n: int = 14) -> pd.Series:
    up, dn = df.high.diff(), -df.low.diff()
    pdm = np.where((up > dn) & (up > 0), up, 0.0)
    mdm = np.where((dn > up) & (dn > 0), dn, 0.0)
    tr = pd.concat([df.high - df.low, (df.high - df.close.shift()).abs(), (df.low - df.close.shift()).abs()],
                   axis=1).max(axis=1)
    a = 1.0 / n
    atr_ = tr.ewm(alpha=a, adjust=False).mean()
    pdi = 100 * pd.Series(pdm, index=df.index).ewm(alpha=a, adjust=False).mean() / atr_
    mdi = 100 * pd.Series(mdm, index=df.index).ewm(alpha=a, adjust=False).mean() / atr_
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return dx.ewm(alpha=a, adjust=False).mean()


def past_rank(x: pd.Series, window: int = 500) -> pd.Series:
    return x.rolling(window, min_periods=100).apply(lambda w: (w[:-1] < w[-1]).mean(), raw=True)


def efficiency_ratio(close: pd.Series, n: int = 20) -> pd.Series:
    return (close - close.shift(n)).abs() / close.diff().abs().rolling(n).sum()


def classify(h4: pd.DataFrame, h1: pd.DataFrame = None, events=None) -> pd.DataFrame:
    b = h4.copy().reset_index(drop=True)
    b["ema50"], b["ema200"] = ind.ema(b.close, 50), ind.ema(b.close, 200)
    b["atr"], b["adx"] = ind.atr(b), adx(b)
    b["er"] = efficiency_ratio(b.close)
    slope = b.ema50.diff(5)
    up_ok = (b.close > b.ema200) & (slope > 0)
    dn_ok = (b.close < b.ema200) & (slope < 0)
    strong, weak = b.adx >= 25, (b.adx >= 20)
    b["direction"] = np.select(
        [strong & up_ok, strong & dn_ok, weak & (slope > 0), weak & (slope < 0), b.er < CHOPPY_ER],
        ["strong_up", "strong_down", "weak_up", "weak_down", "choppy"], "range")
    b["trend"] = np.where(weak & up_ok, "up", np.where(weak & dn_ok, "down", "range"))     # legacy (ADX >= 20)
    b["vol_pct"] = past_rank(b.atr / b.close)
    b["vol"] = pd.cut(b.vol_pct, [-0.01, 1 / 3, 2 / 3, 1.01], labels=["low", "mid", "high"]).astype(str)
    ratio = ind.atr(b, 5) / ind.atr(b, 50)
    b["vol_change"] = np.where(ratio > 1.25, "expansion", np.where(ratio < 0.80, "contraction", "steady"))
    b["ext_atr"] = (b.close - b.ema200) / b.atr
    b["avail"] = b.time + pd.Timedelta(hours=4)
    b["shock"] = 0
    if h1 is not None and len(h1):
        h = h1.copy()
        h["shock"] = ((h.high - h.low) >= 3 * ind.atr(h).shift(1)).astype(int)
        h["avail"] = h.time + pd.Timedelta(hours=1)
        sh = h.set_index("avail").shock.rolling("4h").max().rename("shock_h1").reset_index()
        b = pd.merge_asof(b.sort_values("avail"), sh.sort_values("avail"), on="avail")
        b["shock"] = b.shock_h1.fillna(0).astype(int)
        b = b.drop(columns=["shock_h1"])
    b["abnormal"] = b.shock
    if events is not None and len(events):
        ev = np.sort(pd.to_datetime(pd.Series(events), utc=True).dt.tz_convert(None).to_numpy().astype("datetime64[ns]"))
        t = b.avail.dt.tz_convert(None).to_numpy().astype("datetime64[ns]")
        i = np.searchsorted(ev, t)
        nxt = np.abs((ev[np.minimum(i, len(ev) - 1)] - t) / np.timedelta64(1, "h"))
        prv = np.abs((t - ev[np.maximum(i - 1, 0)]) / np.timedelta64(1, "h"))
        b["abnormal"] = ((b.shock == 1) | (np.minimum(nxt, prv) <= 2)).astype(int)
    return b


def latest(h4: pd.DataFrame, h1: pd.DataFrame = None, events=None) -> dict:
    """Regime of the last CLOSED H4 bar, for the live analyst / trader."""
    b = classify(h4, h1, events).dropna(subset=["vol_pct"])
    if b.empty:
        return {"error": "not enough bars"}
    r = b.iloc[-1]
    return {"bar_utc": str(r.time), "direction": r.direction, "volatility": r.vol, "vol_change": r.vol_change,
            "abnormal": int(r.abnormal), "adx": round(float(r.adx), 1), "efficiency": round(float(r.er), 2),
            "label": f"{r.direction} / {r.vol} vol / {r.vol_change}" + (" / ABNORMAL" if r.abnormal else "")}
