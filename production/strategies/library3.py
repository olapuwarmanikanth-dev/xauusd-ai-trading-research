"""Third strategy batch (operator 2026-12-05): strategies collected from GitHub and classic public systems, re-coded
from their published RULES (no third-party code is imported or executed). Same contract as library.py:
f(df, p) -> (signal +1/-1/0 at the signal bar's close, optional target). Every value at row i uses rows <= i only.

Adaptation applied to all of them (documented in SOURCES3): the freqtrade originals are long-only crypto strategies with
percentage ROI tables; here every rule is mirrored for shorts and exits use the common ATR stop + RR target + max_hold,
so they are comparable with every other family and get the same costs, splits and validation."""

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view as _win

from strategies.library2 import _first_per_day
from xr import indicators as ind


# ---------------------------------------------------------------- causal indicator helpers
def _edge(long_, short_):
    l, s = long_.fillna(False).astype(bool), short_.fillna(False).astype(bool)
    return (l & ~l.shift(1, fill_value=False)).astype(int) - (s & ~s.shift(1, fill_value=False)).astype(int)


def _xup(a, b):
    return (a > b) & (a.shift(1) <= b.shift(1))


def _roll(x, n, fn):
    v = np.asarray(x, dtype=float)
    out = np.full(len(v), np.nan)
    if len(v) >= n:
        out[n - 1:] = fn(_win(v, n))
    return pd.Series(out, index=x.index)


def _wma(x, n):
    w = np.arange(1, n + 1, dtype=float)
    return _roll(x, n, lambda m: m @ w / w.sum())


def adx_di(df, n=14):
    up, dn = df.high.diff(), -df.low.diff()
    tr = ind.atr(df, n)
    pdi = 100 * up.where((up > dn) & (up > 0), 0.0).ewm(alpha=1 / n, adjust=False).mean() / tr
    mdi = 100 * dn.where((dn > up) & (dn > 0), 0.0).ewm(alpha=1 / n, adjust=False).mean() / tr
    adx = (100 * (pdi - mdi).abs() / (pdi + mdi)).ewm(alpha=1 / n, adjust=False).mean()
    return adx, pdi, mdi


def mfi(df, n=14):
    tp = (df.high + df.low + df.close) / 3
    mf = tp * df.tick_volume
    pos = mf.where(tp > tp.shift(1), 0.0).rolling(n).sum()
    neg = mf.where(tp < tp.shift(1), 0.0).rolling(n).sum()
    return 100 - 100 / (1 + pos / neg.replace(0, np.nan))


def cci(df, n=20):
    tp = (df.high + df.low + df.close) / 3
    md = _roll(tp, n, lambda m: np.abs(m - m.mean(axis=1, keepdims=True)).mean(axis=1))
    return (tp - tp.rolling(n).mean()) / (0.015 * md)


def cmo(x, n=14):
    d = x.diff()
    su, sd = d.clip(lower=0).rolling(n).sum(), (-d).clip(lower=0).rolling(n).sum()
    return 100 * (su - sd) / (su + sd)


def stoch_fast(df, n=5, d=3):
    ll, hh = df.low.rolling(n).min(), df.high.rolling(n).max()
    k = 100 * (df.close - ll) / (hh - ll)
    return k, k.rolling(d).mean()


def tema(x, n):
    e1 = ind.ema(x, n)
    e2 = ind.ema(e1, n)
    return 3 * e1 - 3 * e2 + ind.ema(e2, n)


def heikin(df):
    hc = ((df.open + df.high + df.low + df.close) / 4).to_numpy()
    ho = np.empty(len(hc))
    ho[0] = (df.open.iat[0] + df.close.iat[0]) / 2
    for i in range(1, len(hc)):
        ho[i] = (ho[i - 1] + hc[i - 1]) / 2
    return pd.Series(ho, index=df.index), pd.Series(hc, index=df.index)


def is_hammer(df, up=True):
    body = (df.close - df.open).abs()
    lo_w = np.minimum(df.open, df.close) - df.low
    hi_w = df.high - np.maximum(df.open, df.close)
    rng = (df.high - df.low).replace(0, np.nan)
    if up:
        return (lo_w >= 2 * body) & (hi_w <= 0.3 * rng) & (body > 0.05 * rng)
    return (hi_w >= 2 * body) & (lo_w <= 0.3 * rng) & (body > 0.05 * rng)


# ---------------------------------------------------------------- freqtrade-strategies (GitHub, 5.7k stars)
def adx_momentum(df, p):
    adx, pdi, mdi = adx_di(df, p["n"])
    mom = df.close - df.close.shift(p["n"])
    return _edge((adx > p["adx_min"]) & (mom > 0) & (pdi > p["adx_min"]) & (pdi > mdi),
                 (adx > p["adx_min"]) & (mom < 0) & (mdi > p["adx_min"]) & (mdi > pdi)), None


def adx_smas(df, p):
    adx, _, _ = adx_di(df, 14)
    f, s = ind.sma(df.close, p["fast"]), ind.sma(df.close, p["slow"])
    return ((adx > p["adx_min"]) & _xup(f, s)).astype(int) - ((adx > p["adx_min"]) & _xup(s, f)).astype(int), None


def awesome_macd(df, p):
    m, _ = ind.macd(df.close)
    hl2 = (df.high + df.low) / 2
    ao = ind.sma(hl2, 5) - ind.sma(hl2, 34)
    z = pd.Series(0.0, index=df.index)
    return ((m > 0) & _xup(ao, z)).astype(int) - ((m < 0) & _xup(z, ao)).astype(int), None


def bband_rsi(df, p):
    mid, up, lo = ind.bollinger(df.close, p["n"], p["k"])
    r = ind.rsi(df.close, 14)
    return _edge((r < p["rsi_lo"]) & (df.close < lo), (r > 100 - p["rsi_lo"]) & (df.close > up)), mid


def cmc_winner(df, p):
    c, m, o = cci(df, 14), mfi(df, 14), cmo(df.close, 14)
    return _edge((c < -p["cci_th"]) & (m < p["mfi_lo"]) & (o < -p["cmo_th"]),
                 (c > p["cci_th"]) & (m > 100 - p["mfi_lo"]) & (o > p["cmo_th"])), None


