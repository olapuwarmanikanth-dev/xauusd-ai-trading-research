"""Strategy families. Each family: f(df, p) -> (signal Series of +1/-1/0 at the SIGNAL bar, optional target Series).
The order is decided at the close of the signal bar (time + tf) and filled by the engine on the next M1 open.
Common exits: stop = sl_atr x ATR14 from the signal close; target = rr x stop distance (or family target);
expire after max_hold bars. Families are tested one by one; `hybrid` and `mtf` combine them explicitly.
"""

import numpy as np
import pandas as pd

from xr import indicators as ind
from xr.engine import Order

TF_MIN = {"M1": 1, "M5": 5, "M15": 15, "H1": 60, "H4": 240, "D1": 1440}
COMMON = {"sl_atr": 1.5, "rr": 2.0, "max_hold": 48, "side": "both"}
MANAGE_KEYS = ("be_r", "be_lock", "trail_r", "partial_r", "partial_frac")   # optional engine trade management
SESSIONS = {"asian": (0, 7), "london": (7, 12), "ny": (12, 16)}       # UTC range windows; breakout after


def _cross(a, b):
    return np.sign((a > b).astype(int).diff().fillna(0))


def ema_cross(df, p):
    f, s = ind.ema(df.close, p["fast"]), ind.ema(df.close, p["slow"])
    return _cross(f, s), None


def ema_pullback(df, p):
    f, s = ind.ema(df.close, p["fast"]), ind.ema(df.close, p["slow"])
    up, dn = (f > s) & (df.close > s), (f < s) & (df.close < s)
    long_ = up & (df.low <= f) & (df.close > f)
    short = dn & (df.high >= f) & (df.close < f)
    return long_.astype(int) - short.astype(int), None


def rsi_reversion(df, p):
    r = ind.rsi(df.close, p["n"])
    long_ = (r.shift(1) < p["lo"]) & (r >= p["lo"])
    short = (r.shift(1) > p["hi"]) & (r <= p["hi"])
    return long_.astype(int) - short.astype(int), None


def macd_cross(df, p):
    m, s = ind.macd(df.close, p["fast"], p["slow"], p["signal"])
    return _cross(m, s), None


def bollinger_reversion(df, p):
    mid, up, lo = ind.bollinger(df.close, p["n"], p["k"])
    long_ = (df.close.shift(1) < lo.shift(1)) & (df.close > lo)
    short = (df.close.shift(1) > up.shift(1)) & (df.close < up)
    return long_.astype(int) - short.astype(int), mid


def bollinger_breakout(df, p):
    mid, up, lo = ind.bollinger(df.close, p["n"], p["k"])
    return _cross(df.close, up).clip(lower=0) - _cross(lo, df.close).clip(lower=0), None


def donchian_breakout(df, p):
    hi, lo = ind.donchian(df, p["n"])
    long_ = (df.close > hi) & (df.close.shift(1) <= hi.shift(1))
    short = (df.close < lo) & (df.close.shift(1) >= lo.shift(1))
    return long_.astype(int) - short.astype(int), None


def atr_breakout(df, p):
    a = ind.atr(df).shift(1)
    move = df.close - df.close.shift(1)
    return (move > p["k"] * a).astype(int) - (move < -p["k"] * a).astype(int), None


def session_breakout(df, p):
    """Range of the session window (UTC hours); first close beyond it later the same day; one trade per day."""
    a, b = SESSIONS[p["session"]]
    h = df.time.dt.hour
    day = df.time.dt.floor("D")
    inwin = (h >= a) & (h < b)
    hi = df.high.where(inwin).groupby(day).transform("max")
    lo = df.low.where(inwin).groupby(day).transform("min")
    after = h >= b
    sig = pd.Series(0, index=df.index)
    sig[after & (df.close > hi)] = 1
    sig[after & (df.close < lo)] = -1
    taken = sig.ne(0).astype(int).groupby(day).cumsum()               # only the first breakout of the day
    return sig.where(sig.ne(0) & (taken == 1), 0), None


