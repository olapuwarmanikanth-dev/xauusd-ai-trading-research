"""T2 SCALPING training study: H4/H1 bias + ADX -> M5 liquidity sweep -> M5 CHoCH -> FVG retest limit entry, M1 fills.
RESEARCH ONLY (research copy). No order path, no broker, no production change.

PRE-REGISTERED RULES (fixed before any result was seen, 2026-12-08)
Operator rule: the ADX filter and the H4 bias are MANDATORY ("NO-ADX" / "NO-H4" variants are never used: in the old
project they hit too many SLs and were closed).

Bias (closed bars only, no look-ahead)
  H4  LONG: close > EMA50 and EMA20 > EMA50; SHORT mirrored.   H4 ADX(14, Wilder) >= 20.
  H1  same EMA rule must agree with H4.
Liquidity levels (known at the time of the M5 bar)
  previous UTC day high/low; Asian range 00:00-07:00 UTC high/low (after 07:00); M15 fractal (2/2) swing highs/lows
  confirmed within the last 24 h.
Setup (LONG; SHORT mirrored)
  1 SWEEP  an M5 bar trades >= 0.30 below a liquidity low and the same or one of the next 2 M5 bars closes back above it.
  2 CHoCH  within 12 M5 bars after the sweep, an M5 close above the last confirmed M5 fractal high formed before the
           sweep low (2/2 fractal).
  3 FVG    a bullish M5 fair-value gap (low[i] > high[i-2]) inside the leg sweep -> CHoCH bar; the most recent one.
           No FVG -> no trade.
  4 ENTRY  BUY LIMIT at the FVG midpoint, placed at the CHoCH bar close, valid 12 M5 bars (60 min); cancelled if price
           reaches the target before the fill.
  5 STOP   sweep extreme - 0.20.  RISK = |entry - stop| + 0.10 stop slippage must be within [1.00, MAX_SL].
  6 TARGET entry + K x |entry - stop|.
Management: entries 07:00-17:00 UTC Mon-Fri; time stop 48 M5 bars (4 h) after the fill; flat at 20:45 UTC; one position
at a time; max 3 trades per UTC day; no new trade after 2 losses in a UTC day.
Execution (M1 bid bars): ask = bid + max(bar spread, $0.15). BUY fills/limits on ask, exits on bid; SELL fills on bid,
exits on ask. A stop exit pays 0.10 slippage. Stop and target in the same M1 bar -> STOP. 0.01 lot ($1 per $1 move).
Swap: none (flat before the 21:00 UTC rollover).

Variants: MAX_SL in {5 (= 1 % of $500), 8 (research only, 1.6 %)} x K in {1.5, 2, 3}. PRIMARY = MAX_SL 5, K 2.
Selection ONLY on train (2014-2021); validation 2022-23, OOS 2024-25, forward 2026 are reported, never used to choose.
Extra checks for the primary and the train-selected variant: cost stress (spread x2 + slippage 0.20) and a random-
direction benchmark (same fill times, same stop/target distances, random side; 200 runs).
Usage: python t2_scalp_study.py"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parent
YEARS = range(2014, 2027)
SWEEP_MIN, SWEEP_BARS, CHOCH_BARS, ORDER_BARS = 0.30, 2, 12, 12
STOP_BUF, MIN_RISK, SLIP_STOP = 0.20, 1.00, 0.10
TIME_STOP_M1, MIN_SPREAD = 240, 0.15
ADX_MIN = 20.0


def load(tf, cols=("time", "open", "high", "low", "close", "spread")):
    d = pd.concat([pd.read_parquet(ROOT / "data" / "historical" / tf / f"year={y}", columns=list(cols)) for y in YEARS],
                  ignore_index=True)
    return d.sort_values("time").drop_duplicates("time").reset_index(drop=True)


def ema(x, n):
    return pd.Series(x).ewm(span=n, adjust=False).mean().to_numpy()


def adx(h, l, c, n=14):
    up, dn = np.diff(h, prepend=h[0]), -np.diff(l, prepend=l[0])
    pdm = np.where((up > dn) & (up > 0), up, 0.0)
    mdm = np.where((dn > up) & (dn > 0), dn, 0.0)
    tr = np.maximum.reduce([h - l, np.abs(h - np.roll(c, 1)), np.abs(l - np.roll(c, 1))])
    tr[0] = h[0] - l[0]
    w = lambda x: pd.Series(x).ewm(alpha=1 / n, adjust=False).mean().to_numpy()   # noqa: E731
    atr = w(tr)
    pdi, mdi = 100 * w(pdm) / atr, 100 * w(mdm) / atr
    dx = 100 * np.abs(pdi - mdi) / np.maximum(pdi + mdi, 1e-9)
    return w(dx)


def bias_table(tf, hours, with_adx):
    d = load(tf)
    c = d.close.to_numpy()
    e20, e50 = ema(c, 20), ema(c, 50)
    b = np.where((c > e50) & (e20 > e50), 1, np.where((c < e50) & (e20 < e50), -1, 0))
    t = pd.DataFrame({"avail": d.time + pd.Timedelta(hours=hours), f"b_{tf}": b})
    if with_adx:
        t[f"adx_{tf}"] = adx(d.high.to_numpy(), d.low.to_numpy(), c)
    return t


def fractals(h, l):
    """confirmed 2/2 fractal: index j is a swing high if h[j] > h[j-2..j-1] and h[j] > h[j+1..j+2]; known at j+2"""
    n = len(h)
    sh = np.zeros(n, bool)
    sl = np.zeros(n, bool)
    sh[2:-2] = (h[2:-2] > h[1:-3]) & (h[2:-2] > h[:-4]) & (h[2:-2] > h[3:-1]) & (h[2:-2] > h[4:])
    sl[2:-2] = (l[2:-2] < l[1:-3]) & (l[2:-2] < l[:-4]) & (l[2:-2] < l[3:-1]) & (l[2:-2] < l[4:])
    return sh, sl


def build_setups():
    m5 = load("M5")
    m5["avail"] = m5.time + pd.Timedelta(minutes=5)
    for tf, hrs, ax in (("H4", 4, True), ("H1", 1, False)):
        m5 = pd.merge_asof(m5.sort_values("avail"), bias_table(tf, hrs, ax).sort_values("avail"), on="avail")
    m5 = m5.sort_values("time").reset_index(drop=True)
    # daily levels
    day = m5.time.dt.floor("D")
    dd = m5.groupby(day).agg(dh=("high", "max"), dl=("low", "min"))
    dd["pdh"], dd["pdl"] = dd.dh.shift(1), dd.dl.shift(1)
    m5["pdh"], m5["pdl"] = day.map(dd.pdh).to_numpy(), day.map(dd.pdl).to_numpy()
    hr = m5.time.dt.hour
    asia = m5[hr < 7].groupby(day[hr < 7]).agg(ah=("high", "max"), al=("low", "min"))
    m5["ah"], m5["al"] = day.map(asia.ah).to_numpy(), day.map(asia.al).to_numpy()
    m5.loc[hr < 7, ["ah", "al"]] = np.nan
    # M15 fractal levels (confirmed 2 bars later), kept 24 h
    m15 = load("M15", ("time", "high", "low"))
    sh15, sl15 = fractals(m15.high.to_numpy(), m15.low.to_numpy())
    conf = m15.time + pd.Timedelta(minutes=15 * 3)
    fh = pd.DataFrame({"t": conf[sh15], "lv": m15.high[sh15]}).sort_values("t")
    fl = pd.DataFrame({"t": conf[sl15], "lv": m15.low[sl15]}).sort_values("t")
    fh_t, fh_v = fh.t.to_numpy(), fh.lv.to_numpy()
    fl_t, fl_v = fl.t.to_numpy(), fl.lv.to_numpy()

    T = m5.time.to_numpy()
    A = m5.avail.to_numpy()
    O, H, L, C = (m5[k].to_numpy() for k in ("open", "high", "low", "close"))
    sh5, sl5 = fractals(H, L)
    bH4, aH4, bH1 = m5.b_H4.to_numpy(), m5.adx_H4.to_numpy(), m5.b_H1.to_numpy()
    pdh, pdl, ah, al = (m5[k].to_numpy() for k in ("pdh", "pdl", "ah", "al"))
    hour, wd = m5.time.dt.hour.to_numpy(), m5.time.dt.weekday.to_numpy()
    n = len(m5)
    setups = []
    last_sh = np.full(n, np.nan)          # last confirmed M5 fractal high known at bar i (confirmed at j+2)
    last_sl = np.full(n, np.nan)
    cur_h = cur_l = np.nan
    for i in range(n):
        j = i - 2
        if j >= 0 and sh5[j]:
            cur_h = H[j]
        if j >= 0 and sl5[j]:
            cur_l = L[j]
        last_sh[i], last_sl[i] = cur_h, cur_l

    def levels(i, side):
        t = A[i]
        if side == 1:
            k0, k1 = np.searchsorted(fl_t, t - np.timedelta64(24, "h")), np.searchsorted(fl_t, t, "right")
            lv = [pdl[i], al[i]] + list(fl_v[k0:k1])
        else:
            k0, k1 = np.searchsorted(fh_t, t - np.timedelta64(24, "h")), np.searchsorted(fh_t, t, "right")
            lv = [pdh[i], ah[i]] + list(fh_v[k0:k1])
        return [x for x in lv if np.isfinite(x)]

    for i in range(3, n - CHOCH_BARS - 1):
        if wd[i] > 4 or hour[i] < 7 or hour[i] >= 17:
            continue
        if not (aH4[i] >= ADX_MIN) or bH4[i] == 0 or bH4[i] != bH1[i]:
            continue
        side = int(bH4[i])
        lv = levels(i, side)
        if not lv:
            continue
        if side == 1:
            swept = [x for x in lv if L[i] <= x - SWEEP_MIN]
            if not swept:
                continue
            level = max(swept)
            back = next((k for k in range(i, min(i + SWEEP_BARS + 1, n)) if C[k] > level), None)
            if back is None:
                continue
            ext = L[i:back + 1].min()
            ch_lvl = last_sh[i]
            if not np.isfinite(ch_lvl) or ch_lvl <= level:
                continue
            ch = next((k for k in range(back, min(i + CHOCH_BARS + 1, n)) if C[k] > ch_lvl), None)
            if ch is None:
                continue
            fvg = [k for k in range(i + 2, ch + 1) if L[k] > H[k - 2]]
            if not fvg:
                continue
            k = fvg[-1]
            entry = (L[k] + H[k - 2]) / 2
            stop = ext - STOP_BUF
        else:
            swept = [x for x in lv if H[i] >= x + SWEEP_MIN]
            if not swept:
                continue
            level = min(swept)
            back = next((k for k in range(i, min(i + SWEEP_BARS + 1, n)) if C[k] < level), None)
            if back is None:
                continue
            ext = H[i:back + 1].max()
            ch_lvl = last_sl[i]
            if not np.isfinite(ch_lvl) or ch_lvl >= level:
                continue
            ch = next((k for k in range(back, min(i + CHOCH_BARS + 1, n)) if C[k] < ch_lvl), None)
            if ch is None:
                continue
            fvg = [k for k in range(i + 2, ch + 1) if H[k] < L[k - 2]]
            if not fvg:
                continue
            k = fvg[-1]
            entry = (H[k] + L[k - 2]) / 2
            stop = ext + STOP_BUF
        risk = abs(entry - stop) + SLIP_STOP
        if risk < MIN_RISK or risk > 8.0:
            continue
        setups.append({"sweep_time": T[i], "place_time": A[ch], "side": side, "level": level, "entry": entry,
                       "stop": stop, "risk": risk})
    s = pd.DataFrame(setups).drop_duplicates(["place_time", "side"]).sort_values("place_time").reset_index(drop=True)
    return s


def load_m1():
    d = load("M1")
    t = d.time.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy().astype("datetime64[m]").astype(np.int64)
    return t, d.high.to_numpy(), d.low.to_numpy(), d.close.to_numpy(), np.maximum(d.spread.to_numpy() * 0.01, MIN_SPREAD)


def m(ts):
    return np.datetime64(pd.Timestamp(ts).tz_localize(None) if pd.Timestamp(ts).tzinfo else pd.Timestamp(ts), "m").astype(np.int64)


def simulate(setups, M1, max_sl, k, spread_mult=1.0, slip=SLIP_STOP, sides=None):
    T, H, L, C, S = M1
    S = S * spread_mult
    trades, busy_until = [], -1
    day_n, day_loss = {}, {}
    for idx, r in enumerate(setups.itertuples()):
        if r.risk - SLIP_STOP + slip > max_sl:
            continue
        side = r.side if sides is None else sides[idx]
        i0 = int(np.searchsorted(T, m(r.place_time)))
        if i0 >= len(T) or T[i0] < busy_until:
            continue
        dkey = int(T[i0] // 1440)
        if day_n.get(dkey, 0) >= 3 or day_loss.get(dkey, 0) >= 2:
            continue
        dist = abs(r.entry - r.stop)
        # for a random-direction benchmark the stop/target are mirrored around the same entry
        stop = r.entry - dist if side == 1 else r.entry + dist
        tgt = r.entry + k * dist if side == 1 else r.entry - k * dist
        day_end = (T[i0] // 1440) * 1440 + 20 * 60 + 45
        i_exp = int(np.searchsorted(T, min(T[i0] + ORDER_BARS * 5, day_end)))
        h, l, s = H[i0:i_exp], L[i0:i_exp], S[i0:i_exp]
        if side == 1:
            fill, gone = l + s <= r.entry, h >= tgt
        else:
            fill, gone = h >= r.entry, l + s <= tgt
        if not fill.any():
            continue
        f = int(np.argmax(fill))
        if gone[:f].any():
            continue
        fi = i0 + f
        i_end = int(np.searchsorted(T, min(T[fi] + TIME_STOP_M1, day_end)))
        i_end = max(i_end, fi + 1)
        h, l, c, s = H[fi:i_end], L[fi:i_end], C[fi:i_end], S[fi:i_end]
        if side == 1:
            hs, ht = l <= stop, h >= tgt
        else:
            hs, ht = h + s >= stop, l + s <= tgt
        # the fill bar itself is included (a stop in the fill bar counts; stop before target in the same bar)
        a = int(np.argmax(hs)) if hs.any() else None
        b = int(np.argmax(ht)) if ht.any() else None
        if a is not None and (b is None or a <= b):
            px, why, j = stop, "SL", a
            pnl = -(dist + slip)
        elif b is not None:
            px, why, j = tgt, "TP", b
            pnl = k * dist
        else:
            j = len(h) - 1
            px = c[j] if side == 1 else c[j] + s[j]
            why = "TIME"
            pnl = (px - r.entry) if side == 1 else (r.entry - px)
        busy_until = T[fi + j] + 1
        day_n[dkey] = day_n.get(dkey, 0) + 1
        if pnl < 0:
            day_loss[dkey] = day_loss.get(dkey, 0) + 1
        t = pd.Timestamp(r.place_time)
        trades.append({"fill_min": int(T[fi]), "time": t, "year": t.year, "side": side, "entry": r.entry, "stop": stop,
                       "target": tgt, "risk_usd": round(dist + slip, 2), "reason": why, "pnl_usd": round(pnl, 2),
                       "r": round(pnl / (dist + slip), 3)})
    return pd.DataFrame(trades)


def split(y):
    return "train" if y <= 2021 else "validation" if y <= 2023 else "oos" if y <= 2025 else "forward"


def stats(t):
    if t.empty:
        return {"n": 0}
    p = t.pnl_usd
    eq = 500 + p.cumsum()
    pk = eq.cummax().clip(lower=500)
    g, ls = p[p > 0].sum(), -p[p < 0].sum()
    return {"n": int(len(t)), "net": round(float(p.sum()), 2), "win%": round(float((p > 0).mean() * 100), 1),
            "pf": round(float(g / ls), 3) if ls > 0 else None, "exp_r": round(float(t.r.mean()), 3),
            "max_dd%": round(float(((pk - eq) / pk).max() * 100), 1), "min_equity": round(float(eq.min()), 2),
            "sl%": round(float((t.reason == "SL").mean() * 100), 1),
            "by_split": {s: round(float(v), 2) for s, v in t.groupby(t.year.map(split)).pnl_usd.sum().items()},
            "trades_by_split": {s: int(v) for s, v in t.groupby(t.year.map(split)).size().items()}}


def main():
    setups = build_setups()
    setups.to_csv(OUT / "t2_setups.csv", index=False)
    M1 = load_m1()
    res = {"setups": int(len(setups)), "variants": {}}
    trades = {}
    for msl in (5.0, 8.0):
        for k in (1.5, 2.0, 3.0):
            nm = f"SL{int(msl)}_K{k}"
            t = simulate(setups, M1, msl, k)
            trades[nm] = t
            t.to_csv(OUT / f"t2_trades_{nm}.csv", index=False)
            res["variants"][nm] = stats(t)
    tr = {nm: (v["by_split"].get("train", 0.0) / max(v["trades_by_split"].get("train", 1), 1))
          for nm, v in res["variants"].items() if v.get("trades_by_split", {}).get("train", 0) >= 100}
    sel = max(tr, key=tr.get) if tr else None
    res["primary"] = "SL5_K2.0"
    res["train_selected"] = sel
    rng = np.random.default_rng(7)
    for nm in dict.fromkeys(["SL5_K2.0", sel]):
        if nm is None:
            continue
        msl, k = float(nm.split("_")[0][2:]), float(nm.split("_K")[1])
        stress = simulate(setups, M1, msl, k, spread_mult=2.0, slip=0.20)
        res[f"{nm}_cost_stress"] = stats(stress)
        real = trades[nm].pnl_usd.sum()
        sims = []
        for _ in range(200):
            sides = rng.choice([-1, 1], size=len(setups))
            sims.append(simulate(setups, M1, msl, k, sides=sides).pnl_usd.sum())
        sims = np.array(sims)
        res[f"{nm}_random_direction"] = {"runs": 200, "agent_net": round(float(real), 2),
                                         "random_mean": round(float(sims.mean()), 2),
                                         "random_p95": round(float(np.percentile(sims, 95)), 2),
                                         "p_random_ge_agent": round(float((sims >= real).mean()), 3)}
    (OUT / "t2_results.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