def cluc_bb(df, p):
    mid, up, lo = ind.bollinger(df.close, 20, 2.0)
    e = ind.ema(df.close, p["ema"])
    return _edge((df.close < e) & (df.close < lo * (1 - p["dev"])),
                 (df.close > e) & (df.close > up * (1 + p["dev"]))), mid


def stoch_adx_scalp(df, p):
    adx, _, _ = adx_di(df, 14)
    k, d = stoch_fast(df, 5, 3)
    el, eh = ind.ema(df.low, 5), ind.ema(df.high, 5)
    return ((df.open < el) & (adx > p["adx_min"]) & (k < p["st_lo"]) & (d < p["st_lo"]) & _xup(k, d)).astype(int) - \
        ((df.open > eh) & (adx > p["adx_min"]) & (k > 100 - p["st_lo"]) & (d > 100 - p["st_lo"]) & _xup(d, k)
         ).astype(int), None


def simple_momentum(df, p):
    m, s = ind.macd(df.close)
    _, up, lo = ind.bollinger(df.close, 20, 2.0)
    r = ind.rsi(df.close, 14)
    return _edge((m > 0) & (m > s) & (up > up.shift(1)) & (r > p["rsi_hi"]),
                 (m < 0) & (m < s) & (lo < lo.shift(1)) & (r < 100 - p["rsi_hi"])), None


def hammer_reversal(df, p):
    _, up, lo = ind.bollinger(df.close, 20, 2.0)
    r = ind.rsi(df.close, 14)
    return _edge((r < p["rsi_lo"]) & (df.low < lo) & is_hammer(df, True),
                 (r > 100 - p["rsi_lo"]) & (df.high > up) & is_hammer(df, False)), None


def ema_ha_cross(df, p):
    f, s = ind.ema(df.close, p["fast"]), ind.ema(df.close, p["slow"])
    ho, hc = heikin(df)
    return (_xup(f, s) & (hc > f) & (hc > ho)).astype(int) - (_xup(s, f) & (hc < f) & (hc < ho)).astype(int), None


def tema_bb(df, p):
    adx, _, _ = adx_di(df, 14)
    t = tema(df.close, 9)
    mid = ind.sma(df.close, 20)
    s200 = ind.sma(df.close, 200)
    return _edge((adx > p["adx_min"]) & (t < mid) & (t > t.shift(1)) & (df.close < s200),
                 (adx > p["adx_min"]) & (t > mid) & (t < t.shift(1)) & (df.close > s200)), mid


def td_sequential(df, p):
    c = df.close.to_numpy()
    b, s = np.zeros(len(c), dtype=int), np.zeros(len(c), dtype=int)
    for i in range(4, len(c)):
        b[i] = b[i - 1] + 1 if c[i] < c[i - 4] else 0
        s[i] = s[i - 1] + 1 if c[i] > c[i - 4] else 0
    return pd.Series((b == p["count"]).astype(int) - (s == p["count"]).astype(int), index=df.index), None


def hlhb(df, p):
    r = ind.rsi(df.close, 10)
    f, s = ind.ema(df.close, 5), ind.ema(df.close, 10)
    adx, _, _ = adx_di(df, 14)
    fifty = pd.Series(50.0, index=df.index)
    ru = _xup(r, fifty).astype(int).rolling(p["win"]).max() > 0
    rd = _xup(fifty, r).astype(int).rolling(p["win"]).max() > 0
    return (_xup(f, s) & ru & (adx > p["adx_min"])).astype(int) - (_xup(s, f) & rd & (adx > p["adx_min"])
                                                                  ).astype(int), None


def power_tower(df, p):
    c, k = df.close, p["k"] / 100
    up = (c > c.shift(2) * (1 + k)) & (c.shift(1) > c.shift(3) * (1 + k)) & (c.shift(2) > c.shift(4) * (1 + k))
    dn = (c < c.shift(2) * (1 - k)) & (c.shift(1) < c.shift(3) * (1 - k)) & (c.shift(2) < c.shift(4) * (1 - k))
    return _edge(up, dn), None


def swing_cci_rsi(df, p):
    c, r = cci(df, p["n"]), ind.rsi(df.close, p["n"])
    return _edge((c < -p["cci_th"]) & (r < p["rsi_lo"]), (c > p["cci_th"]) & (r > 100 - p["rsi_lo"])), None


def trend_rider(df, p):
    f, s = ind.ema(df.close, p["fast"]), ind.ema(df.close, p["slow"])
    adx, pdi, mdi = adx_di(df, 14)
    r = ind.rsi(df.close, 14)
    band = (r > 40) & (r < 60)
    return _edge((f > s) & (df.low <= f) & (df.close > f) & band & (adx > p["adx_min"]) & (pdi > mdi),
                 (f < s) & (df.high >= f) & (df.close < f) & band & (adx > p["adx_min"]) & (mdi > pdi)), None


def macd_ratio(df, p):
    u = ind.ema(df.close, 12) / ind.ema(df.close, 26) - 1
    z = (u - u.rolling(p["n"]).mean()) / u.rolling(p["n"]).std()
    return _edge(z < -p["z"], z > p["z"]), None


def multi_rsi(df, p):
    r, rl = ind.rsi(df.close, 14), ind.rsi(df.close, 14 * p["mult"])
    s5, s200 = ind.sma(df.close, 5), ind.sma(df.close, 200)
    return _edge((s5 >= s200) & (r < rl - p["gap"]), (s5 <= s200) & (r > rl + p["gap"])), None


def bandtastic(df, p):
    _, up, lo = ind.bollinger(df.close, 20, p["k"])
    r, m = ind.rsi(df.close, 14), mfi(df, 14)
    f, s = ind.ema(df.close, p["fast"]), ind.ema(df.close, p["slow"])
    return _edge((r < p["rsi_lo"]) & (m < p["rsi_lo"]) & (f > s) & (df.close < lo),
                 (r > 100 - p["rsi_lo"]) & (m > 100 - p["rsi_lo"]) & (f < s) & (df.close > up)), None