def liquidity_sweep(df, p):
    fh, fl = ind.fractals(df, p["k"])
    last_h, last_l = fh.ffill().shift(1), fl.ffill().shift(1)
    short = (df.high > last_h) & (df.close < last_h)
    long_ = (df.low < last_l) & (df.close > last_l)
    return long_.astype(int) - short.astype(int), None


def fvg_retest(df, p):
    """Bullish FVG: low[i] > high[i-2]; later (within `look` bars) a bar dips into the gap and closes above its
    bottom -> long. Mirror for bearish."""
    bull_top, bull_bot = df.low.where(df.low > df.high.shift(2)), df.high.shift(2).where(df.low > df.high.shift(2))
    bear_bot, bear_top = df.high.where(df.high < df.low.shift(2)), df.low.shift(2).where(df.high < df.low.shift(2))
    lim = p["look"]
    bt, bb = bull_top.ffill(limit=lim).shift(1), bull_bot.ffill(limit=lim).shift(1)
    st, sb = bear_top.ffill(limit=lim).shift(1), bear_bot.ffill(limit=lim).shift(1)
    long_ = (df.low <= bt) & (df.close > bb)
    short = (df.high >= sb) & (df.close < st)
    return long_.astype(int) - short.astype(int), None


def bos_choch(df, p):
    """CHOCH: in a down structure (last swing high < previous swing high) a close above the last swing high ->
    long; mirror for short. Plain BOS (with-structure break) when p['mode'] == 'bos'."""
    fh, fl = ind.fractals(df, p["k"])
    h1, l1 = fh.dropna(), fl.dropna()
    last_h, prev_h = h1.reindex(df.index).ffill().shift(1), h1.shift(1).reindex(df.index).ffill().shift(1)
    last_l, prev_l = l1.reindex(df.index).ffill().shift(1), l1.shift(1).reindex(df.index).ffill().shift(1)
    down, up = last_h < prev_h, last_l > prev_l
    if p.get("mode") == "bos":
        down, up = up, down
    brk_up = (df.close > last_h) & (df.close.shift(1) <= last_h)
    brk_dn = (df.close < last_l) & (df.close.shift(1) >= last_l)
    return (brk_up & down).astype(int) - (brk_dn & up).astype(int), None


def order_block(df, p):
    """After a break above the last swing high, the last bearish candle before the break is the OB; a later bar
    trading back into the OB body and closing above it -> long (within `look` bars). Mirror for short."""
    fh, fl = ind.fractals(df, p["k"])
    last_h, last_l = fh.ffill().shift(1), fl.ffill().shift(1)
    brk_up = (df.close > last_h) & (df.close.shift(1) <= last_h)
    brk_dn = (df.close < last_l) & (df.close.shift(1) >= last_l)
    bear, bull = df.close < df.open, df.close > df.open
    ob_top_bull = df.open.where(bear).ffill().where(brk_up)            # body top of the last bearish candle
    ob_bot_bull = df.close.where(bear).ffill().where(brk_up)
    ob_bot_bear = df.open.where(bull).ffill().where(brk_dn)
    ob_top_bear = df.close.where(bull).ffill().where(brk_dn)
    lim = p["look"]
    t1, b1 = ob_top_bull.ffill(limit=lim).shift(1), ob_bot_bull.ffill(limit=lim).shift(1)
    b2, t2 = ob_bot_bear.ffill(limit=lim).shift(1), ob_top_bear.ffill(limit=lim).shift(1)
    long_ = (df.low <= t1) & (df.close > t1) & (df.low >= b1 - (t1 - b1))
    short = (df.high >= b2) & (df.close < b2) & (df.high <= t2 + (t2 - b2))
    return long_.astype(int) - short.astype(int), None


def vwap_reversion(df, p):
    v, a = ind.vwap_daily(df), ind.atr(df)
    dev = (df.close - v) / a
    long_ = (dev.shift(1) < -p["k"]) & (dev >= -p["k"])
    short = (dev.shift(1) > p["k"]) & (dev <= p["k"])
    return long_.astype(int) - short.astype(int), v


