"""NEXT phase - strategy re-evaluation on the stored fixed-parameter lab trades (read-only; nothing is re-fitted).

For every production candidate: per-year, per-regime (as-of), BUY / SELL, per-split expectancy / PF / max DD,
Monte Carlo (bootstrap of trade order and sampling), top-10 dependency, spread / slippage stress, the stored DSR / PBO /
walk-forward / parameter-stability results, and an EX-ANTE selection rule that uses TRAIN + VALIDATION only
(the OOS and forward periods are never used to select - they are only reported).

Usage: python scripts/next_strategy_validation.py OUT_DIR"""

import json
import math
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from xr import config                                       # noqa: E402
from historical_agent_replay import regime_table             # noqa: E402

FOCUS = ["trendline_break H4", "simple_momentum H4", "bos_choch H4", "asian_range_breakout H4", "awesome_macd H4",
         "rsi_reversion H4"]
SEL = {"min_trades": 100, "t_min": 2.80, "min_pf": 1.2, "max_top10_share": 0.5}   # t 2.80 = Bonferroni 0.05 / 20


def tstat(r):
    return float(r.mean() / (r.std(ddof=1) / math.sqrt(len(r)))) if len(r) > 2 and r.std(ddof=1) > 0 else 0.0


def mdd(r):
    eq = np.r_[0.0, np.cumsum(r)]
    return float((np.maximum.accumulate(eq) - eq).max())


def m(r):
    r = np.asarray(r, dtype=float)
    if not len(r):
        return {"n": 0}
    w, l = r[r > 0].sum(), -r[r < 0].sum()
    return {"n": int(len(r)), "exp_r": round(float(r.mean()), 4), "sum_r": round(float(r.sum()), 2),
            "win": round(float((r > 0).mean()), 3), "pf": round(float(w / l), 3) if l > 0 else None,
            "t": round(tstat(r), 2), "max_dd_r": round(mdd(r), 2)}


def split_of(t, sp):
    for k in ("train", "validation", "oos", "forward"):
        a, b = sp[k]
        if a <= t < b:
            return k
    return "pre"


