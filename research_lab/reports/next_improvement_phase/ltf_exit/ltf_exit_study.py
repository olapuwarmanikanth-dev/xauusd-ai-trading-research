"""LTF adverse-structure exit study (pre-registered in PREREGISTRATION.md, sha256 4e013331...). Research copy only.
For every E6_3 lab trade 2004-2026: exit when a completed M1/M5/M15 bar closes beyond the previous-N-bar channel
against the trade AND the trade is in loss; exit at the next M1 open (0.10 slippage, + spread for a short).
Usage: python ltf_exit_study.py"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "reports/next_improvement_phase/edge_power"))
from edge_power_study import E6, load_lab   # noqa: E402
from xr.method_discovery import holm, paired_bootstrap_p   # noqa: E402

VARIANTS = {"X_M1": (1, 60), "X_M5": (5, 24), "X_M15": (15, 16)}
SLIP, SPREAD_MIN = 0.10, 0.20


def bars(m1, k):
    if k == 1:
        b = m1[["time", "high", "low", "close"]].copy()
    else:
        b = m1.set_index("time").resample(f"{k}min", label="left", closed="left").agg(
            {"high": "max", "low": "min", "close": "last"}).dropna().reset_index()
    b["close_time"] = b.time + pd.Timedelta(minutes=k)          # the bar is known only when it has closed
    return b


def main():
    lab = load_lab()
    t = lab[lab.strategy.isin(E6)].reset_index(drop=True)
    res = {v: np.full(len(t), np.nan) for v in VARIANTS}
    info = {v: np.zeros(len(t), bool) for v in VARIANTS}
    for y in sorted(t.entry_utc.dt.year.unique()):
        idx = np.where(t.entry_utc.dt.year == y)[0]
        m1 = pd.concat([pd.read_parquet(ROOT / "data/historical/M1" / f"year={k}", columns=["time", "open", "high", "low",
                                                                                          "close", "spread"])
                        for k in (y - 1, y, y + 1) if (ROOT / "data/historical/M1" / f"year={k}").exists()],
                       ignore_index=True).sort_values("time").reset_index(drop=True)
        m1["time"] = m1.time.dt.tz_convert("UTC")
        mt = m1.time.to_numpy("datetime64[ns]")
        mo, ms = m1.open.to_numpy(), np.maximum(m1.spread.to_numpy() / 100.0, SPREAD_MIN)
        for v, (k, n) in VARIANTS.items():
            b = bars(m1, k)
            ch_lo = b.low.rolling(n).min().shift(1).to_numpy()
            ch_hi = b.high.rolling(n).max().shift(1).to_numpy()
            ct = b.close_time.dt.tz_convert("UTC").to_numpy("datetime64[ns]")
            bc = b.close.to_numpy()
            for i in idx:
                r = t.iloc[i]
                d, e, dist = int(r.direction), float(r.entry), abs(float(r.entry) - float(r.stop))
                a = np.searchsorted(ct, r.entry_utc.to_datetime64(), "right")     # first bar closing after entry
                z = np.searchsorted(ct, r.exit_utc.to_datetime64(), "left")       # bars closing before the lab exit
                res[v][i] = r.r
                if z <= a:
                    continue
                c, lo, hi = bc[a:z], ch_lo[a:z], ch_hi[a:z]
                trig = (c < lo) & (c < e) if d == 1 else (c > hi) & (c > e)
                hit = np.where(trig)[0]
                if not len(hit):
                    continue
                j = int(np.searchsorted(mt, ct[a + hit[0]], "left"))                # next M1 open after the close
                if j >= len(mt) or mt[j] >= r.exit_utc.to_datetime64():
                    continue
                px = mo[j] - SLIP if d == 1 else mo[j] + ms[j] + SLIP
                res[v][i] = (px - e) * d / dist
                info[v][i] = True
        print(y, flush=True)
    period = np.where(t.split == "never_seen", "2004_2013", t.split)
    base = t.r.to_numpy(float)
    out, ps = {"prereg_sha256": (OUT / "PREREGISTRATION.sha256").read_text().split()[0], "trades": int(len(t))}, {}
    for v in VARIANTS:
        delta = res[v] - base
        ps[v] = paired_bootstrap_p(delta)
        ex = info[v]
        per = {p: {"n": int((period == p).sum()), "mean_delta_r": round(float(delta[period == p].mean()), 4),
                   "total_r_lab": round(float(base[period == p].sum()), 1),
                   "total_r_variant": round(float(res[v][period == p].sum()), 1)}
               for p in ("2004_2013", "train", "validation", "oos", "forward")}
        out[v] = {"exited": int(ex.sum()), "exited_pct": round(float(ex.mean() * 100), 1),
                  "exited_that_were_winners_pct": round(float((base[ex] > 0).mean() * 100), 1) if ex.any() else None,
                  "exited_that_hit_sl_pct": round(float((base[ex] <= -0.9).mean() * 100), 1) if ex.any() else None,
                  "r_saved_on_losers": round(float(delta[ex & (base < 0)].sum()), 1),
                  "r_lost_on_winners": round(float(delta[ex & (base > 0)].sum()), 1),
                  "mean_delta_r_all": round(float(delta.mean()), 4), "p_bootstrap": round(ps[v], 4), "periods": per,
                  "total_r_lab_all": round(float(base.sum()), 1), "total_r_variant_all": round(float(res[v].sum()), 1)}
    adj = holm(ps)
    for v in VARIANTS:
        per = out[v]["periods"]
        old = per["2004_2013"]
        new_lab = sum(per[p]["total_r_lab"] for p in ("train", "validation", "oos", "forward"))
        new_var = sum(per[p]["total_r_variant"] for p in ("train", "validation", "oos", "forward"))
        out[v]["p_holm"] = round(adj[v], 4)
        out[v]["PASS"] = bool(adj[v] <= 0.05 and all(per[p]["mean_delta_r"] > 0 for p in per)
                              and old["total_r_variant"] > old["total_r_lab"] and new_var > new_lab)
    (OUT / "ltf_exit_results.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