def sr_bounce(df, p):
    """Support/resistance = last confirmed swing levels; a rejection candle (wick >= wick_frac of range) at the
    level closing back on the right side -> trade (price action)."""
    fh, fl = ind.fractals(df, p["k"])
    res, sup = fh.ffill().shift(1), fl.ffill().shift(1)
    rng = (df.high - df.low).replace(0, np.nan)
    lower_wick = (df[["open", "close"]].min(axis=1) - df.low) / rng
    upper_wick = (df.high - df[["open", "close"]].max(axis=1)) / rng
    tol = ind.atr(df) * p["tol_atr"]
    long_ = ((df.low - sup).abs() <= tol) & (lower_wick >= p["wick_frac"]) & (df.close > sup)
    short = ((df.high - res).abs() <= tol) & (upper_wick >= p["wick_frac"]) & (df.close < res)
    return long_.astype(int) - short.astype(int), None


def ema_stack_pullback(df, p):
    """EMA 9/21/50/200 stacked in trend order; a pullback that touches EMA21 and closes back above EMA9 -> long
    (mirror for short)."""
    e = {n: ind.ema(df.close, n) for n in (p["e1"], p["e2"], p["e3"], p["e4"])}
    a, b_, c, d = (e[p[k]] for k in ("e1", "e2", "e3", "e4"))
    up, dn = (a > b_) & (b_ > c) & (c > d), (a < b_) & (b_ < c) & (c < d)
    long_ = up & (df.low <= b_) & (df.close > a)
    short = dn & (df.high >= b_) & (df.close < a)
    return long_.astype(int) - short.astype(int), None


def sr_break_retest(df, p):
    """A close breaks the last swing high; within `look` bars price comes back to that level (within tol x ATR)
    and closes above it -> long (break + retest). Mirror for a broken swing low."""
    fh, fl = ind.fractals(df, p["k"])
    last_h, last_l = fh.ffill().shift(1), fl.ffill().shift(1)
    brk_up = (df.close > last_h) & (df.close.shift(1) <= last_h)
    brk_dn = (df.close < last_l) & (df.close.shift(1) >= last_l)
    lvl_up = last_h.where(brk_up).ffill(limit=p["look"]).shift(1)
    lvl_dn = last_l.where(brk_dn).ffill(limit=p["look"]).shift(1)
    tol = ind.atr(df) * p["tol_atr"]
    long_ = (df.low <= lvl_up + tol) & (df.close > lvl_up) & ~brk_up
    short = (df.high >= lvl_dn - tol) & (df.close < lvl_dn) & ~brk_dn
    return long_.astype(int) - short.astype(int), None


FAMILIES = {
    "ema_cross": (ema_cross, {"fast": 20, "slow": 50}),
    "ema_pullback": (ema_pullback, {"fast": 20, "slow": 100}),
    "rsi_reversion": (rsi_reversion, {"n": 14, "lo": 30, "hi": 70}),
    "macd_cross": (macd_cross, {"fast": 12, "slow": 26, "signal": 9}),
    "bollinger_reversion": (bollinger_reversion, {"n": 20, "k": 2.0}),
    "bollinger_breakout": (bollinger_breakout, {"n": 20, "k": 2.0}),
    "donchian_breakout": (donchian_breakout, {"n": 55}),
    "atr_breakout": (atr_breakout, {"k": 1.5}),
    "asian_range_breakout": (session_breakout, {"session": "asian"}),
    "london_breakout": (session_breakout, {"session": "london"}),
    "ny_breakout": (session_breakout, {"session": "ny"}),
    "liquidity_sweep": (liquidity_sweep, {"k": 2}),
    "fvg_retest": (fvg_retest, {"look": 10}),
    "bos_choch": (bos_choch, {"k": 2, "mode": "choch"}),
    "order_block": (order_block, {"k": 2, "look": 20}),
    "vwap_reversion": (vwap_reversion, {"k": 1.5}),
    "sr_bounce": (sr_bounce, {"k": 3, "tol_atr": 0.2, "wick_frac": 0.5}),
    "bos_continuation": (bos_choch, {"k": 2, "mode": "bos"}),
    "ema_stack_pullback": (ema_stack_pullback, {"e1": 9, "e2": 21, "e3": 50, "e4": 200}),
    "sr_break_retest": (sr_break_retest, {"k": 3, "look": 20, "tol_atr": 0.2}),
}
from strategies.library2 import CATEGORIES2, FAMILIES2  # noqa: E402  (second batch, 2026-12-05)

