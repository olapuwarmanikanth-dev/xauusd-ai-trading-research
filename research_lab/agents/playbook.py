"""Trader playbook: the top-down analysis XAUUSD analysts do on YouTube / live streams (workflow learned by Agent 10,
knowledge/analysis_methods.json), executed on the real stored bars - plus 11-year evidence of how those levels behave.

Steps: 1 structure (D1/H4 swings, BOS) and trend -> 2 drivers (not in local data: says so) -> 3 levels (S/R zones from
H4 swings, PDH/PDL, PWH/PWL, round numbers, daily pivots, Fibonacci of the last H4 leg) -> 4 liquidity (equal highs /
lows not yet taken, unfilled H1 FVGs) -> 5 momentum (RSI, divergence) -> 6 session -> 7 scenarios (bull / bear /
breakout plans with entry zone, SL, TP1/TP2, RR, invalidation) and a preferred side or 'wait'.
Research only: a plan is a hypothesis to watch, not an order."""

import json

import numpy as np
import pandas as pd

from strategies import library3
from xr import indicators as ind

SERVER_TZ = "Europe/Athens"          # broker day = EET/EEST midnight (same EU DST rule as the store conversion)


def _days(h1):
    d = h1.assign(day=h1.time.dt.tz_convert(SERVER_TZ).dt.date)
    return d.groupby("day").agg(open=("open", "first"), high=("high", "max"), low=("low", "min"),
                                close=("close", "last"), start=("time", "first"))


def _swings(df, k=2):
    fh, fl = ind.fractals(df, k)
    return fh.dropna(), fl.dropna()


def structure(df, k=2):
    sh, sl = _swings(df, k)
    if len(sh) < 2 or len(sl) < 2:
        return {"structure": "unknown"}
    hh, hl = sh.iat[-1] > sh.iat[-2], sl.iat[-1] > sl.iat[-2]
    s = "bullish (HH + HL)" if hh and hl else "bearish (LH + LL)" if not hh and not hl else \
        "expanding / mixed" if hh else "contracting / mixed"
    c = df.close.iat[-1]
    bos = "bullish BOS (close above last swing high)" if c > sh.iat[-1] else \
        "bearish BOS (close below last swing low)" if c < sl.iat[-1] else "inside last swing range"
    return {"structure": s, "last_swing_high": round(float(sh.iat[-1]), 2), "last_swing_low": round(float(sl.iat[-1]), 2),
            "bos": bos}


def _cluster(vals, tol):
    out = []
    for v in sorted(vals):
        if out and v - out[-1][0] <= tol:            # anchored on the zone start: no chaining
            out[-1].append(v)
        else:
            out.append([v])
    return [{"price": round(float(np.mean(g)), 2), "touches": len(g)} for g in out]


