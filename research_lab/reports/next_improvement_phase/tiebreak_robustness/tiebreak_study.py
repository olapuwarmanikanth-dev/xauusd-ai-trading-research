"""Tie-break robustness of ROBUST4 - see PREREGISTRATION.md (sha256 22c50b37...0a05, written before this ran).
Research only. Usage: python tiebreak_study.py  -> results.json"""
import hashlib
import importlib.util
import itertools
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
NEXT = HERE.parents[2]
sys.path.insert(0, str(NEXT))
from xr.config import load                          # noqa: E402
from xr.portfolio_account import simulate           # noqa: E402

PREREG_SHA = "22c50b37c96644709d95c449a3e6eb1a68e7540619cb3df24bee3020e8fb0a05"
assert hashlib.sha256((HERE / "PREREGISTRATION.md").read_bytes()).hexdigest() == PREREG_SHA


def _mod(name, p):
    s = importlib.util.spec_from_file_location(name, p)
    m = importlib.util.module_from_spec(s)
    sys.modules[name] = m
    s.loader.exec_module(m)
    return m


cap_lab = _mod("cap_lab_tb", NEXT / "reports/next_improvement_phase/reliability_lab/lab_capital.py")
ROBUST4 = list(cap_lab.ep.ROBUST4)


def run(f, cap, lim, prio):
    sig, s, closed = simulate(f, cap, lim, "ONE", "NONE", priority=prio)
    return {"net": round(float(s["net"]), 2), "max_dd": round(float(s["max_dd_pct"]), 2),
            "latch": s.get("dd_latch_utc") is not None, "taken": int(s["taken"])}


def summarise(rows, ref_net):
    net = np.array([r["net"] for r in rows])
    return {"runs": len(rows), "latch_share": round(float(np.mean([r["latch"] for r in rows])), 3),
            "net_pos_share": round(float((net > 0).mean()), 3),
            "net_p5_p25_p50_p75_p95": [round(float(np.percentile(net, q)), 0) for q in (5, 25, 50, 75, 95)],
            "net_min_max": [round(float(net.min()), 0), round(float(net.max()), 0)],
            "max_dd_p50_p95": [round(float(np.percentile([r["max_dd"] for r in rows], q)), 2) for q in (50, 95)],
            "prereg_order_net_percentile": round(float((net < ref_net).mean() * 100), 1)}


def verdict(s):
    lo, hi = 25.0, 75.0
    return s["latch_share"] <= 0.10 and s["net_pos_share"] >= 0.90 and lo <= s["prereg_order_net_percentile"] <= hi


def main():
    t0 = time.time()
    f_all = cap_lab.trades()
    f_all = f_all[(f_all.entry_utc >= cap_lab.ep.P1[0]) & (f_all.entry_utc < cap_lab.ep.P2[1])].reset_index(drop=True)
    lim = dict(load().raw["risk"])
    ent = pd.to_datetime(f_all.entry_utc, utc=True)
    grp = ent.map(ent.value_counts())
    ties = {"signals": int(len(f_all)), "tied_signals": int((grp > 1).sum()),
            "tied_timestamps": int((ent.value_counts() > 1).sum()),
            "pairs": {f"{a}+{b}": int(n) for (a, b), n in pd.Series(
                [tuple(sorted(g.strategy)) [:2] for _, g in f_all[grp > 1].groupby(ent[grp > 1])]).value_counts()
                .head(8).items()}}
    out = {"prereg_sha": PREREG_SHA, "ties": ties, "costs": "spread+slippage in pnl_usd, swap_001, commission 0",
           "scenarios": {}}
    rng = np.random.default_rng(20261210)
    for swap in (True, False):
        f = f_all if swap else f_all.drop(columns=["swap_001"])
        for name, cap in (("B_10000", 10000.0), ("A_2500", 2500.0)):
            ref = run(f, cap, lim, ROBUST4)
            perms = [{**run(f, cap, lim, list(p)), "order": list(p)} for p in itertools.permutations(ROBUST4)]
            rnd = []
            tied = (grp > 1).to_numpy()
            for _ in range(300):
                g = f.copy()
                jit = np.where(tied, rng.integers(0, 1000, len(g)), 0)
                g["entry_utc"] = pd.to_datetime(g.entry_utc, utc=True) + pd.to_timedelta(jit, unit="ns")
                rnd.append(run(g, cap, lim, []))       # no priority: the jitter alone decides each tie
            sp, sr = summarise(perms, ref["net"]), summarise(rnd, ref["net"])
            key = f"{name}|{'swap' if swap else 'no_swap'}"
            out["scenarios"][key] = {"prereg_order": ref, "permutations_24": sp, "random_ties_300": sr,
                                     "perm_table": perms,
                                     "verdict": "ROBUST" if verdict(sp) and verdict(sr) else "FRAGILE"}
            print(key, ref, sp, sr, out["scenarios"][key]["verdict"], round(time.time() - t0), "s", flush=True)
    out["prereg_verdict_with_swap"] = {k: v["verdict"] for k, v in out["scenarios"].items() if k.endswith("|swap")}
    out["seconds"] = round(time.time() - t0, 1)
    (HERE / "results.json").write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
