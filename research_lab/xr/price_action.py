"""Advanced price-action concepts as EXPLICIT, causal, testable rules (Step 9, 2026-12-07).

Each function takes OHLC(+tick_volume) bars and returns columns aligned to the bars; the value at bar i uses bars
<= i only. Swing points are fractals of k bars and become KNOWN only k bars after the swing (confirmation delay),
so nothing peeks ahead.

  rejection_up / rejection_dn   lower (upper) wick >= 2 x body and close in the top (bottom) third of the range
  exhaustion_up / _dn           range >= 2 x ATR after >= 4 consecutive same-direction closes
  absorption                    tick volume >= 2 x its 20-bar median with body <= 25 % of range
  displacement_up / _dn         body >= 1.5 x ATR and close within 20 % of the extreme
  dealing range                 last CONFIRMED swing high / low -> eq (50 %), zone premium / discount / equilibrium
  external_liq_above / _below   the dealing-range extremes (where stops rest outside the range)
  internal_liq                  1 when price is inside the range and an unfilled 3-bar FVG lies between price and eq
  inducement_up / _dn           a confirmed MINOR swing (k=1) inside the range is swept before external liquidity
  failed_breakout_up / _dn      high above the last confirmed swing high, close back below it (sweep / fake-out)
  mss_up / mss_dn               market-structure shift: close beyond the last confirmed opposite swing AFTER a sweep
                                of the other side within `lookback` bars (CHoCH with liquidity taken)
  momentum_fade_up / _dn        price makes a higher high (lower low) while RSI(14) makes a lower high (higher low)
  sr_strength                   touches of the nearest confirmed swing level within 0.25 x ATR over 200 bars"""

import numpy as np
import pandas as pd

from xr import indicators as ind


def confirmed_swings(df: pd.DataFrame, k: int = 2) -> pd.DataFrame:
    """Swing high / low values forward-filled from the bar where they become known (swing bar + k)."""
    h, l = df.high, df.low
    is_h = (h == h.rolling(2 * k + 1, center=True).max())
    is_l = (l == l.rolling(2 * k + 1, center=True).min())
    sh = h.where(is_h).shift(k)                       # known k bars later
    sl = l.where(is_l).shift(k)
    return pd.DataFrame({"swing_high": sh.ffill(), "swing_low": sl.ffill(), "new_high": sh.notna(),
                         "new_low": sl.notna()}, index=df.index)


