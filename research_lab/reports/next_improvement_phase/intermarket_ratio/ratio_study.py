"""Gold/silver ratio study (pre-registered in PREREGISTRATION.md). Research only. Usage: python ratio_study.py"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import math


def _p_two(t):
    return math.erfc(abs(t) / math.sqrt(2))          # normal approximation (n is large); scipy is not installed


def spearman(x, y):
    rx, ry = pd.Series(x).rank().to_numpy(), pd.Series(y).rank().to_numpy()
    r = float(np.corrcoef(rx, ry)[0, 1])
    n = len(rx)
    t = r * math.sqrt((n - 2) / max(1e-12, 1 - r * r))
    return r, _p_two(t)


def welch_greater(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    t = (a.mean() - b.mean()) / math.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
    return 0.5 * math.erfc(t / math.sqrt(2))

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "reports/next_improvement_phase/edge_power"))
from xr.clock import server_to_utc   # noqa: E402
from xr.method_discovery import holm   # noqa: E402
from edge_power_study import E6, ROBUST4, load_lab   # noqa: E402

PERIODS = {"P0": ("2010-03-01", "2014-01-01"), "TRAIN": ("2014-01-01", "2022-01-01"), "TEST": ("2022-01-01", "2027-01-01")}


def samples():
    g = pd.concat([pd.read_parquet(p, columns=["time", "close"]) for p in sorted((ROOT / "data/historical/H1").glob("year=*"))])
    g["time"] = pd.to_datetime(g.time, utc=True)
    s = pd.read_parquet(ROOT / "data/macro/XAGUSD_H1.parquet", columns=["time", "close"])
    st = s.time.dt.tz_localize(None) if s.time.dt.tz is not None else s.time
    s["time"] = pd.to_datetime(server_to_utc(st), utc=True)
    g, s = (x[(x.time.dt.hour == 20) & (x.time.dt.weekday < 5)].set_index("time").close for x in (g, s))
    d = pd.concat([g.rename("gold"), s.rename("silver")], axis=1, join="inner").sort_index()
    d["ratio"] = d.gold / d.silver
    m, sd = d.ratio.rolling(60).mean().shift(1), d.ratio.rolling(60).std().shift(1)
    d["z"] = (d.ratio - m) / sd
    d["avail"] = d.index + pd.Timedelta(hours=1)
    return d.dropna()


def period_mask(idx, p):
    a, b = PERIODS[p]
    return (idx >= pd.Timestamp(a, tz="UTC")) & (idx < pd.Timestamp(b, tz="UTC"))


def test_a(d):
    out, ps = {}, {}
    lg = np.log(d.gold)
    for h in (1, 5, 20):
        fwd = lg.shift(-h) - lg
        x = pd.DataFrame({"z": d.z, "f": fwd}).dropna().iloc[::h]
        out[h] = {}
        for p in PERIODS:
            y = x[period_mask(x.index, p)]
            ic, pv = spearman(y.z, y.f)
            out[h][p] = {"n": int(len(y)), "ic": round(float(ic), 4), "p": round(float(pv), 4)}
        ps[h] = out[h]["TRAIN"]["p"]
    adj = holm(ps)
    for h in out:
        tr, p0, te = (out[h][k] for k in ("TRAIN", "P0", "TEST"))
        sg = np.sign(tr["ic"])
        out[h]["p_holm_train"] = round(adj[h], 4)
        out[h]["PASS"] = bool(adj[h] <= 0.05 and all(np.sign(x["ic"]) == sg and x["p"] <= 0.05 for x in (p0, te)))
    return out


def test_b(d):
    lab = load_lab()
    zt = d[["avail", "z"]].sort_values("avail")
    out = {}
    for u, names in (("E6_3", E6), ("ROBUST4", ROBUST4)):
        t = lab[lab.strategy.isin(names) & (lab.entry_utc >= pd.Timestamp("2010-03-01", tz="UTC"))].sort_values("entry_utc")
        t = pd.merge_asof(t, zt.rename(columns={"avail": "entry_utc"}).astype({"entry_utc": t.entry_utc.dtype}),
                          on="entry_utc", direction="backward").dropna(subset=["z"])
        t["aligned"] = t.direction * t.z
        per = {p: t[period_mask(t.entry_utc, p)] for p in PERIODS}
        tr = per["TRAIN"]
        side = "pos" if tr[tr.aligned > 0].r.mean() < tr[tr.aligned < 0].r.mean() else "neg"
        skip = (lambda x: x.aligned > 0) if side == "pos" else (lambda x: x.aligned < 0)
        res = {"skip_side_chosen_on_train": side}
        for p, x in per.items():
            sk = skip(x)
            res[p] = {"n": int(len(x)), "skipped": int(sk.sum()), "total_r": round(float(x.r.sum()), 1),
                      "skipped_total_r": round(float(x.r[sk].sum()), 1), "kept_mean_r": round(float(x.r[~sk].mean()), 4),
                      "skipped_mean_r": round(float(x.r[sk].mean()), 4)}
        oos = pd.concat([per["P0"], per["TEST"]])
        sk = skip(oos)
        pw = float(welch_greater(oos.r[~sk], oos.r[sk]))
        res["welch_p_kept_gt_skipped_P0_TEST"] = round(pw, 4)
        res["PASS"] = bool(res["P0"]["skipped_total_r"] < 0 and res["TEST"]["skipped_total_r"] < 0 and pw <= 0.05)
        out[u] = res
    return out


def main():
    d = samples()
    res = {"prereg_sha256": (OUT / "PREREGISTRATION.sha256").read_text().split()[0], "samples": int(len(d)),
           "first": str(d.index.min()), "last": str(d.index.max()), "test_a": test_a(d), "test_b": test_b(d)}
    (OUT / "ratio_results.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