def main(out: Path):
    s = config.load()
    out.mkdir(parents=True, exist_ok=True)
    sp = {k: (pd.Timestamp(a, tz="UTC"), pd.Timestamp(b, tz="UTC")) for k, (a, b) in s.splits.items()}
    cands = json.loads((ROOT / "reports/next_improvement_phase/experiments/E2_corrected_execution/run/"
                        "candidates_snapshot.json").read_text())
    proof = json.loads((ROOT / "knowledge/edge_proof.json").read_text(encoding="utf-8"))
    pr = {x["strategy"]: x for x in proof["results"]}
    db = sqlite3.connect(f"file:{ROOT / 'database/research.sqlite3'}?mode=ro", uri=True)
    wf = {}
    for fam, tf, w, mj in db.execute("SELECT family, tf, window, metrics_json FROM walkforward_runs"):
        wf.setdefault(f"{fam} {tf}", []).append((w, json.loads(mj)))
    reg = regime_table(s)
    rk = reg.key.to_numpy()
    lab = ROOT / "data/processed/regime_lab"
    rng = np.random.default_rng(2026)
    rows, trades_all = [], []
    for c in cands:
        name = f"{c['family']} {c['tf']}"
        t = pd.read_parquet(lab / f"trades_{c['family']}_{c['tf']}.parquet")
        t["entry_utc"] = pd.to_datetime(t.entry_utc, utc=True)
        t["exit_utc"] = pd.to_datetime(t.exit_utc, utc=True)
        t = t.sort_values("entry_utc").reset_index(drop=True)
        t["split"] = [split_of(x, sp) for x in t.entry_utc]
        t["year"] = t.entry_utc.dt.year
        t["side"] = np.where(t.direction > 0, "BUY", "SELL")
        k = t.entry_utc.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy().astype("datetime64[ns]")
        i = np.searchsorted(rk, k, "right") - 1                          # regime AVAILABLE at entry (as-of)
        ok = i >= 0
        t["regime"] = np.where(ok, reg.cls.to_numpy()[np.clip(i, 0, None)], None)
        t["vol"] = np.where(ok, reg.vol.to_numpy()[np.clip(i, 0, None)], None)
        t["transition"] = np.where(ok, reg.transition.to_numpy()[np.clip(i, 0, None)], False)
        risk = (t.entry - t.stop).abs()
        t["r_stress"] = t.r - 0.40 / risk.where(risk > 0)                # spread x2 + slippage x2 extra ($0.40)
        t["strategy"] = name
        trades_all.append(t)
        r = t.r.to_numpy(dtype=float)
        tv = t[t.split.isin(["train", "validation"])]
        rtv = tv.r.to_numpy(dtype=float)
        top = np.sort(rtv)[::-1][:10].sum()
        top_share = float(top / rtv.sum()) if rtv.sum() > 0 else None
        # Monte Carlo on train+validation: bootstrap trade samples (with replacement) -> P(sum R <= 0), DD p95
        boots = rng.choice(rtv, size=(2000, len(rtv)), replace=True) if len(rtv) else np.zeros((1, 1))
        sums = boots.sum(1)
        dds = np.array([mdd(b) for b in boots[:500]])
        sel_checks = {
            "min_trades_train_val": len(rtv) >= SEL["min_trades"],
            "t_train_val_bonferroni": tstat(rtv) >= SEL["t_min"] if len(rtv) > 2 else False,
            "pf_train": (m(t[t.split == "train"].r)["pf"] or 0) >= SEL["min_pf"],
            "pf_validation": (m(t[t.split == "validation"].r)["pf"] or 0) >= SEL["min_pf"],
            "cost_stress_train_val": float(np.nanmean(tv.r_stress)) > 0 if len(tv) else False,
            "both_halves_positive": bool(len(rtv) > 4 and rtv[:len(rtv) // 2].mean() > 0 and rtv[len(rtv) // 2:].mean() > 0),
            "top10_share_below_50pct": top_share is not None and top_share < SEL["max_top10_share"],
            "monte_carlo_p_loss_below_5pct": float((sums <= 0).mean()) < 0.05,
        }
        p = pr.get(name, {})
        wfl = sorted(wf.get(name, []))
        row = {"strategy": name, "params": c["params"], "all": m(r),
               **{f"split_{k}": m(t[t.split == k].r) for k in ("train", "validation", "oos", "forward")},
               "buy": m(t[t.side == "BUY"].r), "sell": m(t[t.side == "SELL"].r),
               "years": {int(y): m(g.r)["sum_r"] for y, g in t.groupby("year")},
               "regimes": {f"{a}/{b}": m(g.r) for (a, b), g in t.groupby(["regime", "vol"])},
               "transition": m(t[t.transition.astype(bool)].r), "stress_exp_r": round(float(np.nanmean(t.r_stress)), 4),
               "top10_share_train_val": None if top_share is None else round(top_share, 3),
               "mc_train_val": {"p_sum_r_le_0": round(float((sums <= 0).mean()), 4),
                                "p5_sum_r": round(float(np.percentile(sums, 5)), 2),
                                "p95_max_dd_r": round(float(np.percentile(dds, 95)), 2)},
               "stored_proof": {"passed": p.get("passed"), "stopped_at": p.get("stopped_at"),
                                "dsr": (p.get("detail", {}).get("deflated_sharpe") or {}).get("dsr"),
                                "checks": p.get("checks")},
               "walk_forward": [{"window": w, **{x: y for x, y in mm.items() if x in ("trades", "exp_r", "sum_r", "flat")}}
                                for w, mm in wfl],
               "ex_ante_selection_checks": sel_checks, "ex_ante_selected": all(sel_checks.values()),
               "proven": name in proof.get("proven", []), "focus": name in FOCUS}
        rows.append(row)
    allt = pd.concat(trades_all, ignore_index=True)
    allt.to_csv(out / "lab_trades_with_asof_regime.csv", index=False)
    (out / "strategy_validation.json").write_text(json.dumps({"selection_rule": SEL, "pbo": proof.get("pbo"),
                                                               "n_trials": proof.get("n_trials"), "rows": rows},
                                                              indent=1, default=str), encoding="utf-8")
    flat = []
    for r in rows:
        flat.append({"strategy": r["strategy"], "n": r["all"]["n"], "exp_r": r["all"]["exp_r"], "pf": r["all"]["pf"],
                     **{f"{k}_exp_r": r[f"split_{k}"].get("exp_r") for k in ("train", "validation", "oos", "forward")},
                     **{f"{k}_n": r[f"split_{k}"].get("n") for k in ("train", "validation", "oos", "forward")},
                     "buy_exp_r": r["buy"].get("exp_r"), "sell_exp_r": r["sell"].get("exp_r"),
                     "max_dd_r": r["all"]["max_dd_r"], "stress_exp_r": r["stress_exp_r"],
                     "top10_share_tv": r["top10_share_train_val"], "mc_p_loss_tv": r["mc_train_val"]["p_sum_r_le_0"],
                     "dsr": r["stored_proof"]["dsr"], "proof_passed": r["stored_proof"]["passed"],
                     "ex_ante_selected": r["ex_ante_selected"],
                     "failed_selection": ";".join(k for k, v in r["ex_ante_selection_checks"].items() if not v)})
    pd.DataFrame(flat).to_csv(out / "strategy_validation_summary.csv", index=False)
    return rows


if __name__ == "__main__":
    rows = main(Path(sys.argv[1]))
    for r in rows:
        print(f"{r['strategy']:26} n={r['all']['n']:4} tv_t={r['split_train']['t'] if r['split_train']['n'] else '-'}"
              f" sel={r['ex_ante_selected']} fail={[k for k, v in r['ex_ante_selection_checks'].items() if not v]}")
