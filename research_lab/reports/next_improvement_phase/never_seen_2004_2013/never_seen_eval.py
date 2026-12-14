"""NEVER-SEEN test 2004-07..2013-12 (research only, 2026-12-09). Nothing was fitted on these years: same fixed
parameters as the 2014-2026 lab trades. Compares each strategy, the ex-ante E6 selection (chosen with 2014-2023
evidence), and portfolios (ONE / PYRAMID_MAX3, 0.01 lot, $500) on 2004-2013 vs 2014-2026.
Usage: python never_seen_eval.py"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "reports" / "next_improvement_phase" / "training" / "multi_position"))
from multi_position_study import run   # noqa: E402

E6 = ["ema_stack_pullback H4", "ema_pullback H4", "atr_breakout H4"]


def load_old():
    rows = []
    for f in sorted((ROOT / "data" / "processed" / "never_seen_2004_2013").glob("trades_*.parquet")):
        t = pd.read_parquet(f)
        name = f.stem.replace("trades_", "")
        fam, tf = name.rsplit("_", 1)
        t["strategy"] = f"{fam} {tf}"
        rows.append(t)
    t = pd.concat(rows, ignore_index=True)
    t["entry_utc"] = pd.to_datetime(t.entry_utc, utc=True)
    t["exit_utc"] = pd.to_datetime(t.exit_utc, utc=True)
    t["year"] = t.entry_utc.dt.year
    t["split"] = "never_seen"
    t["side"] = np.where(t.direction > 0, "BUY", "SELL")
    return t


def stat(t):
    r = t.r.to_numpy(float)
    if not len(r):
        return {"n": 0}
    g, l = r[r > 0].sum(), -r[r < 0].sum()
    yr = t.groupby("year").r.sum()
    return {"n": int(len(r)), "exp_r": round(float(r.mean()), 3), "pf_r": round(float(g / l), 3) if l else None,
            "t": round(float(r.mean() / (r.std(ddof=1) / np.sqrt(len(r)))), 2) if len(r) > 2 else None,
            "years_pos": f"{int((yr > 0).sum())}/{len(yr)}", "net_usd_0.01": round(float(t.pnl_usd.sum()), 2)}


def main():
    old = load_old()
    new = pd.read_csv(ROOT / "reports/next_improvement_phase/strategy_validation/lab_trades_with_asof_regime.csv")
    for c in ("entry_utc", "exit_utc"):
        new[c] = pd.to_datetime(new[c], utc=True, format="mixed")
    res = {"per_strategy": {}, "portfolio": {}}
    for s in sorted(set(old.strategy) | set(new.strategy)):
        res["per_strategy"][s] = {"2004_2013": stat(old[old.strategy == s]), "2014_2026": stat(new[new.strategy == s]),
                                  "train_2014_2021": stat(new[(new.strategy == s) & (new.split == "train")])}
    for uni, sel in (("ALL20", None), ("E6_3", E6)):
        o = old if sel is None else old[old.strategy.isin(sel)]
        n = new if sel is None else new[new.strategy.isin(sel)]
        res["portfolio"][uni] = {"r_all_trades_2004_2013": stat(o), "r_all_trades_2014_2026": stat(n)}
        for v in ("ONE", "PYRAMID_MAX3", "MAX3_ANY"):
            r_old, _ = run(o.copy(), v, None)
            res["portfolio"][uni][f"{v}_2004_2013"] = {k: r_old[k] for k in ("trades", "final", "pf", "win%", "closed_max_dd%",
                                                                              "min_closed_equity", "max_open_positions",
                                                                              "worst_day", "years_positive")}
    (OUT / "never_seen_results.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    ps = pd.DataFrame({s: {"n_old": v["2004_2013"].get("n"), "expR_old": v["2004_2013"].get("exp_r"),
                           "PF_old": v["2004_2013"].get("pf_r"), "t_old": v["2004_2013"].get("t"),
                           "yrs+_old": v["2004_2013"].get("years_pos"), "expR_train": v["train_2014_2021"].get("exp_r"),
                           "expR_14_26": v["2014_2026"].get("exp_r")} for s, v in res["per_strategy"].items()}).T
    ps.to_csv(OUT / "per_strategy_2004_2013.csv")
    print(ps.sort_values("expR_old", ascending=False).to_string())
    print(json.dumps(res["portfolio"], indent=1))


if __name__ == "__main__":
    main()