FAMILIES.update(FAMILIES2)
from strategies.library3 import CATEGORIES3, FAMILIES3, SOURCES3  # noqa: E402,F401  (GitHub + classic, 2026-12-05)

FAMILIES.update(FAMILIES3)
DEFAULTS = {k: {**COMMON, **v[1]} for k, v in FAMILIES.items()}
CATEGORIES = {
    "ICT / Smart Money Concepts": ["liquidity_sweep", "fvg_retest", "order_block", "bos_choch"],
    "Liquidity Sweeps": ["liquidity_sweep"], "Fair Value Gaps": ["fvg_retest"], "Order Blocks": ["order_block"],
    "BOS / CHOCH": ["bos_choch", "bos_continuation"], "EMA crossover": ["ema_cross"],
    "EMA trend pullback": ["ema_pullback", "ema_stack_pullback"], "Breakout + Retest": ["sr_break_retest"],
    "VWAP + RSI": ["hybrid:vwap_reversion+rsi_reversion"],
    "Trend confirmation": ["mtf:ema_pullback", "mtf:donchian_breakout", "mtf:sr_bounce"],
    "RSI": ["rsi_reversion"], "MACD": ["macd_cross"], "VWAP": ["vwap_reversion"], "ATR-based": ["atr_breakout"],
    "Bollinger Bands": ["bollinger_reversion", "bollinger_breakout"], "Support and Resistance": ["sr_bounce"],
    "Price Action": ["sr_bounce"], "London Session Breakout": ["london_breakout"],
    "New York Session Breakout": ["ny_breakout"], "Asian Range Breakout": ["asian_range_breakout"],
    "Mean Reversion": ["rsi_reversion", "bollinger_reversion", "vwap_reversion"],
    "Trend Following": ["donchian_breakout", "ema_cross"], "Volatility Breakout": ["atr_breakout", "bollinger_breakout"],
    "Multi-timeframe confirmation": ["mtf:*"], "Hybrid": ["hybrid:*"],
}
CATEGORIES.update(CATEGORIES2)
CATEGORIES.update(CATEGORIES3)


def validate_params(family: str, p: dict) -> list:
    """Problems with a configuration (empty list = valid)."""
    errs = []
    base = family.split(":")[0]
    if base not in FAMILIES and base not in ("mtf", "hybrid"):
        return [f"unknown family {family}"]
    if p.get("sl_atr", 1) <= 0 or p.get("rr", 1) <= 0 or p.get("max_hold", 1) < 1:
        errs.append("sl_atr, rr must be > 0 and max_hold >= 1")
    if p.get("side", "both") not in ("both", "long", "short"):
        errs.append("side must be both/long/short")
    if "fast" in p and "slow" in p and p["fast"] >= p["slow"]:
        errs.append("fast must be < slow")
    if "lo" in p and "hi" in p and not 0 < p["lo"] < p["hi"] < 100:
        errs.append("need 0 < lo < hi < 100")
    return errs


