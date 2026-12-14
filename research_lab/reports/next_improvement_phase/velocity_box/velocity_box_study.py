"""VELOCITY BOX study (pre-registered in PREREGISTRATION.md, sha256 559dd699...). RESEARCH ONLY - no order path.
Our own public-rule reconstruction of the FX WOLF live method: H4/H1 bias + ADX -> M3 consolidation box -> M3 close
breach -> next M1 open entry, stop at the opposite box edge, break-even at +$5, target 3R (FIX2: 2R).
Usage: python velocity_box_study.py"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
import sys
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "reports/next_improvement_phase/training/t2_scalp"))
from t2_scalp_study import adx, ema   # noqa: E402
from xr.method_discovery import holm, paired_bootstrap_p   # noqa: E402

YEARS = range(2004, 2027)
VARIANTS = {"N20_BE3": (20, True, 3.0), "N20_FIX2": (20, False, 2.0),
            "N40_BE3": (40, True, 3.0), "N40_FIX2": (40, False, 2.0)}
W_MIN, W_MAX, CHASE, STOP_BUF = 2.0, 6.0, 0.5, 0.20
R_MIN, R_MAX, BE_TRIG, BE_LOCK = 2.0, 8.0, 5.0, 0.10
TIME_STOP, MIN_SPREAD = 240, 0.15
ADX_MIN = 20.0


def load(tf, years, cols=("time", "open", "high", "low", "close", "spread")):
    ps = [ROOT / "data/historical" / tf / f"year={y}" for y in years]
    d = pd.concat([pd.read_parquet(p, columns=list(cols)) for p in ps if p.exists()], ignore_index=True)
    d["time"] = d.time.dt.tz_convert("UTC")
    return d.sort_values("time").drop_duplicates("time").reset_index(drop=True)


def bias(tf, hours, with_adx):
    d = load(tf, YEARS, ("time", "high", "low", "close"))
    c = d.close.to_numpy()
    e20, e50 = ema(c, 20), ema(c, 50)
    b = np.where((c > e50) & (e20 > e50), 1, np.where((c < e50) & (e20 < e50), -1, 0))
    t = pd.DataFrame({"avail": d.time + pd.Timedelta(hours=hours), f"b_{tf}": b})
    if with_adx:
        t[f"adx_{tf}"] = adx(d.high.to_numpy(), d.low.to_numpy(), c)
    return t


def atr15():
    d = load("M15", YEARS, ("time", "high", "low", "close"))
    pc = d.close.shift(1)
    tr = pd.concat([d.high - d.low, (d.high - pc).abs(), (d.low - pc).abs()], axis=1).max(axis=1)
    return pd.DataFrame({"avail": d.time + pd.Timedelta(minutes=15),
                         "atr15": tr.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()})


def first(mask):
    k = np.flatnonzero(mask)
    return int(k[0]) if len(k) else 10 ** 9


class M1:
    def __init__(self, y):
        d = load("M1", (y - 1, y))
        self.df = d
        self.t = d.time.to_numpy("datetime64[ns]")
        self.o, self.h, self.l, self.c = (d[k].to_numpy(float) for k in ("open", "high", "low", "close"))
        self.spr = np.maximum(d.spread.to_numpy() / 100.0, MIN_SPREAD)
        tm = d.time.dt.hour * 60 + d.time.dt.minute
        self.flat = (tm >= 20 * 60 + 45).to_numpy()

    def sim(self, j, d, entry_dist, be, k_tgt, spr_mult=1.0, slip=0.10):
        """Fill at M1 index j on side d; stop at entry_dist below/above the fill; returns (R, exit index, risk)."""
        s = self.spr * spr_mult
        e = self.o[j] + s[j] if d == 1 else self.o[j]
        stop = e - d * entry_dist
        risk = entry_dist + 0.10
        tgt = e + d * k_tgt * risk
        end = min(j + TIME_STOP, len(self.o) - 1)
        fl = first(self.flat[j + 1:end + 1])
        end = min(end, j + 1 + fl) if fl < 10 ** 9 else end
        sl_ = slice(j, end)
        if d == 1:
            hi, lo = self.h[sl_], self.l[sl_]
        else:
            hi, lo = self.h[sl_] + s[sl_], self.l[sl_] + s[sl_]
        adverse = lo <= stop if d == 1 else hi >= stop
        favour = hi >= tgt if d == 1 else lo <= tgt
        ev_stop, ev_tgt = first(adverse), first(favour)
        px, k = None, None
        if be:
            bt = first(hi >= e + BE_TRIG) if d == 1 else first(lo <= e - BE_TRIG)
            if bt < min(ev_stop, ev_tgt):
                bstop = e + d * BE_LOCK
                adv2 = (lo <= bstop) if d == 1 else (hi >= bstop)
                adv2[: bt + 1] = False
                ev2 = first(adv2)
                if ev2 < ev_tgt:
                    px, k = bstop - d * slip, ev2
        if px is None:
            if ev_stop <= ev_tgt and ev_stop < 10 ** 9:
                px, k = stop - d * slip, ev_stop
            elif ev_tgt < 10 ** 9:
                px, k = tgt, ev_tgt
            else:
                k = end - j
                px = self.o[end] if d == 1 else self.o[end] + s[end]
        return (px - e) * d / risk, j + k, risk


def signals(m1, n, bias_tab, atr_tab):
    d = m1.df.set_index("time")
    b = d.resample("3min", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"}).dropna().reset_index()
    b["avail"] = b.time + pd.Timedelta(minutes=3)
    b = pd.merge_asof(b, bias_tab, on="avail")
    b = pd.merge_asof(b, atr_tab, on="avail")
    bh = b.high.shift(1).rolling(n).max()
    bl = b.low.shift(1).rolling(n).min()
    w = bh - bl
    cons = w <= 1.5 * b.atr15 * np.sqrt(n * 3 / 15)
    ok_bias = (b.adx_H4 >= ADX_MIN) & (b.b_H4 != 0) & (b.b_H4 == b.b_H1)
    tm = b.avail.dt.hour * 60 + b.avail.dt.minute
    sess = (tm >= 3 * 60 + 30) & (tm <= 15 * 60 + 30) & (b.avail.dt.weekday < 5)
    base = ok_bias & sess & cons & (w >= W_MIN) & (w <= W_MAX)
    lg = base & (b.b_H4 == 1) & (b.close > bh) & (b.close <= bh + CHASE * w) & (b.close > b.open)
    sh = base & (b.b_H4 == -1) & (b.close < bl) & (b.close >= bl - CHASE * w) & (b.close < b.open)
    s = pd.DataFrame({"avail": b.avail, "side": np.where(lg, 1, np.where(sh, -1, 0)),
                      "bh": bh, "bl": bl})
    return s[s.side != 0].reset_index(drop=True)


def run_variant(m1, sig, be, k, spr_mult=1.0, slip=0.10, year=None):
    out, busy_until = [], -1
    day_n, day_loss, cur_day = 0, 0, None
    st = np.datetime64("1970-01-01")
    for r in sig.itertuples():
        if year is not None and r.avail.year != year:
            continue
        j = int(np.searchsorted(m1.t, r.avail.to_datetime64().astype("datetime64[ns]"), "left"))
        if j >= len(m1.t) - 2 or j <= busy_until:
            continue
        if (m1.t[j] - r.avail.to_datetime64().astype("datetime64[ns]")) > np.timedelta64(10, "m"):
            continue
        day = r.avail.date()
        if day != cur_day:
            cur_day, day_n, day_loss = day, 0, 0
        if day_n >= 3 or day_loss >= 2:
            continue
        d = int(r.side)
        e = m1.o[j] + m1.spr[j] * spr_mult if d == 1 else m1.o[j]
        stop = (r.bl - STOP_BUF) if d == 1 else (r.bh + STOP_BUF)
        dist = (e - stop) * d
        if not (R_MIN <= dist + 0.10 <= R_MAX):
            continue
        R, x, risk = m1.sim(j, d, dist, be, k, spr_mult, slip)
        Rf, _, _ = m1.sim(j, -d, dist, be, k, spr_mult, slip)       # same distances, opposite side (benchmark)
        busy_until = x
        day_n += 1
        day_loss += R < 0
        out.append({"entry_utc": pd.Timestamp(m1.t[j], tz="UTC"), "exit_utc": pd.Timestamp(m1.t[x], tz="UTC"),
                    "side": d, "risk": risk, "r": R, "r_flip": Rf})
    return out


def period(y):
    return "Discovery" if y <= 2014 else ("Validation" if y <= 2019 else "OOS")


def pf(r):
    r = np.asarray(r)
    g, l = r[r > 0].sum(), -r[r < 0].sum()
    return float(g / l) if l > 0 else float("inf")


def account(tr, cap=10_000.0, risk=0.01):
    rows, bal, peak = [], cap, cap
    for y, g in tr.groupby(tr.entry_utc.dt.year):
        start, mdd = bal, 0.0
        for r in g.r:
            bal += bal * risk * r
            peak = max(peak, bal)
            mdd = max(mdd, (peak - bal) / peak)
        rows.append({"Year": int(y), "Start Balance": round(start, 2), "P/L": round(bal - start, 2),
                     "Return %": round((bal / start - 1) * 100, 2), "End Balance": round(bal, 2),
                     "Available": round(bal, 2), "Trades": len(g), "Win %": round((g.r > 0).mean() * 100, 1),
                     "Max DD %": round(mdd * 100, 2)})
    return pd.DataFrame(rows)


def main():
    bias_tab = pd.merge_asof(bias("H4", 4, True).sort_values("avail"), bias("H1", 1, False).sort_values("avail"),
                             on="avail")
    atr_tab = atr15().sort_values("avail")
    res = {v: [] for v in VARIANTS}
    stress = {v: [] for v in VARIANTS}
    for y in YEARS:
        m1 = M1(y)
        for n in sorted({v[0] for v in VARIANTS.values()}):
            sig = signals(m1, n, bias_tab, atr_tab)
            for v, (nv, be, k) in VARIANTS.items():
                if nv != n:
                    continue
                res[v] += run_variant(m1, sig, be, k, year=y)
                stress[v] += run_variant(m1, sig, be, k, 2.0, 0.20, year=y)
        print(y, {v: len(res[v]) for v in VARIANTS}, flush=True)
    summary, pv = {"prereg_sha256": (OUT / "PREREGISTRATION.sha256").read_text().split()[0]}, {}
    rng = np.random.default_rng(5)
    for v in VARIANTS:
        t = pd.DataFrame(res[v])
        t.to_csv(OUT / f"trades_{v}.csv", index=False)
        t["period"] = t.entry_utc.dt.year.map(period)
        st = pd.DataFrame(stress[v])
        per = {p: {"trades": int(len(g)), "pf": round(pf(g.r), 3), "mean_r": round(float(g.r.mean()), 4),
                   "total_r": round(float(g.r.sum()), 2), "win": round(float((g.r > 0).mean()), 3)}
               for p, g in t.groupby("period")}
        pv[v] = paired_bootstrap_p(t.r.to_numpy())
        rand = np.array([np.where(rng.random(len(t)) < 0.5, t.r, t.r_flip).sum() for _ in range(200)])
        summary[v] = {"periods": per, "full_pf": round(pf(t.r), 3), "full_total_r": round(float(t.r.sum()), 2),
                      "trades": int(len(t)), "boot_p": pv[v], "random_p95": round(float(np.percentile(rand, 95)), 2),
                      "stress_pf": round(pf(st.r), 3), "stress_trades": int(len(st))}
        account(t).to_csv(OUT / f"account_{v}.csv", index=False)
    hp = holm(pv)
    for v in VARIANTS:
        s = summary[v]
        s["holm_p"] = hp[v]
        s["checks"] = {"pf_all_periods": all(s["periods"].get(p, {}).get("pf", 0) > 1.10
                                             for p in ("Discovery", "Validation", "OOS")),
                       "holm": hp[v] < 0.05, "beats_random": s["full_total_r"] > s["random_p95"],
                       "stress": s["stress_pf"] > 1.0}
        s["verdict"] = "CANDIDATE" if all(s["checks"].values()) else "REJECTED"
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    print(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()