def level_stats(store, cache_path) -> dict:
    """How the playbook levels behaved 2015-2025 (cached). Pure history statistics - forward-looking is fine here."""
    if cache_path.exists():
        return json.loads(cache_path.read_text(encoding="utf-8"))
    h1 = store.read("H1", "2015-01-01", "2026-01-01").reset_index(drop=True)
    d = _days(h1)
    d = d[(d.high - d.low) > 0]
    up = d.close.shift(1) > ind.ema(d.close, 50).shift(1)
    took_h, took_l = d.high > d.high.shift(1), d.low < d.low.shift(1)
    acc_h = (d.close > d.high.shift(1))[took_h].mean()
    acc_l = (d.close < d.low.shift(1))[took_l].mean()
    # unfilled H1 FVG filled within 24 bars?
    lo, hi = h1.low.to_numpy(), h1.high.to_numpy()
    fut_min = pd.Series(lo[::-1]).rolling(24, min_periods=1).min()[::-1].shift(-1).to_numpy()
    fut_max = pd.Series(hi[::-1]).rolling(24, min_periods=1).max()[::-1].shift(-1).to_numpy()
    bull = np.flatnonzero(lo[2:] > hi[:-2]) + 2
    bear = np.flatnonzero(hi[2:] < lo[:-2]) + 2
    fvg_fill = float(np.nanmean(np.r_[fut_min[bull] <= hi[bull - 2], fut_max[bear] >= lo[bear - 2]]))
    # H4 swing high / low taken within the next 30 H4 bars
    h4 = store.read("H4", "2015-01-01", "2026-01-01").reset_index(drop=True)
    fh, fl = ind.fractals(h4, 2)
    H, L = h4.high.to_numpy(), h4.low.to_numpy()
    fmax = pd.Series(H[::-1]).rolling(30, min_periods=1).max()[::-1].shift(-1).to_numpy()
    fmin = pd.Series(L[::-1]).rolling(30, min_periods=1).min()[::-1].shift(-1).to_numpy()
    ih, il = np.flatnonzero(fh.notna().to_numpy()), np.flatnonzero(fl.notna().to_numpy())
    res = {"period": "2015-2025 (H1/H4, broker days)", "days": int(len(d)),
           "pdh_taken_pct": round(100 * took_h.mean(), 1), "pdl_taken_pct": round(100 * took_l.mean(), 1),
           "pdh_taken_pct_uptrend": round(100 * took_h[up].mean(), 1),
           "pdl_taken_pct_downtrend": round(100 * took_l[~up].mean(), 1),
           "close_beyond_pdh_when_taken_pct": round(100 * acc_h, 1),
           "close_beyond_pdl_when_taken_pct": round(100 * acc_l, 1),
           "h1_fvg_filled_24h_pct": round(100 * fvg_fill, 1),
           "h4_swing_high_taken_30bars_pct": round(100 * float(np.nanmean(fmax[ih] > fh.to_numpy()[ih])), 1),
           "h4_swing_low_taken_30bars_pct": round(100 * float(np.nanmean(fmin[il] < fl.to_numpy()[il])), 1)}
    cache_path.parent.mkdir(exist_ok=True)
    cache_path.write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res


