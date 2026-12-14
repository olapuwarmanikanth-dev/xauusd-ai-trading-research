"""GRAND SWEEP analysis (pre-registration sha 83f0b8cb + Amendment 1 sha 5412eb42). RESEARCH ONLY.
Stage A Discovery 2004-14 -> Stage B Validation 2015-19 -> Stage C OOS 2020-26 -> Holm -> $10k account (ONE position,
production limits, canonical xr.portfolio_account) -> combinations with ema_stack_pullback H4.
Only timeframes whose 88 families are all generated are analysed; the verdict is FINAL only when all 7 are complete."""

import json
import math
import pathlib
import sys

import numpy as np
import pandas as pd

OUT = pathlib.Path(__file__).resolve().parent
ROOT = OUT.parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "reports/next_improvement_phase/training/t2_scalp"))
from strategies import library   # noqa: E402
from t2_scalp_study import adx, ema   # noqa: E402
from xr import config   # noqa: E402
from xr.method_discovery import holm   # noqa: E402
from xr.portfolio_account import simulate   # noqa: E402

ALL_TFS = ["D1", "H4", "H1", "M30", "M15", "M5", "M1"]
FAMS = list(library.FAMILIES)
CACHE = OUT / "trades"
PER = {"D": ("2004-01-01", "2015-01-01"), "V": ("2015-01-01", "2020-01-01"), "O": ("2020-01-01", "2027-01-01")}
TS = {k: (pd.Timestamp(a, tz="UTC"), pd.Timestamp(b, tz="UTC")) for k, (a, b) in PER.items()}


def load(tf):
    ps = sorted((ROOT / "data/historical" / tf).glob("year=*/part.parquet"))
    d = pd.concat([pd.read_parquet(p, columns=["time", "high", "low", "close"]) for p in ps], ignore_index=True)
    d["time"] = pd.to_datetime(d.time, utc=True)
    return d.sort_values("time").drop_duplicates("time").reset_index(drop=True)


def bias_table():
    """Last CLOSED H4 bar: close vs EMA50 and EMA20 vs EMA50 with ADX(14) >= 20; last closed H1 bar agrees."""
    out = []
    for tf, h in (("H4", 4), ("H1", 1)):
        d = load(tf)
        c = d.close.to_numpy()
        e20, e50 = ema(c, 20), ema(c, 50)
        b = np.where((c > e50) & (e20 > e50), 1, np.where((c < e50) & (e20 < e50), -1, 0))
        if tf == "H4":
            b = np.where(adx(d.high.to_numpy(), d.low.to_numpy(), c) >= 20, b, 0)
        out.append(pd.DataFrame({"avail": (d.time + pd.Timedelta(hours=h)).astype("datetime64[us, UTC]"),
                                 f"b_{tf}": b}).sort_values("avail"))
    t = pd.merge_asof(out[1], out[0], on="avail")   # every H1 close carries the last closed H4 bar
    t["bias"] = np.where(t.b_H4 == t.b_H1, t.b_H4, 0)
    return t[["avail", "bias"]]


def stats(r):
    r = np.asarray(r, float)
    n = len(r)
    if n < 2:
        return {"n": n, "pf": None, "mean": None, "t": None, "p": 1.0}
    g, l = r[r > 0].sum(), -r[r < 0].sum()
    sd = r.std(ddof=1)
    t = float(r.mean() / sd * math.sqrt(n)) if sd > 0 else 0.0
    p = float(0.5 * math.erfc(t / math.sqrt(2)))   # one-sided, normal approximation
    return {"n": n, "pf": round(float(g / l), 3) if l > 0 else 99.0, "mean": round(float(r.mean()), 4),
            "t": round(t, 2), "p": p}


def per(t, k):
    a, b = TS[k]
    return t[(t.entry_utc >= a) & (t.entry_utc < b)]


def yearly(cl, cap=10_000.0):
    rows, bal, peak = [], cap, cap
    for y in range(2004, 2027):
        g = cl[cl.exit_utc.dt.year == y]
        start, mdd = bal, 0.0
        for p in g.pnl:
            bal += p
            peak = max(peak, bal)
            mdd = max(mdd, (peak - bal) / peak)
        rows.append({"Year": y, "Start Balance": round(start, 2), "P/L": round(bal - start, 2),
                     "Return %": round((bal / start - 1) * 100, 2), "End Balance": round(bal, 2),
                     "Available": round(bal, 2), "Trades": len(g),
                     "Win %": round(float((g.pnl > 0).mean() * 100), 1) if len(g) else 0.0,
                     "Max DD %": round(mdd * 100, 2)})
    return pd.DataFrame(rows)


def account(t, lim, prio):
    res = {}
    for k in list(PER) + ["FULL"]:
        g = t if k == "FULL" else per(t, k)
        _, s, cl = simulate(g, 10000.0, lim, "ONE", "NONE", priority=prio)
        res[k] = {x: s.get(x) for x in ("net", "taken", "win_pct", "max_dd_pct", "dd_latch_utc")}
        if k == "FULL":
            res["_cl"] = cl
    return res