def ema_skip_pump(df, p):
    _, up, lo = ind.bollinger(df.close, 20, 2.0)
    e1, e2 = ind.ema(df.close, 5), ind.ema(df.close, 10)
    mn, mx = df.close.rolling(p["n"]).min(), df.close.rolling(p["n"]).max()
    return _edge((df.close < e1) & (df.close < e2) & (df.close <= mn) & (df.close <= lo),
                 (df.close > e1) & (df.close > e2) & (df.close >= mx) & (df.close >= up)), None


# ---------------------------------------------------------------- classic public systems (backtrader / EA31337 / books)
def connors_rsi2(df, p):
    r, s200 = ind.rsi(df.close, 2), ind.sma(df.close, 200)
    return _edge((df.close > s200) & (r < p["rsi_lo"]), (df.close < s200) & (r > 100 - p["rsi_lo"])), \
        ind.sma(df.close, 5)


def williams_r(df, p):
    hh, ll = df.high.rolling(p["n"]).max(), df.low.rolling(p["n"]).min()
    wr = -100 * (hh - df.close) / (hh - ll)
    e = ind.ema(df.close, 100)
    lo, hi = pd.Series(-80.0, index=df.index), pd.Series(-20.0, index=df.index)
    return (_xup(wr, lo) & (df.close > e)).astype(int) - (_xup(hi, wr) & (df.close < e)).astype(int), None


def keltner_breakout(df, p):
    m, a = ind.ema(df.close, p["n"]), ind.atr(df, p["n"])
    return _edge(df.close > m + p["k"] * a, df.close < m - p["k"] * a), None


def dual_thrust(df, p):
    day = df.time.dt.floor("D")
    d = df.groupby(day).agg(hh=("high", "max"), ll=("low", "min"), cc=("close", "last"))
    hh, ll = d.hh.rolling(p["n"]).max().shift(1), d.ll.rolling(p["n"]).min().shift(1)
    hc, lc = d.cc.rolling(p["n"]).max().shift(1), d.cc.rolling(p["n"]).min().shift(1)
    rng = np.maximum(hh - lc, hc - ll)
    r = day.map(rng)
    dopen = df.groupby(day).open.transform("first")
    sig = (df.close > dopen + p["k"] * r).astype(int) - (df.close < dopen - p["k"] * r).astype(int)
    return _first_per_day(sig, day), None


def elder_impulse(df, p):
    e = ind.ema(df.close, 13)
    m, s = ind.macd(df.close)
    h = m - s
    g, r = (e > e.shift(1)) & (h > h.shift(1)), (e < e.shift(1)) & (h < h.shift(1))
    trend = ind.ema(df.close, p["trend"])
    return _edge(g & (df.close > trend), r & (df.close < trend)), None


def aroon(df, p):
    n = p["n"]
    pos_h = _roll(df.high, n + 1, lambda m: m.argmax(axis=1))
    pos_l = _roll(df.low, n + 1, lambda m: m.argmin(axis=1))
    au, ad = 100 * pos_h / n, 100 * pos_l / n
    return (_xup(au, ad) & (au > 70)).astype(int) - (_xup(ad, au) & (ad > 70)).astype(int), None


