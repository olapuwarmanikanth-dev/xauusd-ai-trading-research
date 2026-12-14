"""Second strategy batch (operator 2026-12-05): ICT time models, classic indicators, patterns, pivots, round numbers,
seasonality and NFP. Same contract as library.py: f(df, p) -> (signal +1/-1/0 at the signal bar's close, target).
Every value at row i uses rows <= i only (the no-look-ahead test runs over every family)."""

import numpy as np
import pandas as pd

from xr import indicators as ind


def _ny(df):
    return df.time.dt.tz_convert("America/New_York")


def _first_per_day(sig, day):
    taken = sig.ne(0).astype(int).groupby(day).cumsum()
    return sig.where(sig.ne(0) & (taken == 1), 0)


def silver_bullet(df, p):
    """ICT Silver Bullet: inside the NY window (10-11 or 14-15 New York time) a fair value gap forms in the
    direction of the move -> trade at that bar's close (first per window/day)."""
    ny = _ny(df)
    h0 = p["window"]
    inwin = (ny.dt.hour == h0)
    bull = df.low > df.high.shift(2)
    bear = df.high < df.low.shift(2)
    sig = (bull & inwin).astype(int) - (bear & inwin).astype(int)
    return _first_per_day(sig, ny.dt.date), None


def power_of_3(df, p):
    """ICT Power of 3 / Judas swing: Asian range (00-07 UTC); during London (07-12 UTC) a bar sweeps one side and
    closes back inside -> trade toward the other side; target = the opposite Asian extreme."""
    h, day = df.time.dt.hour, df.time.dt.floor("D")
    asia = h < 7
    hi = df.high.where(asia).groupby(day).transform("max")
    lo = df.low.where(asia).groupby(day).transform("min")
    london = (h >= 7) & (h < 12)
    short = london & (df.high > hi) & (df.close < hi)
    long_ = london & (df.low < lo) & (df.close > lo)
    sig = _first_per_day(long_.astype(int) - short.astype(int), day)
    tgt = pd.Series(np.where(sig > 0, hi, np.where(sig < 0, lo, np.nan)), index=df.index)
    return sig, tgt


def ote_fib(df, p):
    """ICT Optimal Trade Entry: last swing low L then swing high H (up impulse); price retraces into the
    0.618-0.79 zone and closes back above 0.618 -> long. Mirror for a down impulse."""
    fh, fl = ind.fractals(df, p["k"])
    H, L = fh.ffill().shift(1), fl.ffill().shift(1)
    th = fh.notna().cumsum().where(fh.notna()).ffill().shift(1)             # order of the last swings
    tl = fl.notna().cumsum().where(fl.notna()).ffill().shift(1)
    hi_idx = pd.Series(np.where(fh.notna(), np.arange(len(df)), np.nan)).ffill().shift(1)
    lo_idx = pd.Series(np.where(fl.notna(), np.arange(len(df)), np.nan)).ffill().shift(1)
    up = hi_idx > lo_idx
    rng = H - L
    z1, z2 = H - p["fib_a"] * rng, H - p["fib_b"] * rng                       # 0.618 and 0.79 below H
    long_ = up & (df.low <= z1) & (df.low >= z2 - 0.1 * rng) & (df.close > z1)
    d1, d2 = L + p["fib_a"] * rng, L + p["fib_b"] * rng
    short = ~up & (df.high >= d1) & (df.high <= d2 + 0.1 * rng) & (df.close < d1)
    del th, tl
    return long_.astype(int) - short.astype(int), None


def orb_ny(df, p):
    """New York Opening Range Breakout: range of 09:30 to 09:30 + minutes (NY time); first close beyond it later
    that morning (until 12:00 NY)."""
    ny = _ny(df)
    m = ny.dt.hour * 60 + ny.dt.minute
    a, b = 570, 570 + p["minutes"]
    day = ny.dt.date
    rng = (m >= a) & (m < b)
    hi = df.high.where(rng).groupby(day).transform("max")
    lo = df.low.where(rng).groupby(day).transform("min")
    after = (m >= b) & (m < 720)
    sig = (after & (df.close > hi)).astype(int) - (after & (df.close < lo)).astype(int)
    return _first_per_day(sig, day), None


