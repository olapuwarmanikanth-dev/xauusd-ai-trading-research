"""Indicators on closed bars (value at row i uses rows <= i only - no look-ahead)."""

import numpy as np
import pandas as pd


def ema(x: pd.Series, n: int) -> pd.Series:
    return x.ewm(span=n, adjust=False, min_periods=n).mean()


def sma(x: pd.Series, n: int) -> pd.Series:
    return x.rolling(n, min_periods=n).mean()


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = df.close.shift(1)
    tr = pd.concat([df.high - df.low, (df.high - pc).abs(), (df.low - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def rsi(x: pd.Series, n: int = 14) -> pd.Series:
    d = x.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def macd(x: pd.Series, fast=12, slow=26, signal=9):
    m = ema(x, fast) - ema(x, slow)
    return m, ema(m, signal)


def bollinger(x: pd.Series, n=20, k=2.0):
    mid = sma(x, n)
    sd = x.rolling(n, min_periods=n).std()
    return mid, mid + k * sd, mid - k * sd


def donchian(df: pd.DataFrame, n: int):
    """Channel of the PREVIOUS n bars (excludes the current bar)."""
    return df.high.shift(1).rolling(n, min_periods=n).max(), df.low.shift(1).rolling(n, min_periods=n).min()


def fractals(df: pd.DataFrame, k: int = 2):
    """Swing high/low confirmed k bars later: value placed at the CONFIRMATION row (i + k), NaN elsewhere."""
    h, l = df.high, df.low
    win = 2 * k + 1
    is_h = h.rolling(win, center=True).max().eq(h) & h.rolling(win, center=True).count().eq(win)
    is_l = l.rolling(win, center=True).min().eq(l) & l.rolling(win, center=True).count().eq(win)
    return h.where(is_h).shift(k), l.where(is_l).shift(k)


def vwap_daily(df: pd.DataFrame) -> pd.Series:
    """Session VWAP anchored at 00:00 UTC, typical price weighted by tick volume."""
    tp = (df.high + df.low + df.close) / 3
    v = df.tick_volume.clip(lower=1).astype(float)
    day = df.time.dt.floor("D")
    return (tp * v).groupby(day).cumsum() / v.groupby(day).cumsum()