def run(store, now_utc, stats: dict) -> dict:
    h1 = store.read("H1", now_utc - pd.Timedelta(days=200)).reset_index(drop=True)
    h4 = store.read("H4", now_utc - pd.Timedelta(days=500)).reset_index(drop=True)
    if len(h1) < 300 or len(h4) < 200:
        return {"error": "not enough bars"}
    d = _days(store.read("H1", now_utc - pd.Timedelta(days=900)).reset_index(drop=True))
    price = float(h1.close.iat[-1])
    a_h1, a_d = float(ind.atr(h1, 14).iat[-1]), float(ind.atr(d.rename(columns={}), 14).iat[-1])
    # 1 context
    dstr, h4str = structure(d.reset_index(drop=True), 2), structure(h4, 2)
    e50, e200 = ind.ema(d.close, 50).iat[-1], ind.ema(d.close, 200).iat[-1]
    trend = "UP" if price > e50 > e200 else "DOWN" if price < e50 < e200 else "MIXED"
    score = (1 if trend == "UP" else -1 if trend == "DOWN" else 0) + \
        sum(1 if s.get("structure", "").startswith("bullish") else -1 if s.get("structure", "").startswith("bearish")
            else 0 for s in (dstr, h4str))
    bias = "BULLISH" if score >= 2 else "BEARISH" if score <= -2 else "NEUTRAL / range"
    # 3 levels
    lv = []
    sh, sl = _swings(h4[h4.time >= now_utc - pd.Timedelta(days=90)].reset_index(drop=True), 2)
    for z in _cluster(list(sh) + list(sl), 0.25 * a_d):
        lv.append({**z, "kind": f"H4 S/R zone x{z['touches']}"})
    last_day = d.iloc[-1]
    prev = d.iloc[-2]
    for name, v in (("PDH", prev.high), ("PDL", prev.low), ("today high", last_day.high), ("today low", last_day.low)):
        lv.append({"price": round(float(v), 2), "kind": name, "touches": 1})
    wk = d.assign(w=pd.to_datetime(d.index).to_period("W-SUN")).groupby("w").agg(high=("high", "max"), low=("low", "min"))
    if len(wk) >= 2:
        lv += [{"price": round(float(wk.high.iat[-2]), 2), "kind": "PWH", "touches": 1},
               {"price": round(float(wk.low.iat[-2]), 2), "kind": "PWL", "touches": 1}]
    for r in (np.floor(price / 50) * 50, np.ceil(price / 50) * 50, np.floor(price / 50) * 50 - 50,
              np.ceil(price / 50) * 50 + 50):
        lv.append({"price": float(r), "kind": "round number" + (" (100)" if r % 100 == 0 else " (50)"), "touches": 1})
    P = (prev.high + prev.low + prev.close) / 3
    lv += [{"price": round(float(x), 2), "kind": k, "touches": 1} for k, x in
           (("pivot P", P), ("pivot R1", 2 * P - prev.low), ("pivot S1", 2 * P - prev.high))]
    fh, fl = sh, sl
    fib = {}
    if len(fh) and len(fl):
        hi_, lo_ = float(fh.iat[-1]), float(fl.iat[-1])
        up_leg = fh.index[-1] > fl.index[-1]
        for r in (0.382, 0.5, 0.618, 0.786):
            v = hi_ - r * (hi_ - lo_) if up_leg else lo_ + r * (hi_ - lo_)
            fib[r] = round(v, 2)
            lv.append({"price": round(v, 2), "kind": f"Fib {r} of last H4 {'up' if up_leg else 'down'} leg", "touches": 1})
    # 4 liquidity + FVG
    rh = h1[h1.time >= now_utc - pd.Timedelta(days=7)].reset_index(drop=True)
    eh, el = _swings(rh, 2)
    tol = 0.15 * a_h1
    liq = []
    for z in _cluster(list(eh), tol):
        if z["touches"] >= 2 and z["price"] > price:
            liq.append({"price": z["price"], "kind": f"equal highs x{z['touches']} (buy-side liquidity)", "touches": 2})
    for z in _cluster(list(el), tol):
        if z["touches"] >= 2 and z["price"] < price:
            liq.append({"price": z["price"], "kind": f"equal lows x{z['touches']} (sell-side liquidity)", "touches": 2})
    fvg = []
    g = h1.tail(72).reset_index(drop=True)
    for i in range(2, len(g)):
        if g.low.iat[i] > g.high.iat[i - 2] and g.low.iloc[i + 1:].min() > g.high.iat[i - 2] if i + 1 < len(g) else False:
            fvg.append({"price": round(float((g.low.iat[i] + g.high.iat[i - 2]) / 2), 2), "kind": "unfilled bullish H1 FVG",
                        "touches": 1})
        if g.high.iat[i] < g.low.iat[i - 2] and g.high.iloc[i + 1:].max() < g.low.iat[i - 2] if i + 1 < len(g) else False:
            fvg.append({"price": round(float((g.high.iat[i] + g.low.iat[i - 2]) / 2), 2), "kind": "unfilled bearish H1 FVG",
                        "touches": 1})
    lv += liq + fvg
    # confluence: merge levels within 0.15 x daily ATR
    lv.sort(key=lambda x: x["price"])
    zones = []
    for x in lv:
        if zones and x["price"] - zones[-1]["lo"] <= 0.15 * a_d:
            z = zones[-1]
            z["hi"], z["kinds"], z["weight"] = x["price"], z["kinds"] + [x["kind"]], z["weight"] + x["touches"]
        else:
            zones.append({"lo": x["price"], "hi": x["price"], "kinds": [x["kind"]], "weight": x["touches"]})
    for z in zones:
        z["mid"] = round((z["lo"] + z["hi"]) / 2, 2)
        z["confluence"] = len(z["kinds"])
    above = [z for z in zones if z["lo"] > price + 0.2 * a_h1][:4]
    below = [z for z in zones if z["hi"] < price - 0.2 * a_h1][::-1][:4]
    # 5 momentum
    r1, r4 = float(ind.rsi(h1.close, 14).iat[-1]), float(ind.rsi(h4.close, 14).iat[-1])
    dv, _ = library3.rsi_divergence(h1, {"n": 20, "gap": 5})
    div = int(dv.tail(6).replace(0, np.nan).dropna().iat[-1]) if dv.tail(6).ne(0).any() else 0
    # 7 scenarios
    def pick(zs):
        best = [z for z in zs if z["confluence"] >= 2]
        return (best or zs or [None])[0]
    s1, r1z = pick(below), pick(above)
    plans = []
    if s1 and r1z:
        nxt_up = next((z for z in above if z["lo"] > r1z["hi"]), None)
        nxt_dn = next((z for z in below if z["hi"] < s1["lo"]), None)
        sl_b = round(s1["lo"] - 0.5 * a_h1, 2)
        tp1_b, tp2_b = r1z["lo"], (nxt_up or r1z)["mid"]
        e_b = s1["hi"]
        plans.append({"plan": "BUY the pullback", "when": f"price returns to {s1['lo']}-{s1['hi']} "
                      f"({', '.join(s1['kinds'][:3])}) and an M15/H1 bullish rejection candle closes there",
                      "entry": e_b, "sl": sl_b, "tp1": tp1_b, "tp2": tp2_b,
                      "rr_tp1": round((tp1_b - e_b) / max(e_b - sl_b, 1e-9), 2),
                      "invalidation": f"H1 close below {sl_b}"})
        sl_s = round(r1z["hi"] + 0.5 * a_h1, 2)
        e_s = r1z["lo"]
        tp1_s, tp2_s = s1["hi"], (nxt_dn or s1)["mid"]
        plans.append({"plan": "SELL the rally", "when": f"price reaches {r1z['lo']}-{r1z['hi']} "
                      f"({', '.join(r1z['kinds'][:3])}) and an M15/H1 bearish rejection candle closes there",
                      "entry": e_s, "sl": sl_s, "tp1": tp1_s, "tp2": tp2_s,
                      "rr_tp1": round((e_s - tp1_s) / max(sl_s - e_s, 1e-9), 2),
                      "invalidation": f"H1 close above {sl_s}"})
        if nxt_up:
            plans.append({"plan": "BUY breakout + retest", "when": f"H1 closes above {r1z['hi']}, then retests it",
                          "entry": r1z["hi"], "sl": round(r1z["hi"] - 1.0 * a_h1, 2), "tp1": nxt_up["lo"],
                          "tp2": nxt_up["mid"], "rr_tp1": round((nxt_up["lo"] - r1z["hi"]) / a_h1, 2),
                          "invalidation": f"H1 close back below {r1z['lo']}"})
        if nxt_dn:
            plans.append({"plan": "SELL breakdown + retest", "when": f"H1 closes below {s1['lo']}, then retests it",
                          "entry": s1["lo"], "sl": round(s1["lo"] + 1.0 * a_h1, 2), "tp1": nxt_dn["hi"],
                          "tp2": nxt_dn["mid"], "rr_tp1": round((s1["lo"] - nxt_dn["hi"]) / a_h1, 2),
                          "invalidation": f"H1 close back above {s1['hi']}"})
    pref = [p for p in plans if (bias == "BULLISH" and p["plan"].startswith("BUY")) or
            (bias == "BEARISH" and p["plan"].startswith("SELL"))]
    pref = [p for p in pref if p["rr_tp1"] >= 1.5]
    verdict = (f"{bias}: prefer '{pref[0]['plan']}' (RR {pref[0]['rr_tp1']})" if pref else
               f"{bias}: no plan with RR >= 1.5 in the bias direction -> WAIT (no trade)")
    return {"price": price, "atr_h1": round(a_h1, 2), "atr_d1": round(a_d, 2),
            "1_context": {"d1": dstr, "h4": h4str, "d1_ema_trend": trend, "bias": bias},
            "2_drivers": "DXY / yields / news calendar are not in the local data - check the economic calendar before "
                         "acting (most analysts mention news in ~56 % of videos)",
            "3_4_zones_above": above, "3_4_zones_below": below, "fib_last_h4_leg": fib,
            "5_momentum": {"rsi_h1": round(r1, 1), "rsi_h4": round(r4, 1),
                           "h1_rsi_divergence_last_6_bars": {1: "bullish", -1: "bearish", 0: "none"}[div]},
            "7_plans": plans, "verdict": verdict, "history": stats}
