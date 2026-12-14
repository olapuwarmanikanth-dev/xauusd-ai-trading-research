"""FX WOLF remaining methods (W2 box rejection, W3 dynamic-level rejection, W4 news reversal).
Pre-registered in PREREGISTRATION.md. RESEARCH ONLY - no order path. Usage: python fxwolf_methods_study.py"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[2]
sys.path.insert(0, str(OUT.parent / "velocity_box"))
import velocity_box_study as vb   # noqa: E402
from xr.method_discovery import holm, paired_bootstrap_p   # noqa: E402

YEARS = vb.YEARS
VARIANTS = ["W2_EDGE", "W2_2R", "W3_E20", "W3_E50", "W4_2R"]
TIME_STOP = 240


def sim(m1, j, d, stop, tgt_fn, spr_mult=1.0, slip=0.10, session=True):
    """Fill at M1 j on side d; stop price fixed; tgt_fn(entry, risk) -> target price. Returns (R, exit idx) or None."""
    s = m1.spr * spr_mult
    e = m1.o[j] + s[j] if d == 1 else m1.o[j]
    risk = (e - stop) * d + 0.10
    return e, risk, s


def walk(m1, j, d, e, stop, tgt, risk, s, slip, session=True):
    end = min(j + TIME_STOP, len(m1.o) - 1)
    if session:
        fl = vb.first(m1.flat[j + 1:end + 1])
        end = min(end, j + 1 + fl) if fl < 10 ** 9 else end
    sl_ = slice(j, end)
    if d == 1:
        hi, lo = m1.h[sl_], m1.l[sl_]
    else:
        hi, lo = m1.h[sl_] + s[sl_], m1.l[sl_] + s[sl_]
    ev_s = vb.first(lo <= stop if d == 1 else hi >= stop)
    ev_t = vb.first(hi >= tgt if d == 1 else lo <= tgt)
    if ev_s <= ev_t and ev_s < 10 ** 9:
        px, k = stop - d * slip, ev_s
    elif ev_t < 10 ** 9:
        px, k = tgt, ev_t
    else:
        k = end - j
        px = m1.o[end] if d == 1 else m1.o[end] + s[end]
    return (px - e) * d / risk, j + k


def m3_frame(m1, bias_tab, atr_tab, m15_ema):
    d = m1.df.set_index("time")
    b = d.resample("3min", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"}).dropna().reset_index()
    b["avail"] = b.time + pd.Timedelta(minutes=3)
    b = pd.merge_asof(b, bias_tab, on="avail")
    b = pd.merge_asof(b, atr_tab, on="avail")
    b = pd.merge_asof(b, m15_ema, on="avail")
    b["bias"] = np.where((b.adx_H4 >= vb.ADX_MIN) & (b.b_H4 != 0) & (b.b_H4 == b.b_H1), b.b_H4, 0)
    tm = b.avail.dt.hour * 60 + b.avail.dt.minute
    b["sess"] = (tm >= 210) & (tm <= 930) & (b.avail.dt.weekday < 5)
    return b


def sig_w2(b, n=20):
    bh, bl = b.high.shift(1).rolling(n).max(), b.low.shift(1).rolling(n).min()
    w = bh - bl
    ok = b.sess & (b.bias != 0) & (w >= vb.W_MIN) & (w <= vb.W_MAX) & (w <= 1.5 * b.atr15 * np.sqrt(n * 3 / 15))
    mid = (bh + bl) / 2
    lg = ok & (b.bias == 1) & (b.low <= bl + 0.1 * w) & (b.low >= bl - 0.3 * w) & (b.close > b.open) \
        & (b.close >= bl + 0.25 * w) & (b.close < mid)
    sh = ok & (b.bias == -1) & (b.high >= bh - 0.1 * w) & (b.high <= bh + 0.3 * w) & (b.close < b.open) \
        & (b.close <= bh - 0.25 * w) & (b.close > mid)
    side = np.where(lg, 1, np.where(sh, -1, 0))
    stop = np.where(side == 1, np.minimum(b.low, bl) - 0.20, np.maximum(b.high, bh) + 0.20)
    edge = np.where(side == 1, bh - 0.10, bl + 0.10)
    s = pd.DataFrame({"avail": b.avail, "side": side, "stop": stop, "edge": edge})
    return s[s.side != 0].reset_index(drop=True)


def sig_w3(b, col):
    dyn = b[col]
    lo5, hi5 = b.low.rolling(5).min(), b.high.rolling(5).max()
    prev_above = (b.close.shift(1) > dyn) & (b.close.shift(2) > dyn) & (b.close.shift(3) > dyn)
    prev_below = (b.close.shift(1) < dyn) & (b.close.shift(2) < dyn) & (b.close.shift(3) < dyn)
    ok = b.sess & (b.bias != 0)
    lg = ok & (b.bias == 1) & (b.low <= dyn) & (b.close > dyn) & (b.close > b.open) & prev_above
    sh = ok & (b.bias == -1) & (b.high >= dyn) & (b.close < dyn) & (b.close < b.open) & prev_below
    side = np.where(lg, 1, np.where(sh, -1, 0))
    stop = np.where(side == 1, lo5 - 0.20, hi5 + 0.20)
    s = pd.DataFrame({"avail": b.avail, "side": side, "stop": stop, "edge": np.nan})
    return s[s.side != 0].reset_index(drop=True)


def sig_w4(m1, events, bias_tab):
    rows = []
    for t in events:
        T = np.datetime64(t.tz_convert("UTC").tz_localize(None), "ns")
        i = int(np.searchsorted(m1.t, T, "left"))
        if i + 61 >= len(m1.t) or m1.t[i] != T:
            continue
        mv = m1.c[i + 4] - m1.o[i]
        if abs(mv) < 3.0:
            continue
        s = 1 if mv > 0 else -1
        ext = m1.h[i:i + 5].max() if s == 1 else m1.l[i:i + 5].min()
        rev = (m1.c[i + 5:i + 61] < m1.o[i]) if s == 1 else (m1.c[i + 5:i + 61] > m1.o[i])
        k = vb.first(rev)
        if k >= 10 ** 9:
            continue
        avail = pd.Timestamp(m1.t[i + 5 + k], tz="UTC") + pd.Timedelta(minutes=1)
        rows.append({"avail": avail, "side": -s, "stop": ext + 0.20 if s == 1 else ext - 0.20, "edge": np.nan})
    s = pd.DataFrame(rows, columns=["avail", "side", "stop", "edge"])
    if not len(s):
        return s
    s["avail"] = s.avail.astype(bias_tab.avail.dtype)
    s = pd.merge_asof(s.sort_values("avail"), bias_tab, on="avail")
    bias = np.where((s.adx_H4 >= vb.ADX_MIN) & (s.b_H4 != 0) & (s.b_H4 == s.b_H1), s.b_H4, 0)
    return s[s.side == bias].reset_index(drop=True)


def run(m1, sig, variant, year, spr_mult=1.0, slip=0.10):
    rmin, rmax, session = (2.0, 25.0, False) if variant == "W4_2R" else (1.5, 8.0, True)
    out, busy, cur, dn, dl = [], -1, None, 0, 0
    for r in sig.itertuples():
        if r.avail.year != year:
            continue
        a = np.datetime64(r.avail.tz_convert("UTC").tz_localize(None), "ns")
        j = int(np.searchsorted(m1.t, a, "left"))
        if j >= len(m1.t) - 2 or j <= busy or (m1.t[j] - a) > np.timedelta64(10, "m"):
            continue
        day = r.avail.date()
        if day != cur:
            cur, dn, dl = day, 0, 0
        if dn >= 3 or dl >= 2:
            continue
        d = int(r.side)
        e, risk, s = sim(m1, j, d, r.stop, None, spr_mult, slip)
        if not (rmin <= risk <= rmax):
            continue
        if variant == "W2_EDGE":
            tgt = r.edge
            if (tgt - e) * d <= 0:
                continue
        else:
            tgt = e + d * 2.0 * risk
        R, x = walk(m1, j, d, e, r.stop, tgt, risk, s, slip, session)
        busy = x
        dn += 1
        dl += R < 0
        out.append({"entry_utc": pd.Timestamp(m1.t[j], tz="UTC"), "side": d, "risk": risk, "r": R,
                    "j": j, "tgt_dist": abs(tgt - e)})
    return out


def flip_r(m1, t, variant, spr_mult=1.0, slip=0.10):
    """Same fill time and same stop/target distances, opposite side."""
    session = variant != "W4_2R"
    res = []
    for r in t.itertuples():
        j, d = int(r.j), -int(r.side)
        s = m1.spr * spr_mult
        e = m1.o[j] + s[j] if d == 1 else m1.o[j]
        stop = e - d * (r.risk - 0.10)
        tgt = e + d * r.tgt_dist
        res.append(walk(m1, j, d, e, stop, tgt, r.risk, s, slip, session)[0])
    return res


def main():
    bias_tab = pd.merge_asof(vb.bias("H4", 4, True).sort_values("avail"),
                             vb.bias("H1", 1, False).sort_values("avail"), on="avail")
    atr_tab = vb.atr15().sort_values("avail")
    m15 = vb.load("M15", YEARS, ("time", "close"))
    m15_ema = pd.DataFrame({"avail": m15.time + pd.Timedelta(minutes=15),
                            "e20": vb.ema(m15.close.to_numpy(), 20), "e50": vb.ema(m15.close.to_numpy(), 50)})
    events = pd.read_parquet(ROOT / "data/context/calendar.parquet").time.tolist()
    res = {v: [] for v in VARIANTS}
    stress = {v: [] for v in VARIANTS}
    for y in YEARS:
        m1 = vb.M1(y)
        b = m3_frame(m1, bias_tab, atr_tab, m15_ema)
        sigs = {"W2_EDGE": sig_w2(b), "W3_E20": sig_w3(b, "e20"), "W3_E50": sig_w3(b, "e50"),
                "W4_2R": sig_w4(m1, [e for e in events if e.year == y], bias_tab)}
        sigs["W2_2R"] = sigs["W2_EDGE"]
        for v in VARIANTS:
            tr = run(m1, sigs[v], v, y)
            if tr:
                t = pd.DataFrame(tr)
                t["r_flip"] = flip_r(m1, t, v)
                res[v] += t.to_dict("records")
            stress[v] += run(m1, sigs[v], v, y, 2.0, 0.20)
        print(y, {v: len(res[v]) for v in VARIANTS}, flush=True)
    rng = np.random.default_rng(5)
    summary, pv = {"prereg_sha256": (OUT / "PREREGISTRATION.sha256").read_text().split()[0]}, {}
    for v in VARIANTS:
        t = pd.DataFrame(res[v])
        if not len(t):
            summary[v] = {"trades": 0, "verdict": "INSUFFICIENT"}
            pv[v] = 1.0
            continue
        t.drop(columns=["j"]).to_csv(OUT / f"trades_{v}.csv", index=False)
        t["period"] = t.entry_utc.dt.year.map(vb.period)
        st = pd.DataFrame(stress[v])
        per = {p: {"trades": int(len(g)), "pf": round(vb.pf(g.r), 3), "mean_r": round(float(g.r.mean()), 4),
                   "total_r": round(float(g.r.sum()), 2), "win": round(float((g.r > 0).mean()), 3)}
               for p, g in t.groupby("period")}
        pv[v] = paired_bootstrap_p(t.r.to_numpy())
        rand = np.array([np.where(rng.random(len(t)) < 0.5, t.r, t.r_flip).sum() for _ in range(200)])
        summary[v] = {"periods": per, "trades": int(len(t)), "full_pf": round(vb.pf(t.r), 3),
                      "full_total_r": round(float(t.r.sum()), 2), "boot_p": pv[v],
                      "random_p95": round(float(np.percentile(rand, 95)), 2),
                      "stress_pf": round(vb.pf(st.r), 3) if len(st) else None}
        vb.account(t).to_csv(OUT / f"account_{v}.csv", index=False)
    hp = holm(pv)
    for v in VARIANTS:
        s = summary[v]
        if s.get("trades", 0) == 0:
            continue
        s["holm_p"] = hp[v]
        need = ("Discovery", "Validation", "OOS")
        s["checks"] = {"pf_all_periods": all(s["periods"].get(p, {}).get("pf", 0) > 1.10 for p in need),
                       "holm": hp[v] < 0.05, "beats_random": s["full_total_r"] > s["random_p95"],
                       "stress": (s["stress_pf"] or 0) > 1.0}
        if v == "W4_2R" and s["trades"] < 60:
            s["verdict"] = "INSUFFICIENT"
        else:
            s["verdict"] = "CANDIDATE" if all(s["checks"].values()) else "REJECTED"
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    print(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()
