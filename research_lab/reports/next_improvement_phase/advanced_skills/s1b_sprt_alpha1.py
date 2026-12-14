"""Option B (operator 2026-12-09): SPRT alpha = 1 % vs the 8-loss control rule (STREAK8) and SPRT alpha = 5 %.
PRE-REGISTERED before running. Costs: lab trade R already includes spread / slippage / swap.
Evidence 1 - real streams, two setups (baseline never overlaps the monitored trades):
  S1  baseline 2004-07..2013-12 (never-seen lab) -> monitor 2014-01..2026-12
  S2  baseline train 2014-21 (params fitted there) -> monitor 2022-01..2026-12 (never used for fitting or selection)
  metrics: kept R, quarantines, FALSE quarantines (skipped trades mean R > 0), correct stops (skipped mean R <= 0).
Evidence 2 - synthetic power, built from each tradeable strategy's real R (bootstrap, 500 paths):
  INTACT   300 trades resampled from the monitored real trades           -> false-quarantine rate
  DECAY    100 intact trades, then 200 trades shifted to mean R = 0       -> detection rate, median delay (trades)
PASS for "SPRT alpha 1 % replaces STREAK8 as the decay rule in research/forward": averaged over tradeable strategies
  false-quarantine rate <= 10 %  AND  detection rate within 200 decayed trades >= 50 %
  AND (false + missed) lower than STREAK8's.
Usage: python s1b_sprt_alpha1.py"""
import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd
ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "reports/next_improvement_phase/never_seen_2004_2013"))
from agents.statistical_health import SPRT, baseline, streak_rule  # noqa: E402
from never_seen_eval import load_old                               # noqa: E402

old = load_old()
new = pd.read_csv(ROOT / "reports/next_improvement_phase/strategy_validation/lab_trades_with_asof_regime.csv")
new["entry_utc"] = pd.to_datetime(new.entry_utc, utc=True, format="mixed")
new = new.sort_values("entry_utc")
RULES = {"STREAK8": None, "SPRT_a5": 0.05, "SPRT_a1": 0.01}


def stop_index(rule, rs, b):
    if rule == "STREAK8":
        return streak_rule(rs)
    t = SPRT(b["mu0"], b["sigma"], alpha=RULES[rule])
    return t.run(rs)[1] if t.testable else None


real = {}
for setup in ("S1", "S2"):
    rows = []
    for s in sorted(set(new.strategy)):
        if setup == "S1":
            base_r, mon = old[old.strategy == s].r.to_numpy(float), new[new.strategy == s].r.to_numpy(float)
        else:
            g = new[new.strategy == s]
            base_r, mon = g[g.split == "train"].r.to_numpy(float), g[g.split != "train"].r.to_numpy(float)
        if len(base_r) < 30 or len(mon) < 10:
            continue
        b = baseline(base_r)
        if b["mu0"] < 0.05:
            continue
        rec = {"strategy": s, "mu0": round(b["mu0"], 3), "n_mon": len(mon), "R_mon": round(float(mon.sum()), 1)}
        for rule in RULES:
            k = stop_index(rule, mon, b)
            kk = len(mon) if k is None else k + 1
            rec[rule] = {"kept_R": round(float(mon[:kk].sum()), 1), "stopped": k is not None,
                         "skipped_meanR": round(float(mon[kk:].mean()), 3) if kk < len(mon) else None}
        rows.append(rec)
    agg = {}
    for rule in RULES:
        st = [r[rule] for r in rows]
        agg[rule] = {"kept_R": round(sum(x["kept_R"] for x in st), 1), "stopped": sum(x["stopped"] for x in st),
                     "false": sum(1 for x in st if x["stopped"] and (x["skipped_meanR"] or 0) > 0),
                     "correct": sum(1 for x in st if x["stopped"] and (x["skipped_meanR"] or 0) <= 0)}
    real[setup] = {"strategies": len(rows), "no_rule_R": round(sum(r["R_mon"] for r in rows), 1), "by_rule": agg,
                   "detail": rows}

rng = np.random.default_rng(20261209)
syn = {rule: {"false": [], "detect": [], "delay": []} for rule in RULES}
for s in sorted(set(new.strategy)):
    base_r = old[old.strategy == s].r.to_numpy(float)
    mon = new[new.strategy == s].r.to_numpy(float)
    if len(base_r) < 30:
        continue
    b = baseline(base_r)
    if b["mu0"] < 0.05 or mon.mean() <= 0.05:
        continue
    for _ in range(500):
        intact = rng.choice(mon, 300)
        dec = np.r_[rng.choice(mon, 100), rng.choice(mon, 200) - mon.mean()]
        for rule in RULES:
            syn[rule]["false"].append(stop_index(rule, intact, b) is not None)
            k = stop_index(rule, dec, b)
            hit = k is not None and k >= 100
            early = k is not None and k < 100
            syn[rule]["detect"].append(hit)
            if hit:
                syn[rule]["delay"].append(k - 100)
            if early:            # stopped while still intact: also a false quarantine on this path
                syn[rule]["false"].append(True)
synth = {rule: {"false_rate": round(float(np.mean(v["false"])), 3), "detect_rate": round(float(np.mean(v["detect"])), 3),
                "median_delay_trades": float(np.median(v["delay"])) if v["delay"] else None} for rule, v in syn.items()}
cost = {r: synth[r]["false_rate"] + (1 - synth[r]["detect_rate"]) for r in RULES}
res = {"real": real, "synthetic": synth, "false_plus_missed": {k: round(v, 3) for k, v in cost.items()},
       "PASS_SPRT_a1": bool(synth["SPRT_a1"]["false_rate"] <= 0.10 and synth["SPRT_a1"]["detect_rate"] >= 0.50
                            and cost["SPRT_a1"] < cost["STREAK8"])}
(OUT / "s1b_sprt_alpha1.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
for setup in real:
    print(setup, real[setup]["strategies"], "strategies, no-rule R", real[setup]["no_rule_R"], json.dumps(real[setup]["by_rule"]))
print("synthetic", json.dumps(synth)); print("false+missed", res["false_plus_missed"], "PASS", res["PASS_SPRT_a1"])