def signals(df: pd.DataFrame, family: str, p: dict, tf: str):
    """+1/-1/0 per bar (decided at that bar's close) and an optional family target series."""
    if family.startswith("mtf:"):                       # mtf:<base>  - base signals only with the higher-TF EMA
        base = family[4:]
        sig, tgt = signals(df, base, p, tf)
        htf_min = p.get("htf_min", 240)
        hb = df.set_index("time").close.resample(f"{htf_min}min", label="left", closed="left").last().dropna()
        trend = np.sign(hb - ind.ema(hb, p.get("htf_ema", 50)))
        avail = trend.copy()
        avail.index = avail.index + pd.Timedelta(minutes=htf_min)          # usable only after the HTF bar closes
        dec = df.time + pd.Timedelta(minutes=TF_MIN[tf])
        tr = avail.reindex(dec, method="ffill").to_numpy()
        return sig.where(np.sign(sig) == tr, 0), tgt
    if family.startswith("hybrid:"):                    # hybrid:<A>+<B> - A only when B pointed the same way within
        a, b = family[7:].split("+")                    # the last `confirm_bars` bars
        sa, ta = signals(df, a, {**DEFAULTS[a], **p}, tf)
        sb, _ = signals(df, b, {**DEFAULTS[b], **p.get("b_params", {})}, tf)   # B keeps its own parameters
        recent = sb.replace(0, np.nan).ffill(limit=p.get("confirm_bars", 5)).fillna(0)
        return sa.where(np.sign(sa) == np.sign(recent), 0), ta
    fn, _ = FAMILIES[family]
    sig, tgt = fn(df, p)
    sig = sig.fillna(0).astype(int)
    if p.get("side") == "long":
        sig = sig.clip(lower=0)
    elif p.get("side") == "short":
        sig = sig.clip(upper=0)
    return sig, tgt


def generate(df: pd.DataFrame, family: str, p: dict, tf: str) -> list:
    """Orders for the bars in df (UTC, closed bars). Decision at bar close; stop/target fixed at that moment."""
    errs = validate_params(family, p)
    if errs:
        raise ValueError("; ".join(errs))
    sig, tgt = signals(df, family, p, tf)
    a = ind.atr(df)
    step = pd.Timedelta(minutes=TF_MIN[tf])
    out = []
    for i in np.flatnonzero(sig.to_numpy() != 0):
        d, c, av = int(sig.iat[i]), float(df.close.iat[i]), float(a.iat[i]) if not np.isnan(a.iat[i]) else 0.0
        if av <= 0:
            continue
        stop = c - d * p["sl_atr"] * av
        target = c + d * p["rr"] * p["sl_atr"] * av
        if tgt is not None and not np.isnan(tgt.iat[i]) and (tgt.iat[i] - c) * d > 0:
            target = float(tgt.iat[i])
        t = df.time.iat[i] + step
        out.append(Order(t, d, float(stop), float(target), t + step * p["max_hold"], family,
                         **{k: p[k] for k in MANAGE_KEYS if p.get(k) is not None}))
    return out


def generate_last(df: pd.DataFrame, family: str, p: dict, tf: str) -> list:
    """PERFORMANCE (NEXT phase research copy, 2026-12-08): exactly the orders of generate(df, ...) whose bar is the
    LAST bar of df (the only ones a live / as-of decision can use). Same validation, same signals / ATR series, same
    per-bar arithmetic; only the loop over older bars is skipped (each bar's order depends only on that bar).
    Equality with generate() is asserted by tests/test_next_generate_last.py."""
    errs = validate_params(family, p)
    if errs:
        raise ValueError("; ".join(errs))
    if df.empty:
        return []
    sig, tgt = signals(df, family, p, tf)
    i = len(df) - 1
    if int(sig.iat[i]) == 0:
        return []
    a = ind.atr(df)
    step = pd.Timedelta(minutes=TF_MIN[tf])
    d, c, av = int(sig.iat[i]), float(df.close.iat[i]), float(a.iat[i]) if not np.isnan(a.iat[i]) else 0.0
    if av <= 0:
        return []
    stop = c - d * p["sl_atr"] * av
    target = c + d * p["rr"] * p["sl_atr"] * av
    if tgt is not None and not np.isnan(tgt.iat[i]) and (tgt.iat[i] - c) * d > 0:
        target = float(tgt.iat[i])
    t = df.time.iat[i] + step
    return [Order(t, d, float(stop), float(target), t + step * p["max_hold"], family,
                  **{k: p[k] for k in MANAGE_KEYS if p.get(k) is not None})]