def main():
    lim = dict(config.load()["risk"])
    done = [tf for tf in ALL_TFS if all((CACHE / f"{f}_{tf}.parquet").exists() or (CACHE / f"{f}_{tf}.err").exists()
                                        for f in FAMS)]
    final = len(done) == len(ALL_TFS)
    bt = bias_table()
    rows, trades = [], {}
    for tf in done:
        for f in FAMS:
            p = CACHE / f"{f}_{tf}.parquet"
            if not p.exists():
                rows.append({"family": f, "tf": tf, "error": True})
                continue
            t = pd.read_parquet(p)
            if "r_net" not in t:   # zero-trade family
                rows.append({"family": f, "tf": tf, "raw_n": 0, "error": False, "A": False, "B": False, "C": False,
                             "D_n": 0, "D_p": 1.0})
                continue
            t = t[["entry_utc", "exit_utc", "direction", "entry", "stop", "r_net", "pnl_usd"]]
            t["entry_utc"] = pd.to_datetime(t.entry_utc, utc=True)
            t["exit_utc"] = pd.to_datetime(t.exit_utc, utc=True)
            raw_n = len(t)
            if tf != "D1" and len(t):
                t = pd.merge_asof(t.sort_values("entry_utc"), bt, left_on="entry_utc", right_on="avail")
                t = t[t.direction == t.bias].drop(columns=["avail", "bias"])
            key = f"{f}_{tf}"
            trades[key] = t
            row = {"family": f, "tf": tf, "raw_n": raw_n, "error": False}
            for k in PER:
                s = stats(per(t, k).r_net)
                row.update({f"{k}_{m}": v for m, v in s.items()})
            row["A"] = bool(row["D_n"] >= 100 and (row["D_pf"] or 0) > 1.15 and (row["D_mean"] or 0) > 0
                            and (row["D_t"] or 0) >= 2.5)
            row["B"] = bool(row["A"] and (row["V_pf"] or 0) > 1.10 and (row["V_mean"] or 0) > 0)
            row["C"] = bool(row["B"] and (row["O_pf"] or 0) > 1.10 and (row["O_mean"] or 0) > 0)
            rows.append(row)
    df = pd.DataFrame(rows)
    ok = df[~df.error]
    n_screen = len(ok)
    hp = holm({r.family + "_" + r.tf: r.D_p for r in ok.itertuples()})
    df["holm_p"] = [hp.get(f"{r.family}_{r.tf}") for r in df.itertuples()]
    df.to_csv(OUT / "screen.csv", index=False)

    surv = df[df.C.fillna(False)].sort_values("D_pf", ascending=False)
    acc, tables = {}, {}
    for r in surv.itertuples():
        k = f"{r.family}_{r.tf}"
        t = trades[k].assign(strategy=k)
        a = account(t, lim, [k])
        tables[k] = yearly(a.pop("_cl"))
        acc[k] = a
    cands = [k for k, a in acc.items() if hp[k] < 0.05 and all(a[p]["net"] > 0 for p in PER)
             and not any(a[p]["dd_latch_utc"] for p in list(PER) + ["FULL"])]

    combos = {}
    esp = "ema_stack_pullback_H4"
    if esp in trades:
        base = trades[esp].assign(strategy=esp)
        combos["ESP_alone"] = account(base, lim, [esp])
        prio_all = [esp] + list(surv.family + "_" + surv.tf)
        for k in acc:
            if k != esp:
                g = pd.concat([base, trades[k].assign(strategy=k)])
                combos[f"ESP+{k}"] = account(g, lim, [esp, k])
        if len(acc) > 1:
            g = pd.concat([base] + [trades[k].assign(strategy=k) for k in acc if k != esp])
            combos["ESP+ALL_SURVIVORS"] = account(g, lim, prio_all)
        for k, a in combos.items():
            tables[k] = yearly(a.pop("_cl"))

    (OUT / "tables").mkdir(exist_ok=True)
    for k, tb in tables.items():
        tb.to_csv(OUT / "tables" / f"{k}.csv", index=False)
    summary = {"final": final, "tfs_done": done, "n_screened": n_screen, "errors": int(df.error.sum()),
               "stage_A": int(df.A.fillna(False).sum()), "stage_B": int(df.B.fillna(False).sum()),
               "stage_C": int(df.C.fillna(False).sum()),
               "expected_lucky_A": round(n_screen * 0.05, 1),
               "survivors": surv[["family", "tf", "D_n", "D_pf", "D_t", "V_n", "V_pf", "O_n", "O_pf", "O_t",
                                  "holm_p"]].to_dict("records"),
               "account": acc, "candidates": cands, "combos": combos}
    (OUT / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
    print(json.dumps({k: v for k, v in summary.items() if k not in ("account", "combos")}, indent=1, default=str))
    for k, a in {**acc, **combos}.items():
        print(k, " | ".join(f"{p}: {a[p]['net']:.0f} dd {a[p]['max_dd_pct']} n {a[p]['taken']} latch "
                            f"{a[p]['dd_latch_utc']}" for p in list(PER) + ["FULL"]))


if __name__ == "__main__":
    main()