def features(df: pd.DataFrame, lookback: int = 20, touch_tail: int = None) -> pd.DataFrame:
    """touch_tail (NEXT phase performance): compute sr_strength only for the last `touch_tail` rows (others 0);
    every row's count is independent, so those rows are identical to the full computation."""
    d = df.reset_index(drop=True)
    o, h, l, c = d.open, d.high, d.low, d.close
    rng = (h - l).replace(0, np.nan)
    body = (c - o).abs()
    atr = ind.atr(d)
    up_w, dn_w = h - np.maximum(o, c), np.minimum(o, c) - l
    f = pd.DataFrame(index=d.index)
    f["rejection_up"] = ((dn_w >= 2 * body) & ((c - l) / rng >= 2 / 3)).astype(int)
    f["rejection_dn"] = ((up_w >= 2 * body) & ((h - c) / rng >= 2 / 3)).astype(int)
    upc = (c > o).astype(int)
    run_up = upc.groupby((upc != upc.shift()).cumsum()).cumsum() * upc
    dnc = (c < o).astype(int)
    run_dn = dnc.groupby((dnc != dnc.shift()).cumsum()).cumsum() * dnc
    f["exhaustion_up"] = ((rng >= 2 * atr.shift()) & (run_up.shift() >= 4) & (c > o)).astype(int)
    f["exhaustion_dn"] = ((rng >= 2 * atr.shift()) & (run_dn.shift() >= 4) & (c < o)).astype(int)
    vol = d["tick_volume"] if "tick_volume" in d else pd.Series(np.nan, index=d.index)
    f["absorption"] = ((vol >= 2 * vol.rolling(20).median().shift()) & (body <= 0.25 * rng)).astype(int)
    f["displacement_up"] = ((c - o >= 1.5 * atr.shift()) & ((h - c) <= 0.2 * rng)).astype(int)
    f["displacement_dn"] = ((o - c >= 1.5 * atr.shift()) & ((c - l) <= 0.2 * rng)).astype(int)
    sw = confirmed_swings(d, 2)
    minor = confirmed_swings(d, 1)
    f["range_hi"], f["range_lo"] = sw.swing_high, sw.swing_low
    f["eq"] = (f.range_hi + f.range_lo) / 2
    width = (f.range_hi - f.range_lo).replace(0, np.nan)
    pos = (c - f.range_lo) / width
    f["zone"] = np.where(pos > 0.55, "premium", np.where(pos < 0.45, "discount", "equilibrium"))
    f.loc[f.range_hi.isna() | f.range_lo.isna(), "zone"] = "unknown"
    f["external_liq_above"], f["external_liq_below"] = f.range_hi, f.range_lo
    # 3-bar FVG known at bar i (gap between bar i-2 and bar i)
    bull_fvg = l > h.shift(2)
    bear_fvg = h < l.shift(2)
    last_bull = pd.Series(np.where(bull_fvg, h.shift(2), np.nan)).ffill()
    last_bear = pd.Series(np.where(bear_fvg, l.shift(2), np.nan)).ffill()
    inside = (c < f.range_hi) & (c > f.range_lo)
    f["internal_liq"] = (inside & (((last_bull < c) & (last_bull > f["eq"])) | ((last_bear > c) & (last_bear < f["eq"])))).astype(int)
    f["inducement_up"] = (inside & (h > minor.swing_high.shift()) & (minor.swing_high.shift() < f.range_hi)).astype(int)
    f["inducement_dn"] = (inside & (l < minor.swing_low.shift()) & (minor.swing_low.shift() > f.range_lo)).astype(int)
    prev_hi, prev_lo = sw.swing_high.shift(), sw.swing_low.shift()
    f["failed_breakout_up"] = ((h > prev_hi) & (c < prev_hi)).astype(int)
    f["failed_breakout_dn"] = ((l < prev_lo) & (c > prev_lo)).astype(int)
    swept_lo = (l < prev_lo).astype(int).rolling(lookback, min_periods=1).max().astype(bool)
    swept_hi = (h > prev_hi).astype(int).rolling(lookback, min_periods=1).max().astype(bool)
    f["mss_up"] = ((c > prev_hi) & (c.shift() <= prev_hi) & swept_lo).astype(int)
    f["mss_dn"] = ((c < prev_lo) & (c.shift() >= prev_lo) & swept_hi).astype(int)
    r = ind.rsi(c, 14)
    hh = h >= h.rolling(lookback).max()
    ll = l <= l.rolling(lookback).min()
    f["momentum_fade_up"] = (hh & (r < r.shift(1).rolling(lookback).max())).astype(int)
    f["momentum_fade_dn"] = (ll & (r > r.shift(1).rolling(lookback).min())).astype(int)
    lvl = f.range_hi.where((f.range_hi - c).abs() <= (f.range_lo - c).abs(), f.range_lo)
    tol = 0.25 * atr
    touches = []
    hv, lv = h.to_numpy(), l.to_numpy()
    first = 0 if touch_tail is None else max(0, len(d) - touch_tail)
    touches = [0] * first
    for i in range(first, len(d)):
        if np.isnan(lvl.iat[i]) or np.isnan(tol.iat[i]):
            touches.append(0)
            continue
        a = max(0, i - 200)
        touches.append(int(((np.abs(hv[a:i + 1] - lvl.iat[i]) <= tol.iat[i]) |
                            (np.abs(lv[a:i + 1] - lvl.iat[i]) <= tol.iat[i])).sum()))
    f["sr_strength"] = touches
    f["sr_level"] = lvl
    return f


def summary(df: pd.DataFrame, bars: int = 3) -> dict:
    """What happened on the last `bars` CLOSED bars - for the decision record."""
    f = features(df, touch_tail=bars).tail(bars)
    last = f.iloc[-1]
    flags = [c for c in f.columns if f[c].dtype != object and c not in ("range_hi", "range_lo", "eq", "external_liq_above",
                                                                         "external_liq_below", "sr_strength", "sr_level")
             and f[c].max() == 1]
    return {"zone": last.zone, "range_hi": None if pd.isna(last.range_hi) else round(float(last.range_hi), 2),
            "range_lo": None if pd.isna(last.range_lo) else round(float(last.range_lo), 2),
            "eq": None if pd.isna(last["eq"]) else round(float(last["eq"]), 2),
            "nearest_level": None if pd.isna(last.sr_level) else round(float(last.sr_level), 2),
            "level_touches": int(last.sr_strength), "recent_events": flags}