def supertrend(df, p):
    a = ind.atr(df, p["n"]).to_numpy()
    hl2 = ((df.high + df.low) / 2).to_numpy()
    c = df.close.to_numpy()
    up, dn = hl2 - p["mult"] * a, hl2 + p["mult"] * a
    trend = np.zeros(len(c), dtype=int)
    fu, fd = up.copy(), dn.copy()
    for i in range(1, len(c)):
        if np.isnan(a[i]):
            continue
        fu[i] = max(up[i], fu[i - 1]) if c[i - 1] > fu[i - 1] and not np.isnan(fu[i - 1]) else up[i]
        fd[i] = min(dn[i], fd[i - 1]) if c[i - 1] < fd[i - 1] and not np.isnan(fd[i - 1]) else dn[i]
        trend[i] = 1 if c[i] > fd[i - 1] else -1 if c[i] < fu[i - 1] else trend[i - 1]
    t = pd.Series(trend, index=df.index)
    return ((t == 1) & (t.shift(1) == -1)).astype(int) - ((t == -1) & (t.shift(1) == 1)).astype(int), None


def ichimoku(df, p):
    """Tenkan/Kijun cross with price on the right side of the cloud; the cloud at bar i was computed 26 bars ago."""
    def mid(n):
        return (df.high.rolling(n).max() + df.low.rolling(n).min()) / 2
    tenkan, kijun = mid(p["tenkan"]), mid(p["kijun"])
    span_a = ((tenkan + kijun) / 2).shift(p["kijun"])
    span_b = mid(p["senkou"]).shift(p["kijun"])
    top, bot = np.maximum(span_a, span_b), np.minimum(span_a, span_b)
    x = np.sign((tenkan > kijun).astype(int).diff().fillna(0))
    return ((x > 0) & (df.close > top)).astype(int) - ((x < 0) & (df.close < bot)).astype(int), None


def psar(df, p):
    h, l = df.high.to_numpy(), df.low.to_numpy()
    n = len(h)
    sar, trend = np.full(n, np.nan), np.zeros(n, dtype=int)
    if n < 3:
        return pd.Series(0, index=df.index), None
    up, af, ep, s = True, p["step"], h[0], l[0]
    for i in range(1, n):
        s = s + af * (ep - s)
        if up:
            s = min(s, l[i - 1], l[i - 2] if i > 1 else l[i - 1])
            if l[i] < s:
                up, s, ep, af = False, ep, l[i], p["step"]
            elif h[i] > ep:
                ep, af = h[i], min(af + p["step"], p["max_af"])
        else:
            s = max(s, h[i - 1], h[i - 2] if i > 1 else h[i - 1])
            if h[i] > s:
                up, s, ep, af = True, ep, h[i], p["step"]
            elif l[i] < ep:
                ep, af = l[i], min(af + p["step"], p["max_af"])
        sar[i], trend[i] = s, 1 if up else -1
    t = pd.Series(trend, index=df.index)
    return ((t == 1) & (t.shift(1) == -1)).astype(int) - ((t == -1) & (t.shift(1) == 1)).astype(int), None


