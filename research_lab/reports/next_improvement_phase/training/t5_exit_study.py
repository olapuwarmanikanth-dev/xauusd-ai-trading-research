"""T5 exit-management training (READ-ONLY research on recorded trades, 2026-12-08).

Operator's example: BUY 3690.00, price reaches 3699.00, then comes back and hits the SL. Which exit rule would have
avoided such losses without destroying the winners?

For every recorded trade (same entry, same initial stop, same expiry) the M1 path is re-walked with each rule:
  ORIG        original stop / target                         (sanity check against the recorded result)
  TPk         target = entry +/- k*D  (k = 0.5 .. 2.0), never further than the original target
  BEx         once price has moved x*D in favour, stop -> entry + 0.30 $/oz (covers costs); original target
  BEx_TPk     both
  TRAILx      once +x*D, trail the stop x*D behind the best price; original target
D = |entry - initial stop|. Every rule only TIGHTENS the stop or target, so every trade exits no later than the
original exit, and the window entry -> original exit is enough. Conservative intrabar order: the stop level in force at
the start of a bar is checked first; a new best price moves the stop only from the next bar; a stop and a target in the
same bar count as the stop. Partial closes are NOT tested: 0.01 lot is the minimum and cannot be split on $500.
SELECTION ON TRAIN (2014-2021) ONLY; validation / OOS / forward are reported, never used to choose.
Limitation: exits change the time the position slot is free, so in a real replay later trades would differ.
Usage: python t5_exit_study.py EXP [EXP ...]"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
EXP = ROOT / "reports" / "next_improvement_phase" / "experiments"
OUT = Path(__file__).resolve().parent
BE_BUF = 0.30



def load_m1():
    parts = [pd.read_parquet(ROOT / "data" / "historical" / "M1" / f"year={y}", columns=["time", "high", "low", "close", "spread"])
             for y in range(2014, 2027)]
    d = pd.concat(parts, ignore_index=True)
    t = d.time.dt.tz_convert("UTC").dt.tz_localize(None).values.astype("datetime64[m]").astype(np.int64)
    return t, d.high.values, d.low.values, d.close.values, d.spread.values * 0.01


def ix(T, ts):
    return int(np.searchsorted(T, np.datetime64(ts.tz_convert("UTC").tz_localize(None), "m").astype(np.int64)))


def run_rule(h, l, c, s, buy, entry, stop0, target, be=None, trail=None):
    """walk bars; prices for a SELL are converted to the ask (bid + spread). returns (exit_px, reason)"""
    D = abs(entry - stop0)
    stop, best = stop0, entry
    for i in range(len(h)):
        if buy:
            lo, hi = l[i], h[i]
            if lo <= stop:
                return stop, ("BE" if stop > stop0 else "SL")
            if hi >= target:
                return target, "TP"
            best = max(best, hi)
            fav = best - entry
            if be is not None and fav >= be * D:
                stop = max(stop, entry + BE_BUF)
            if trail is not None and fav >= trail * D:
                stop = max(stop, best - trail * D)
        else:
            lo, hi = l[i] + s[i], h[i] + s[i]
            if hi >= stop:
                return stop, ("BE" if stop < stop0 else "SL")
            if lo <= target:
                return target, "TP"
            best = min(best, lo)
            fav = entry - best
            if be is not None and fav >= be * D:
                stop = min(stop, entry - BE_BUF)
            if trail is not None and fav >= trail * D:
                stop = min(stop, best + trail * D)
    j = len(h) - 1
    return (c[j] if buy else c[j] + s[j]), "EXPIRE"


def rules():
    r = {"ORIG": {}}
    for k in (0.5, 0.75, 1.0, 1.5, 2.0):
        r[f"TP{k}"] = {"k": k}
    for x in (0.5, 0.75, 1.0, 1.5):
        r[f"BE{x}"] = {"be": x}
        for k in (1.0, 1.5, 2.0):
            if k > x:
                r[f"BE{x}_TP{k}"] = {"be": x, "k": k}
    for x in (1.0, 1.5):
        r[f"TRAIL{x}"] = {"trail": x}
    return r


def study(name, T, H, L, C, S):
    t = pd.read_csv(EXP / name / "report" / "replay_trades.csv")
    for col in ("entry_utc", "exit_utc"):
        t[col] = pd.to_datetime(t[col], utc=True, format="mixed")
    R = rules()
    rows = []
    for r in t.itertuples():
        buy = r.side == "BUY"
        D = abs(r.entry - r.stop)
        i0, i1 = ix(T, r.entry_utc), ix(T, r.exit_utc) + 1
        if i1 <= i0 or D <= 0:
            continue
        h, l, c, s = H[i0:i1], L[i0:i1], C[i0:i1], S[i0:i1]
        mfe = (h.max() - r.entry) if buy else (r.entry - (l + s).min())
        lots = float(r.lots)

        row = {"strategy": r.strategy, "side": r.side, "split": r.split, "year": r.year, "entry": r.entry,
               "stop": r.stop, "target": r.target, "D": D, "orig_reason": r.reason, "orig_pnl": r.pnl_usd,
               "mfe_usd_per_oz": round(mfe, 2), "mfe_R": round(mfe / D, 3)}
        for nm, p in R.items():
            tgt = r.target
            if "k" in p:
                kt = r.entry + p["k"] * D if buy else r.entry - p["k"] * D
                tgt = min(tgt, kt) if buy else max(tgt, kt)
            px, why = run_rule(h, l, c, s, buy, r.entry, r.stop, tgt, p.get("be"), p.get("trail"))
            # entry slippage is already in the recorded fill; stop exits pay 0.10 $/oz stop slippage; swap is left
            # out for EVERY rule (incl. ORIG) so the rules compare like for like
            pnl = ((px - r.entry) if buy else (r.entry - px)) * 100 * lots - 0.10 * 100 * lots * (why in ("SL", "BE"))
            row[f"{nm}_pnl"], row[f"{nm}_why"] = round(pnl, 2), why
        rows.append(row)
    o = pd.DataFrame(rows)
    o.to_csv(OUT / f"t5_{name}_trades.csv", index=False)

    def stats(p):
        g, ls = p[p > 0], p[p < 0]
        pf = g.sum() / -ls.sum() if len(ls) else np.inf
        eq = 500 + p.cumsum()
        dd = float(((eq.cummax() - eq) / eq.cummax()).max() * 100)
        return {"net": round(float(p.sum()), 2), "pf": round(float(pf), 3), "win%": round(float((p > 0).mean() * 100), 1),
                "max_dd%": round(dd, 1), "exp_per_trade": round(float(p.mean()), 2)}

    tab = []
    for nm in R:
        d = {"rule": nm, **{f"all_{k}": v for k, v in stats(o[f"{nm}_pnl"]).items()}}
        for sp in ("train", "validation", "oos", "forward"):
            m = o.split == sp
            d[f"{sp}_net"] = round(float(o.loc[m, f"{nm}_pnl"].sum()), 2)
            d[f"{sp}_pf"] = stats(o.loc[m, f"{nm}_pnl"])["pf"] if m.any() else None
        d["SL_count"] = int((o[f"{nm}_why"] == "SL").sum())
        d["BE_count"] = int((o[f"{nm}_why"] == "BE").sum())
        d["TP_count"] = int((o[f"{nm}_why"] == "TP").sum())
        tab.append(d)
    tab = pd.DataFrame(tab)
    tab.to_csv(OUT / f"t5_{name}_rules.csv", index=False)
    sl = o[o.orig_reason == "SL"]
    mfe_dist = {f">= {q}R": round(float((sl.mfe_R >= q).mean() * 100), 1) for q in (0.25, 0.5, 0.75, 1.0, 1.5)}
    mfe_usd = {f">= ${q}": round(float((sl.mfe_usd_per_oz >= q).mean() * 100), 1) for q in (3, 5, 9, 15)}
    best_train = tab[tab.rule != "ORIG"].sort_values("train_net", ascending=False).iloc[0].rule
    return {"experiment": name, "trades": len(o), "orig_recorded_pnl": round(float(o.orig_pnl.sum()), 2),
            "orig_resim_pnl": round(float(o.ORIG_pnl.sum()), 2),
            "orig_reason_match_%": round(float((o.ORIG_why.replace("BE", "SL") == o.orig_reason).mean() * 100), 1),
            "SL_losers": len(sl), "SL_losers_mfe_R_reached_%": mfe_dist, "SL_losers_mfe_usd_reached_%": mfe_usd,
            "best_rule_on_train": best_train}


if __name__ == "__main__":
    T, H, L, C, S = load_m1()
    res = [study(n, T, H, L, C, S) for n in (sys.argv[1:] or ["E2_corrected_execution"])]
    (OUT / "t5_summary.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps(res, indent=1))
    for n in (sys.argv[1:] or ["E2_corrected_execution"]):
        tb = pd.read_csv(OUT / f"t5_{n}_rules.csv")
        print(f"\n== {n}")
        print(tb[["rule", "all_net", "all_pf", "all_win%", "all_max_dd%", "SL_count", "BE_count", "TP_count",
                  "train_net", "validation_net", "oos_net", "forward_net"]].to_string(index=False))