def hull_ma(df, p):
    n = p["n"]
    h = _wma(2 * _wma(df.close, n // 2) - _wma(df.close, n), int(np.sqrt(n)))
    up, dn = h > h.shift(1), h < h.shift(1)
    return _edge(up & dn.shift(1, fill_value=False), dn & up.shift(1, fill_value=False)), None


def kama_cross(df, p):
    c = df.close.to_numpy()
    n, k = p["n"], np.full(len(df), np.nan)
    fast, slow = 2 / 3, 2 / 31
    for i in range(n, len(c)):
        er = abs(c[i] - c[i - n]) / (np.abs(np.diff(c[i - n:i + 1])).sum() or np.nan)
        sc = (er * (fast - slow) + slow) ** 2 if not np.isnan(er) else slow ** 2
        k[i] = c[i] if np.isnan(k[i - 1]) else k[i - 1] + sc * (c[i] - k[i - 1])
    ks = pd.Series(k, index=df.index)
    return _xup(df.close, ks).astype(int) - _xup(ks, df.close).astype(int), None


def zscore_reversion(df, p):
    m, s = df.close.rolling(p["n"]).mean(), df.close.rolling(p["n"]).std()
    z = (df.close - m) / s
    return _edge(z < -p["z"], z > p["z"]), m


def fisher_transform(df, p):
    hl2 = ((df.high + df.low) / 2).to_numpy()
    n = p["n"]
    v, f = np.zeros(len(hl2)), np.zeros(len(hl2))
    for i in range(n, len(hl2)):
        w = hl2[i - n + 1:i + 1]
        lo, hi = w.min(), w.max()
        x = 0.66 * ((hl2[i] - lo) / (hi - lo) - 0.5) + 0.67 * v[i - 1] if hi > lo else v[i - 1]
        v[i] = min(max(x, -0.999), 0.999)
        f[i] = 0.5 * np.log((1 + v[i]) / (1 - v[i])) + 0.5 * f[i - 1]
    fs = pd.Series(f, index=df.index)
    sg = fs.shift(1)
    return (_xup(fs, sg) & (fs < -p["th"])).astype(int) - (_xup(sg, fs) & (fs > p["th"])).astype(int), None


def vortex(df, p):
    n = p["n"]
    tr = pd.concat([df.high - df.low, (df.high - df.close.shift(1)).abs(), (df.low - df.close.shift(1)).abs()],
                   axis=1).max(axis=1).rolling(n).sum()
    vp = (df.high - df.low.shift(1)).abs().rolling(n).sum() / tr
    vm = (df.low - df.high.shift(1)).abs().rolling(n).sum() / tr
    return _xup(vp, vm).astype(int) - _xup(vm, vp).astype(int), None


def alligator(df, p):
    hl2 = (df.high + df.low) / 2
    jaw = hl2.ewm(alpha=1 / 13, adjust=False).mean().shift(8)
    teeth = hl2.ewm(alpha=1 / 8, adjust=False).mean().shift(5)
    lips = hl2.ewm(alpha=1 / 5, adjust=False).mean().shift(3)
    return _edge((lips > teeth) & (teeth > jaw) & (df.close > lips),
                 (lips < teeth) & (teeth < jaw) & (df.close < lips)), None


def envelopes(df, p):
    m = ind.sma(df.close, p["n"])
    up, lo = m * (1 + p["pct"] / 100), m * (1 - p["pct"] / 100)
    return _xup(df.close, lo).astype(int) - _xup(up, df.close).astype(int), m


def demarker(df, p):
    dmx = (df.high - df.high.shift(1)).clip(lower=0).rolling(p["n"]).mean()
    dmn = (df.low.shift(1) - df.low).clip(lower=0).rolling(p["n"]).mean()
    dm = dmx / (dmx + dmn)
    lo, hi = pd.Series(0.3, index=df.index), pd.Series(0.7, index=df.index)
    return _xup(dm, lo).astype(int) - _xup(hi, dm).astype(int), None


def force_index(df, p):
    fi = ind.ema(df.close.diff() * df.tick_volume, p["n"])
    e = ind.ema(df.close, p["trend"])
    z = pd.Series(0.0, index=df.index)
    return (_xup(fi, z) & (df.close > e)).astype(int) - (_xup(z, fi) & (df.close < e)).astype(int), None


def elder_ray(df, p):
    e = ind.ema(df.close, 13)
    bulls, bears = df.high - e, df.low - e
    return _edge((e > e.shift(1)) & (bears < 0) & (bears > bears.shift(1)),
                 (e < e.shift(1)) & (bulls > 0) & (bulls < bulls.shift(1))), None


def obv_trend(df, p):
    obv = (np.sign(df.close.diff()).fillna(0) * df.tick_volume).cumsum()
    oe = ind.ema(obv, p["n"])
    e = ind.ema(df.close, 50)
    return (_xup(obv, oe) & (df.close > e)).astype(int) - (_xup(oe, obv) & (df.close < e)).astype(int), None


def rvi(df, p):
    co, hl = df.close - df.open, df.high - df.low
    num = (co + 2 * co.shift(1) + 2 * co.shift(2) + co.shift(3)) / 6
    den = (hl + 2 * hl.shift(1) + 2 * hl.shift(2) + hl.shift(3)) / 6
    r = num.rolling(p["n"]).mean() / den.rolling(p["n"]).mean()
    sg = (r + 2 * r.shift(1) + 2 * r.shift(2) + r.shift(3)) / 6
    return (_xup(r, sg) & (r < 0)).astype(int) - (_xup(sg, r) & (r > 0)).astype(int), None


def rsi_divergence(df, p):
    n, r = p["n"], ind.rsi(df.close, 14)
    new_lo, new_hi = df.low <= df.low.rolling(n).min(), df.high >= df.high.rolling(n).max()
    rmin, rmax = r.rolling(n).min().shift(1), r.rolling(n).max().shift(1)
    return _edge(new_lo & (r > rmin + p["gap"]) & (rmin < 35), new_hi & (r < rmax - p["gap"]) & (rmax > 65)), None


FAMILIES3 = {
    "adx_momentum": (adx_momentum, {"n": 14, "adx_min": 25}),
    "adx_smas": (adx_smas, {"fast": 3, "slow": 6, "adx_min": 25}),
    "awesome_macd": (awesome_macd, {}),
    "bband_rsi": (bband_rsi, {"n": 20, "k": 2.0, "rsi_lo": 30}),
    "cmc_winner": (cmc_winner, {"cci_th": 100, "mfi_lo": 20, "cmo_th": 50}),
    "cluc_bb": (cluc_bb, {"ema": 100, "dev": 0.002}),
    "stoch_adx_scalp": (stoch_adx_scalp, {"adx_min": 30, "st_lo": 30}),
    "simple_momentum": (simple_momentum, {"rsi_hi": 70}),
    "hammer_reversal": (hammer_reversal, {"rsi_lo": 35}),
    "ema_ha_cross": (ema_ha_cross, {"fast": 20, "slow": 50}),
    "tema_bb": (tema_bb, {"adx_min": 30}),
    "td_sequential": (td_sequential, {"count": 9}),
    "hlhb": (hlhb, {"win": 2, "adx_min": 25}),
    "power_tower": (power_tower, {"k": 0.1}),
    "swing_cci_rsi": (swing_cci_rsi, {"n": 14, "cci_th": 150, "rsi_lo": 30}),
    "trend_rider": (trend_rider, {"fast": 21, "slow": 55, "adx_min": 20}),
    "macd_ratio": (macd_ratio, {"n": 200, "z": 2.0}),
    "multi_rsi": (multi_rsi, {"mult": 8, "gap": 20}),
    "bandtastic": (bandtastic, {"k": 2.0, "rsi_lo": 35, "fast": 20, "slow": 100}),
    "ema_skip_pump": (ema_skip_pump, {"n": 30}),
    "connors_rsi2": (connors_rsi2, {"rsi_lo": 5}),
    "williams_r": (williams_r, {"n": 14}),
    "keltner_breakout": (keltner_breakout, {"n": 20, "k": 2.0}),
    "dual_thrust": (dual_thrust, {"n": 4, "k": 0.5}),
    "elder_impulse": (elder_impulse, {"trend": 100}),
    "aroon": (aroon, {"n": 25}),
    "hull_ma": (hull_ma, {"n": 21}),
    "kama_cross": (kama_cross, {"n": 10}),
    "zscore_reversion": (zscore_reversion, {"n": 50, "z": 2.0}),
    "fisher_transform": (fisher_transform, {"n": 10, "th": 1.5}),
    "vortex": (vortex, {"n": 14}),
    "alligator": (alligator, {}),
    "envelopes": (envelopes, {"n": 20, "pct": 0.5}),
    "demarker": (demarker, {"n": 14}),
    "force_index": (force_index, {"n": 13, "trend": 50}),
    "elder_ray": (elder_ray, {}),
    "obv_trend": (obv_trend, {"n": 20}),
    "rvi": (rvi, {"n": 10}),
    "rsi_divergence": (rsi_divergence, {"n": 20, "gap": 5}),
}
SPACES3 = {
    "adx_momentum": {"n": ("int", 10, 21), "adx_min": ("int", 18, 35)},
    "adx_smas": {"fast": ("int", 2, 10), "slow": ("int", 11, 40), "adx_min": ("int", 15, 35)},
    "bband_rsi": {"n": ("int", 14, 30), "k": ("float", 1.5, 2.8), "rsi_lo": ("int", 20, 40)},
    "cmc_winner": {"cci_th": ("int", 60, 200), "mfi_lo": ("int", 10, 35), "cmo_th": ("int", 30, 70)},
    "cluc_bb": {"ema": ("int", 50, 200), "dev": ("float", 0.0, 0.006)},
    "stoch_adx_scalp": {"adx_min": ("int", 15, 40), "st_lo": ("int", 15, 40)},
    "simple_momentum": {"rsi_hi": ("int", 55, 80)},
    "hammer_reversal": {"rsi_lo": ("int", 20, 45)},
    "ema_ha_cross": {"fast": ("int", 8, 30), "slow": ("int", 35, 120)},
    "tema_bb": {"adx_min": ("int", 15, 40)},
    "td_sequential": {"count": ("int", 7, 13)},
    "hlhb": {"win": ("int", 1, 5), "adx_min": ("int", 15, 35)},
    "power_tower": {"k": ("float", 0.02, 0.4)},
    "swing_cci_rsi": {"n": ("int", 7, 30), "cci_th": ("int", 80, 250), "rsi_lo": ("int", 15, 40)},
    "trend_rider": {"fast": ("int", 10, 30), "slow": ("int", 40, 100), "adx_min": ("int", 15, 35)},
    "macd_ratio": {"n": ("int", 100, 400), "z": ("float", 1.2, 3.0)},
    "multi_rsi": {"mult": ("int", 2, 10), "gap": ("int", 8, 30)},
    "bandtastic": {"k": ("float", 1.5, 3.0), "rsi_lo": ("int", 20, 45), "fast": ("int", 10, 50), "slow": ("int", 60, 200)},
    "ema_skip_pump": {"n": ("int", 10, 60)},
    "connors_rsi2": {"rsi_lo": ("int", 2, 15)},
    "williams_r": {"n": ("int", 7, 30)},
    "keltner_breakout": {"n": ("int", 10, 40), "k": ("float", 1.0, 3.0)},
    "dual_thrust": {"n": ("int", 1, 10), "k": ("float", 0.2, 1.0)},
    "elder_impulse": {"trend": ("int", 30, 200)},
    "aroon": {"n": ("int", 10, 50)},
    "hull_ma": {"n": ("int", 9, 55)},
    "kama_cross": {"n": ("int", 5, 30)},
    "zscore_reversion": {"n": ("int", 20, 120), "z": ("float", 1.2, 3.0)},
    "fisher_transform": {"n": ("int", 5, 20), "th": ("float", 0.5, 2.5)},
    "vortex": {"n": ("int", 7, 30)},
    "envelopes": {"n": ("int", 10, 50), "pct": ("float", 0.2, 1.5)},
    "demarker": {"n": ("int", 7, 21)},
    "force_index": {"n": ("int", 2, 20), "trend": ("int", 20, 150)},
    "obv_trend": {"n": ("int", 10, 50)},
    "rvi": {"n": ("int", 5, 20)},
    "rsi_divergence": {"n": ("int", 10, 50), "gap": ("int", 2, 12)},
}
_FT = "github.com/freqtrade/freqtrade-strategies"
SOURCES3 = {
    "adx_momentum": (_FT + " ADXMomentum", "ADX>25, MOM>0, +DI>25, +DI>-DI (1h, long)"),
    "adx_smas": (_FT + " AdxSmas", "ADX>25 and SMA3 crosses SMA6 (1h, long)"),
    "awesome_macd": (_FT + " AwesomeMacd", "MACD>0 and Awesome Oscillator crosses 0 (1h, long)"),
    "bband_rsi": (_FT + " BbandRsi", "RSI<30 and close < lower Bollinger; exit RSI>70 (1h, long)"),
    "cmc_winner": (_FT + " CMCWinner", "CCI<-100, MFI<20, CMO<-50 (15m, long)"),
    "cluc_bb": (_FT + " ClucMay72018", "close < EMA100 and < 0.985 x lower BB; exit BB middle (5m, long)"),
    "stoch_adx_scalp": (_FT + " Scalp / CofiBitStrategy", "open<EMA5(low), ADX>30, fast K/D<30, K crosses D (1m-5m)"),
    "simple_momentum": (_FT + " Simple", "MACD>0 & >signal, upper BB rising, RSI>70 (5m, long)"),
    "hammer_reversal": (_FT + " Strategy002", "RSI<30, slowK<20, close<lower BB, hammer candle (5m, long)"),
    "ema_ha_cross": (_FT + " Strategy001", "EMA20 crosses EMA50, Heikin-Ashi green above EMA20 (5m, long)"),
    "tema_bb": (_FT + " Quickie", "ADX>30, TEMA<BB mid and rising, close<SMA200 (5m, long)"),
    "td_sequential": (_FT + " TDSequentialStrategy", "DeMark setup count 9 closes vs close[4] (1h, long)"),
    "hlhb": (_FT + " hlhb", "RSI10 crosses 50 + EMA5 crosses EMA10 + ADX>25 (4h, long)"),
    "power_tower": (_FT + " PowerTower", "three consecutive closes above the close two bars earlier (5m, long)"),
    "swing_cci_rsi": (_FT + " SwingHighToSky", "CCI below threshold and RSI below threshold (15m, long)"),
    "trend_rider": (_FT + " TrendRiderStrategy", "bull EMAs, pullback to fast EMA, RSI band, ADX, +DI>-DI (4h)"),
    "macd_ratio": (_FT + " UniversalMACD", "EMA12/EMA26-1 inside a band; here z-scored for gold (5m)"),
    "multi_rsi": (_FT + " MultiRSI", "SMA5>=SMA200 and RSI < higher-TF RSI - 20 (5m, long)"),
    "bandtastic": (_FT + " Bandtastic", "RSI, MFI low, EMA fast>slow, close < lower BB (15m, long)"),
    "ema_skip_pump": (_FT + " EMASkipPump", "close below EMAs, at 30-bar min and at/below lower BB (5m, long)"),
    "connors_rsi2": ("Larry Connors RSI-2 (many GitHub backtrader ports)", "close>SMA200 and RSI2<5; exit close>SMA5"),
    "williams_r": ("Larry Williams %R (EA31337 WPR, backtrader)", "%R crosses up -80 in an uptrend"),
    "keltner_breakout": ("Chester Keltner channel breakout", "close beyond EMA20 +- 2 ATR"),
    "dual_thrust": ("Michael Chalek Dual Thrust (QuantConnect / vn.py examples)",
                    "open +- k x max(HH-LC, HC-LL) of the last n days"),
    "elder_impulse": ("Alexander Elder Impulse system", "EMA13 rising and MACD histogram rising = green"),
    "aroon": ("Tushar Chande Aroon (EA31337 / backtrader)", "Aroon up crosses Aroon down, up>70"),
    "hull_ma": ("Alan Hull moving average turn", "HMA changes direction"),
    "kama_cross": ("Perry Kaufman adaptive MA (KAMA)", "close crosses KAMA"),
    "zscore_reversion": ("Statistical mean reversion (common quant repos)", "z-score of close beyond +-2"),
    "fisher_transform": ("John Ehlers Fisher transform (freqtrade fisher_rsi idea)", "Fisher crosses its trigger"),
    "vortex": ("Botes & Siepman Vortex indicator", "VI+ crosses VI-"),
    "alligator": ("Bill Williams Alligator (EA31337 Alligator)", "lips > teeth > jaw and close above lips"),
    "envelopes": ("MA Envelopes (EA31337 Envelopes)", "close re-enters the envelope"),
    "demarker": ("Tom DeMark DeMarker (EA31337 DeMarker)", "DeMarker crosses up 0.3 / down 0.7"),
    "force_index": ("Elder Force index (EA31337 Force)", "EMA force crosses 0 with the trend"),
    "elder_ray": ("Elder-ray bull/bear power (EA31337 BullsPower/BearsPower)", "EMA rising and bear power rising <0"),
    "obv_trend": ("On-balance volume (EA31337 OBV) on tick volume", "OBV crosses its EMA with the trend"),
    "rvi": ("Relative Vigor Index (EA31337 RVI)", "RVI crosses its signal on the opposite side of 0"),
    "rsi_divergence": ("RSI divergence (TradingView / GitHub common)", "new price low with a higher RSI low"),
}
CATEGORIES3 = {
    "GitHub: freqtrade-strategies (adapted to gold, both sides)": [k for k, v in SOURCES3.items() if _FT in v[0]],
    "Classic public systems (Connors, Williams, Elder, DeMark, Kaufman, Ehlers ...)":
        [k for k, v in SOURCES3.items() if _FT not in v[0]],
}


# ---------------------------------------------------------------- batch 3b: learned from the YouTube analysts (Agent 10)
def topdown_confluence(df, p):
    """The analysts' workflow as a rule: trend bias (EMA50 vs EMA200 and close vs EMA200) -> price wicks into a
    support (resistance) where >= min_conf level types meet (previous broker-day low/high, last confirmed swing
    low/high, round 50) -> the bar closes back with a rejection wick >= wick x range. Levels are all known at the bar."""
    a = ind.atr(df, 14)
    tol = p["tol_atr"] * a
    day = df.time.dt.tz_convert("Europe/Athens").dt.date
    g = df.groupby(day)
    pdh = day.map(g.high.max().shift(1))
    pdl = day.map(g.low.min().shift(1))
    fh, fl = ind.fractals(df, p["k"])
    swh, swl = fh.ffill(), fl.ffill()
    rnd_lo = np.floor(df.low / 50) * 50
    rnd_hi = np.ceil(df.high / 50) * 50
    rng = (df.high - df.low).replace(0, np.nan)
    lw = (np.minimum(df.open, df.close) - df.low) / rng
    uw = (df.high - np.maximum(df.open, df.close)) / rng
    e50, e200 = ind.ema(df.close, 50), ind.ema(df.close, 200)
    up, dn = (e50 > e200) & (df.close > e200), (e50 < e200) & (df.close < e200)

    def conf(levels, side):
        n = 0
        for lv in levels:
            if side > 0:
                n = n + ((df.low <= lv + tol) & (df.close > lv)).astype(int)
            else:
                n = n + ((df.high >= lv - tol) & (df.close < lv)).astype(int)
        return n
    cl = conf((pdl, swl, rnd_lo), 1)
    cs = conf((pdh, swh, rnd_hi), -1)
    return ((up & (cl >= p["min_conf"]) & (lw >= p["wick"])).astype(int)
            - (dn & (cs >= p["min_conf"]) & (uw >= p["wick"])).astype(int)), None


def trendline_break(df, p):
    """Trendline from the last two confirmed swing highs (lows); a close through the projected line = breakout.
    Long: falling line through two lower highs broken upward; short mirrored."""
    fh, fl = ind.fractals(df, p["k"])
    k = p["k"]
    hi_i = np.flatnonzero(fh.notna().to_numpy())
    lo_i = np.flatnonzero(fl.notna().to_numpy())
    c = df.close.to_numpy()
    H, L = df.high.to_numpy(), df.low.to_numpy()
    sig = np.zeros(len(c), dtype=int)
    for idx, ext, side in ((hi_i, H, 1), (lo_i, L, -1)):
        for a_, b_ in zip(idx[:-1], idx[1:]):
            x1, x2 = a_ - k, b_ - k                              # pivot bars (confirmed k bars later)
            y1, y2 = ext[x1], ext[x2]
            if (side == 1 and y2 >= y1) or (side == -1 and y2 <= y1):
                continue                                         # need lower highs (or higher lows)
            slope = (y2 - y1) / (x2 - x1)
            end = idx[idx > b_][0] if (idx > b_).any() else len(c)
            for i in range(b_, min(end, b_ + p["life"])):
                line = y2 + slope * (i - x2)
                if (side == 1 and c[i] > line and c[i - 1] <= y2 + slope * (i - 1 - x2)) or \
                        (side == -1 and c[i] < line and c[i - 1] >= y2 + slope * (i - 1 - x2)):
                    sig[i] = side
                    break
    return pd.Series(sig, index=df.index), None


FAMILIES3.update({"topdown_confluence": (topdown_confluence, {"tol_atr": 0.25, "min_conf": 2, "wick": 0.5, "k": 3}),
                  "trendline_break": (trendline_break, {"k": 3, "life": 60})})
SPACES3.update({"topdown_confluence": {"tol_atr": ("float", 0.1, 0.6), "min_conf": ("int", 1, 3),
                                       "wick": ("float", 0.3, 0.7), "k": ("int", 2, 6)},
                "trendline_break": {"k": ("int", 2, 6), "life": ("int", 20, 150)}})
SOURCES3.update({"topdown_confluence": ("Agent 10: YouTube XAUUSD analysts' top-down workflow (54 videos)",
                                        "HTF bias + confluence level (PDH/PDL, swing, round 50) + rejection candle"),
                 "trendline_break": ("Agent 10: trendlines / channels (33 % of analyst videos)",
                                     "close through the line of the last two lower highs / higher lows")})
CATEGORIES3["Learned from YouTube analysts (Agent 10)"] = ["topdown_confluence", "trendline_break"]


# ---------------------------------------------------------------- batch 3c: skill gaps (2026-12-06)
def _pivots(df, k):
    """Confirmed swing pivots: lists of (confirm_row, pivot_row, price) for highs and lows (known at confirm_row)."""
    fh, fl = ind.fractals(df, k)
    hi = [(i, i - k, v) for i, v in zip(np.flatnonzero(fh.notna().to_numpy()), fh.dropna().to_numpy())]
    lo = [(i, i - k, v) for i, v in zip(np.flatnonzero(fl.notna().to_numpy()), fl.dropna().to_numpy())]
    return hi, lo


def head_shoulders(df, p):
    """Head & shoulders: three confirmed swing highs, middle (head) >= head_atr x ATR above both shoulders, shoulders
    within sym_atr x ATR of each other; neckline = lowest low between the shoulders. First close below the neckline
    within `life` bars of the right shoulder's confirmation -> SELL. Inverse H&S mirrored -> BUY.
    Target = neckline -/+ pattern height (the classic measured move)."""
    k, a = p["k"], ind.atr(df, 14).to_numpy()
    c, H, L = df.close.to_numpy(), df.high.to_numpy(), df.low.to_numpy()
    hi, lo = _pivots(df, k)
    sig, tgt = np.zeros(len(c), dtype=int), np.full(len(c), np.nan)
    for piv, side, ext_opp in ((hi, -1, L), (lo, 1, H)):
        for (_, p1, v1), (_, p2, v2), (cf3, p3, v3) in zip(piv, piv[1:], piv[2:]):
            at = a[cf3]
            if not at > 0:
                continue
            head = (v2 - max(v1, v3)) if side == -1 else (min(v1, v3) - v2)
            if head < p["head_atr"] * at or abs(v1 - v3) > p["sym_atr"] * at:
                continue
            seg = ext_opp[p1:p3 + 1]
            neck = seg.min() if side == -1 else seg.max()
            height = abs(v2 - neck)
            for i in range(cf3, min(len(c), cf3 + p["life"])):
                if (side == -1 and c[i] < neck) or (side == 1 and c[i] > neck):
                    if (side == -1 and c[i - 1] >= neck) or (side == 1 and c[i - 1] <= neck):
                        sig[i], tgt[i] = side, neck + side * height
                    break
    return pd.Series(sig, index=df.index), pd.Series(tgt, index=df.index)


def triangle_breakout(df, p):
    """Contracting triangle: the last two confirmed swing highs fall and the last two swing lows rise; a close
    through the projected upper line -> BUY, through the lower line -> SELL (first break only, within `life` bars)."""
    k = p["k"]
    c = df.close.to_numpy()
    hi, lo = _pivots(df, k)
    sig = np.zeros(len(c), dtype=int)
    hc = np.array([x[0] for x in hi])
    lc = np.array([x[0] for x in lo])
    done = set()
    for i in range(len(c)):
        nh, nl = np.searchsorted(hc, i, side="right"), np.searchsorted(lc, i, side="right")
        if nh < 2 or nl < 2:
            continue
        (_, a1, h1), (_, a2, h2) = hi[nh - 2], hi[nh - 1]
        (_, b1, l1), (_, b2, l2) = lo[nl - 2], lo[nl - 1]
        key = (a2, b2)
        if key in done or not (h2 < h1 and l2 > l1) or i - max(hi[nh - 1][0], lo[nl - 1][0]) > p["life"]:
            continue
        up = h2 + (h2 - h1) / (a2 - a1) * (i - a2)
        dn = l2 + (l2 - l1) / (b2 - b1) * (i - b2)
        if up <= dn:                                             # apex passed: no pattern
            done.add(key)
            continue
        if c[i] > up:
            sig[i] = 1
            done.add(key)
        elif c[i] < dn:
            sig[i] = -1
            done.add(key)
    return pd.Series(sig, index=df.index), None


def flag_breakout(df, p):
    """Bull flag: a pole (close moved >= pole_atr x ATR over `pole` bars), then `flag` bars of consolidation that
    keep >= 50 % of the pole and range <= max_frac of the pole; close above the flag high -> BUY. Bear flag mirrored."""
    n, f = p["pole"], p["flag"]
    a = ind.atr(df, 14)
    move = df.close.shift(f) - df.close.shift(f + n)
    fh = df.high.shift(1).rolling(f).max()
    fl = df.low.shift(1).rolling(f).min()
    big = move.abs() >= p["pole_atr"] * a.shift(f)
    tight = (fh - fl) <= p["max_frac"] * move.abs()
    top = df.close.shift(f)
    bull = big & (move > 0) & tight & (fl >= top - 0.5 * move) & (df.close > fh)
    bear = big & (move < 0) & tight & (fh <= top - 0.5 * move) & (df.close < fl)
    return _edge(bull, bear), None


def vwap_bands(df, p):
    """Daily VWAP (broker day) with tick-volume-weighted standard-deviation bands. mode 'revert': a close back
    inside after a bar beyond the k-band fades toward VWAP (target VWAP); mode 'trend': close beyond the band in the
    direction of the VWAP slope -> continuation."""
    tp = (df.high + df.low + df.close) / 3
    v = df.tick_volume.clip(lower=1).astype(float)
    day = df.time.dt.tz_convert("Europe/Athens").dt.date
    cv = v.groupby(day).cumsum()
    vw = (tp * v).groupby(day).cumsum() / cv
    var = (v * tp ** 2).groupby(day).cumsum() / cv - vw ** 2
    sd = np.sqrt(var.clip(lower=0))
    up, dn = vw + p["k"] * sd, vw - p["k"] * sd
    n_in_day = df.groupby(day).cumcount()
    ok = n_in_day >= p["min_bars"]
    if p["mode"] == "trend":
        slope = vw - vw.shift(p["min_bars"])
        return _edge(ok & (df.close > up) & (slope > 0), ok & (df.close < dn) & (slope < 0)), None
    long_ = ok & (df.close.shift(1) < dn.shift(1)) & (df.close > dn)
    short = ok & (df.close.shift(1) > up.shift(1)) & (df.close < up)
    sig = long_.astype(int) - short.astype(int)
    return sig, vw.where(sig != 0)


def volume_profile(df, p):
    """Previous broker-day tick-volume profile (bins of `bin` $): POC and the 70 % value area (VAH / VAL).
    mode 'reject': price pokes outside the value area and closes back inside -> trade toward the POC (target POC);
    mode 'accept': a close outside the value area (> VAH BUY, < VAL SELL), first one of the day."""
    day = df.time.dt.tz_convert("Europe/Athens").dt.date
    tp = ((df.high + df.low + df.close) / 3 / p["bin"]).round() * p["bin"]
    vol = df.tick_volume.clip(lower=1).astype(float)
    prof = {}
    for d_, g in pd.DataFrame({"d": day, "px": tp, "v": vol}).groupby("d"):
        s = g.groupby("px").v.sum().sort_index()
        poc = s.idxmax()
        px, vv = s.index.to_numpy(), s.to_numpy()
        lo_i = hi_i = int(np.argmax(vv))
        tot, need = vv[lo_i], 0.7 * vv.sum()
        while tot < need and (lo_i > 0 or hi_i < len(vv) - 1):
            dn_v = vv[lo_i - 1] if lo_i > 0 else -1
            up_v = vv[hi_i + 1] if hi_i < len(vv) - 1 else -1
            if up_v >= dn_v:
                hi_i += 1
                tot += up_v
            else:
                lo_i -= 1
                tot += dn_v
        prof[d_] = (poc, px[hi_i], px[lo_i])
    days = sorted(prof)
    prev = {d_: prof[days[j - 1]] for j, d_ in enumerate(days) if j > 0}
    poc = day.map(lambda x: prev.get(x, (np.nan,) * 3)[0])
    vah = day.map(lambda x: prev.get(x, (np.nan,) * 3)[1])
    val = day.map(lambda x: prev.get(x, (np.nan,) * 3)[2])
    if p["mode"] == "accept":
        sig = _edge(df.close > vah, df.close < val)
        return _first_per_day(sig, day), None
    long_ = (df.low < val) & (df.close > val) & (poc > df.close)
    short = (df.high > vah) & (df.close < vah) & (poc < df.close)
    sig = long_.astype(int) - short.astype(int)
    return sig, poc.where(sig != 0).astype(float)


FAMILIES3.update({
    "head_shoulders": (head_shoulders, {"k": 3, "head_atr": 0.5, "sym_atr": 1.0, "life": 40}),
    "triangle_breakout": (triangle_breakout, {"k": 3, "life": 40}),
    "flag_breakout": (flag_breakout, {"pole": 8, "flag": 6, "pole_atr": 2.5, "max_frac": 0.5}),
    "vwap_bands": (vwap_bands, {"k": 2.0, "mode": "revert", "min_bars": 4}),
    "vwap_bands_trend": (vwap_bands, {"k": 1.0, "mode": "trend", "min_bars": 4}),
    "volume_profile": (volume_profile, {"bin": 1.0, "mode": "reject"}),
    "volume_profile_accept": (volume_profile, {"bin": 1.0, "mode": "accept"}),
})
SPACES3.update({
    "head_shoulders": {"k": ("int", 2, 6), "head_atr": ("float", 0.2, 1.5), "sym_atr": ("float", 0.3, 2.0),
                       "life": ("int", 10, 80)},
    "triangle_breakout": {"k": ("int", 2, 6), "life": ("int", 10, 80)},
    "flag_breakout": {"pole": ("int", 4, 20), "flag": ("int", 3, 15), "pole_atr": ("float", 1.5, 5.0),
                      "max_frac": ("float", 0.25, 0.7)},
    "vwap_bands": {"k": ("float", 1.0, 3.0), "min_bars": ("int", 2, 12)},
    "vwap_bands_trend": {"k": ("float", 0.5, 2.0), "min_bars": ("int", 2, 12)},
    "volume_profile": {"bin": ("float", 0.5, 5.0)},
    "volume_profile_accept": {"bin": ("float", 0.5, 5.0)},
})
SOURCES3.update({
    "head_shoulders": ("Classic chart pattern (Edwards & Magee; Bulkowski)", "3 swing highs, head above shoulders, "
                       "neckline break, measured-move target"),
    "triangle_breakout": ("Classic chart pattern (Edwards & Magee)", "lower highs + higher lows, close through a line"),
    "flag_breakout": ("Classic chart pattern (Bulkowski)", "pole + tight flag keeping 50 % of the pole, break of flag"),
    "vwap_bands": ("Market-profile / VWAP practice (institutional execution)", "close back inside the k-sigma VWAP "
                   "band -> fade to VWAP"),
    "vwap_bands_trend": ("Market-profile / VWAP practice", "close beyond the band with the VWAP slope -> continuation"),
    "volume_profile": ("Market Profile (Steidlmayer / Dalton), tick-volume proxy", "rejection back into the prior "
                       "day's 70 % value area -> target POC"),
    "volume_profile_accept": ("Market Profile (Dalton) acceptance", "first close outside the prior value area"),
})
CATEGORIES3["Chart patterns (skill gap 2026-12-06)"] = ["head_shoulders", "triangle_breakout", "flag_breakout"]
CATEGORIES3["VWAP bands / volume profile (skill gap 2026-12-06)"] = ["vwap_bands", "vwap_bands_trend",
                                                                     "volume_profile", "volume_profile_accept"]