def adx_dmi(df, p):
    n = p["n"]
    up, dn = df.high.diff(), -df.low.diff()
    pdm = up.where((up > dn) & (up > 0), 0.0)
    mdm = dn.where((dn > up) & (dn > 0), 0.0)
    tr = ind.atr(df, n)
    pdi = 100 * pdm.ewm(alpha=1 / n, adjust=False, min_periods=n).mean() / tr
    mdi = 100 * mdm.ewm(alpha=1 / n, adjust=False, min_periods=n).mean() / tr
    adx = (100 * (pdi - mdi).abs() / (pdi + mdi)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    x = np.sign((pdi > mdi).astype(int).diff().fillna(0))
    return ((x > 0) & (adx > p["adx_min"])).astype(int) - ((x < 0) & (adx > p["adx_min"])).astype(int), None


def stochastic(df, p):
    lo, hi = df.low.rolling(p["k"]).min(), df.high.rolling(p["k"]).max()
    k = 100 * (df.close - lo) / (hi - lo).replace(0, np.nan)
    d = k.rolling(p["d"]).mean()
    x = np.sign((k > d).astype(int).diff().fillna(0))
    return ((x > 0) & (d < p["lo"])).astype(int) - ((x < 0) & (d > p["hi"])).astype(int), None


def squeeze_breakout(df, p):
    """TTM-style squeeze: Bollinger bands inside Keltner channels for >= min_bars, then the first close outside
    the Bollinger band -> breakout trade."""
    mid, bu, bl = ind.bollinger(df.close, p["n"], 2.0)
    a = ind.atr(df, p["n"])
    ku, kl = mid + p["kc_mult"] * a, mid - p["kc_mult"] * a
    sq = (bu < ku) & (bl > kl)
    run = sq.astype(int).groupby((~sq).cumsum()).cumsum().shift(1).fillna(0)
    fired = ~sq & (run >= p["min_bars"])
    return (fired & (df.close > bu)).astype(int) - (fired & (df.close < bl)).astype(int), None


def pivot_points(df, p):
    """Classic daily pivots from the PREVIOUS UTC day: a rejection at S1 (low touches, close above) -> long to P;
    at R1 -> short to P. mode 'break': close through R1 -> long, through S1 -> short."""
    day = df.time.dt.floor("D")
    d = df.groupby(day).agg(h=("high", "max"), l=("low", "min"), c=("close", "last")).shift(1)
    P = (d.h + d.l + d.c) / 3
    r1, s1 = (2 * P - d.l).reindex(day).to_numpy(), (2 * P - d.h).reindex(day).to_numpy()
    P = P.reindex(day).to_numpy()
    if p["mode"] == "break":
        long_ = (df.close > r1) & (df.close.shift(1) <= r1)
        short = (df.close < s1) & (df.close.shift(1) >= s1)
        return long_.astype(int) - short.astype(int), None
    long_ = (df.low <= s1) & (df.close > s1)
    short = (df.high >= r1) & (df.close < r1)
    return long_.astype(int) - short.astype(int), pd.Series(P, index=df.index)


def round_numbers(df, p):
    """Psychological levels every `step` dollars: a bar pierces a level and closes back on the other side with a
    wick >= wick_frac of its range -> fade (rejection)."""
    lvl_below = np.floor(df.close / p["step"]) * p["step"]
    lvl_above = lvl_below + p["step"]
    rng = (df.high - df.low).replace(0, np.nan)
    lw = (df[["open", "close"]].min(axis=1) - df.low) / rng
    uw = (df.high - df[["open", "close"]].max(axis=1)) / rng
    long_ = (df.low < lvl_below) & (lw >= p["wick_frac"])
    short = (df.high > lvl_above) & (uw >= p["wick_frac"])
    return long_.astype(int) - short.astype(int), None


def inside_bar(df, p):
    """Inside bar (or NR-n narrowest range) mother bar; the next bar closing beyond the mother bar -> breakout."""
    rng = df.high - df.low
    if p["mode"] == "nr":
        mother = rng.eq(rng.rolling(p["n"]).min())
    else:
        mother = (df.high < df.high.shift(1)) & (df.low > df.low.shift(1))
    mh, ml = df.high.where(mother).shift(1), df.low.where(mother).shift(1)
    return (df.close > mh).astype(int) - (df.close < ml).astype(int), None


def candle_patterns(df, p):
    """Engulfing / pin bar after a short move against it (close vs close n bars ago)."""
    o, c, h, l = df.open, df.close, df.high, df.low
    down, up = c.shift(1) < c.shift(1 + p["n"]), c.shift(1) > c.shift(1 + p["n"])
    if p["pattern"] == "engulfing":
        bull = (c > o) & (c.shift(1) < o.shift(1)) & (c >= o.shift(1)) & (o <= c.shift(1))
        bear = (c < o) & (c.shift(1) > o.shift(1)) & (c <= o.shift(1)) & (o >= c.shift(1))
    else:
        rng = (h - l).replace(0, np.nan)
        bull = ((df[["open", "close"]].min(axis=1) - l) / rng >= 0.6)
        bear = ((h - df[["open", "close"]].max(axis=1)) / rng >= 0.6)
    return (bull & down).astype(int) - (bear & up).astype(int), None


def double_top_bottom(df, p):
    """Two swing lows within tol x ATR, then a close above the highest high between them -> long (double bottom).
    Mirror for double top."""
    fh, fl = ind.fractals(df, p["k"])
    a = ind.atr(df)
    l1, l2 = fl.dropna().shift(1).reindex(df.index).ffill(), fl.ffill()
    h1, h2 = fh.dropna().shift(1).reindex(df.index).ffill(), fh.ffill()
    neck_up = df.high.rolling(p["lookback"]).max().shift(1)
    neck_dn = df.low.rolling(p["lookback"]).min().shift(1)
    dbl_b = ((l1 - l2).abs() <= p["tol_atr"] * a).shift(1, fill_value=False)
    dbl_t = ((h1 - h2).abs() <= p["tol_atr"] * a).shift(1, fill_value=False)
    long_ = dbl_b & (df.close > neck_up) & (df.close.shift(1) <= neck_up.shift(1))
    short = dbl_t & (df.close < neck_dn) & (df.close.shift(1) >= neck_dn.shift(1))
    return long_.astype(int) - short.astype(int), None


def wyckoff_spring(df, p):
    """Range of the previous n bars; a bar breaks below it and closes back inside (spring) -> long; upthrust
    mirror. Target = the opposite side of the range."""
    hi, lo = ind.donchian(df, p["n"])
    long_ = (df.low < lo) & (df.close > lo)
    short = (df.high > hi) & (df.close < hi)
    sig = long_.astype(int) - short.astype(int)
    return sig, pd.Series(np.where(sig > 0, hi, np.where(sig < 0, lo, np.nan)), index=df.index)


def heikin_ashi(df, p):
    hc = (df.open + df.high + df.low + df.close) / 4
    ho = hc.copy()
    ho_arr, hc_arr = ho.to_numpy().copy(), hc.to_numpy()
    o, c = df.open.to_numpy(), df.close.to_numpy()
    ho_arr[0] = (o[0] + c[0]) / 2
    for i in range(1, len(ho_arr)):
        ho_arr[i] = (ho_arr[i - 1] + hc_arr[i - 1]) / 2
    ho = pd.Series(ho_arr, index=df.index)
    hh, hl = np.maximum(df.high, np.maximum(ho, hc)), np.minimum(df.low, np.minimum(ho, hc))
    bull = (hc > ho) & (np.minimum(ho, hc) - hl <= 1e-9)                     # no lower shadow = strong
    bear = (hc < ho) & (hh - np.maximum(ho, hc) <= 1e-9)
    run_b = bull.astype(int).groupby((~bull).cumsum()).cumsum()
    run_s = bear.astype(int).groupby((~bear).cumsum()).cumsum()
    return (run_b == p["confirm"]).astype(int) - (run_s == p["confirm"]).astype(int), None


def monday_gap_fade(df, p):
    """Monday's first bar opens away from Friday's last close by > k x ATR -> fade the gap; target = Friday close."""
    a = ind.atr(df).shift(1)
    new_week = df.time.diff() > pd.Timedelta(hours=24)
    gap = df.open - df.close.shift(1)
    sig = (new_week & (gap < -p["k"] * a)).astype(int) - (new_week & (gap > p["k"] * a)).astype(int)
    return sig, pd.Series(np.where(sig != 0, df.close.shift(1), np.nan), index=df.index)


def dow_seasonal(df, p):
    """Seasonality: one trade in direction `dir` at the first bar of UTC hour `hour` on weekday `dow`
    (0 = Monday). Pure calendar effect test; validation decides whether it is real."""
    t = df.time
    hit = (t.dt.dayofweek == p["dow"]) & (t.dt.hour == p["hour"]) & (t.dt.minute == 0)
    return hit.astype(int) * (1 if p["dir"] >= 0 else -1), None


def nfp_breakout(df, p):
    """US Non-Farm Payrolls (first Friday of the month, 08:30 New York - rule-based dates; months where NFP moved
    to the second Friday are not modelled): range of the `pre` minutes before the release; first close beyond it
    in the next 60 minutes -> trade."""
    ny = _ny(df)
    first_fri = (ny.dt.dayofweek == 4) & (ny.dt.day <= 7)
    m = ny.dt.hour * 60 + ny.dt.minute
    day = ny.dt.date
    pre = first_fri & (m >= 510 - p["pre"]) & (m < 510)
    hi = df.high.where(pre).groupby(day).transform("max")
    lo = df.low.where(pre).groupby(day).transform("min")
    after = first_fri & (m >= 510) & (m < 570)
    sig = (after & (df.close > hi)).astype(int) - (after & (df.close < lo)).astype(int)
    return _first_per_day(sig, day), None


FAMILIES2 = {
    "silver_bullet": (silver_bullet, {"window": 10}),
    "power_of_3": (power_of_3, {}),
    "ote_fib": (ote_fib, {"k": 3, "fib_a": 0.618, "fib_b": 0.79}),
    "orb_ny": (orb_ny, {"minutes": 30}),
    "supertrend": (supertrend, {"n": 10, "mult": 3.0}),
    "ichimoku": (ichimoku, {"tenkan": 9, "kijun": 26, "senkou": 52}),
    "psar": (psar, {"step": 0.02, "max_af": 0.2}),
    "adx_dmi": (adx_dmi, {"n": 14, "adx_min": 25}),
    "stochastic": (stochastic, {"k": 14, "d": 3, "lo": 20, "hi": 80}),
    "squeeze_breakout": (squeeze_breakout, {"n": 20, "kc_mult": 1.5, "min_bars": 6}),
    "pivot_points": (pivot_points, {"mode": "bounce"}),
    "round_numbers": (round_numbers, {"step": 10.0, "wick_frac": 0.5}),
    "inside_bar": (inside_bar, {"mode": "inside", "n": 7}),
    "candle_patterns": (candle_patterns, {"pattern": "engulfing", "n": 3}),
    "double_top_bottom": (double_top_bottom, {"k": 3, "tol_atr": 0.3, "lookback": 30}),
    "wyckoff_spring": (wyckoff_spring, {"n": 40}),
    "heikin_ashi": (heikin_ashi, {"confirm": 2}),
    "monday_gap_fade": (monday_gap_fade, {"k": 0.5}),
    "dow_seasonal": (dow_seasonal, {"dow": 4, "hour": 13, "dir": 1}),
    "nfp_breakout": (nfp_breakout, {"pre": 30}),
}
SPACES2 = {
    "silver_bullet": {"window": ("int", 10, 14)},
    "ote_fib": {"k": ("int", 2, 5), "fib_a": ("float", 0.5, 0.7), "fib_b": ("float", 0.71, 0.886)},
    "orb_ny": {"minutes": ("int", 15, 60)},
    "supertrend": {"n": ("int", 7, 21), "mult": ("float", 1.5, 4.0)},
    "ichimoku": {"tenkan": ("int", 7, 12), "kijun": ("int", 20, 34), "senkou": ("int", 40, 70)},
    "psar": {"step": ("float", 0.01, 0.04), "max_af": ("float", 0.1, 0.3)},
    "adx_dmi": {"n": ("int", 10, 21), "adx_min": ("int", 15, 35)},
    "stochastic": {"k": ("int", 5, 21), "d": ("int", 2, 5), "lo": ("int", 10, 30), "hi": ("int", 70, 90)},
    "squeeze_breakout": {"n": ("int", 14, 30), "kc_mult": ("float", 1.0, 2.0), "min_bars": ("int", 3, 15)},
    "round_numbers": {"step": ("float", 5.0, 50.0), "wick_frac": ("float", 0.3, 0.7)},
    "inside_bar": {"n": ("int", 4, 9)},
    "candle_patterns": {"n": ("int", 2, 8)},
    "double_top_bottom": {"k": ("int", 2, 5), "tol_atr": ("float", 0.1, 0.6), "lookback": ("int", 15, 60)},
    "wyckoff_spring": {"n": ("int", 20, 80)},
    "heikin_ashi": {"confirm": ("int", 1, 4)},
    "monday_gap_fade": {"k": ("float", 0.2, 1.5)},
    "dow_seasonal": {"dow": ("int", 0, 4), "hour": ("int", 7, 19), "dir": ("int", -1, 1)},
    "nfp_breakout": {"pre": ("int", 15, 60)},
}
CATEGORIES2 = {
    "ICT Silver Bullet": ["silver_bullet"], "ICT Power of 3 / AMD / Judas swing": ["power_of_3"],
    "ICT OTE (Fibonacci 61.8-79 %)": ["ote_fib"], "Opening Range Breakout (NY)": ["orb_ny"],
    "Supertrend": ["supertrend"], "Ichimoku": ["ichimoku"], "Parabolic SAR": ["psar"], "ADX / DMI": ["adx_dmi"],
    "Stochastic": ["stochastic"], "Squeeze breakout (TTM)": ["squeeze_breakout"], "Pivot points": ["pivot_points"],
    "Round numbers": ["round_numbers"], "Inside bar / NR": ["inside_bar"], "Candlestick patterns": ["candle_patterns"],
    "Double top / bottom": ["double_top_bottom"], "Wyckoff spring / upthrust": ["wyckoff_spring"],
    "Heikin Ashi": ["heikin_ashi"], "Seasonality": ["monday_gap_fade", "dow_seasonal"], "News (NFP)": ["nfp_breakout"],
}
