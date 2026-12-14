"""NEXT phase - market regime validation (read-only research).

1. No look-ahead / no repainting: recompute xr.regime.classify on TRUNCATED H4 history at random cut points and compare
   the last available label with the stored label for the same bar.
2. Classification quality vs what happened next (ex-post): forward 30 H4 bars (5 trading days) move in ATR units.
3. Regime mix per year (why 2024-2025 differ, why 2026 deteriorated).
4. Independent filter evaluation on the stored lab trades of all 20 candidates (as-of regime at entry):
   none | align (trade only with the as-of H4 trend; no range, no transition) | cells (strategy x regime x side cells
   fitted on TRAIN only: n >= 30 and mean R > 0). Validation / OOS / forward are reported, never used to fit.
   Missed opportunities = filtered-out trades that would have won.
5. The $500 replay trades (baseline E1) by as-of regime.
Usage: python scripts/next_regime_study.py OUT_DIR BASELINE_TRADES_CSV"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from xr import config                                  # noqa: E402
from xr.data.store import Store                        # noqa: E402
from xr.regime import classify                         # noqa: E402
from historical_agent_replay import regime_table       # noqa: E402

CELL_MIN_N = 30


def stat(r):
    r = np.asarray(r, dtype=float)
    if not len(r):
        return {"n": 0}
    w, l = r[r > 0].sum(), -r[r < 0].sum()
    return {"n": int(len(r)), "exp_r": round(float(r.mean()), 4), "sum_r": round(float(r.sum()), 1),
            "win": round(float((r > 0).mean()), 3), "pf": round(float(w / l), 3) if l > 0 else None}


def main(out: Path, base_csv: Path):
    s = config.load()
    out.mkdir(parents=True, exist_ok=True)
    res = {}
    reg = regime_table(s)
    # 1. truncation test --------------------------------------------------------------------------------------
    h4 = Store(s.path("historical")).read("H4").reset_index(drop=True)
    rng = np.random.default_rng(7)
    cuts = sorted(rng.integers(3000, len(h4) - 1, 40))
    same_dir = same_vol = 0
    diffs = []
    for c in cuts:
        b = classify(h4.iloc[:c + 1])
        last = b.iloc[-1]
        row = reg[reg.time == last.time] if "time" in reg else reg.iloc[:0]
        if not len(row):
            continue
        row = row.iloc[0]
        same_dir += int(row.direction == last.direction)
        same_vol += int(row.vol == last.vol)
        if row.direction != last.direction or row.vol != last.vol:
            diffs.append({"time": str(last.time), "stored": [row.direction, row.vol], "truncated": [last.direction, last.vol]})
    res["1_truncation_test"] = {"cut_points": len(cuts), "direction_identical": same_dir, "vol_identical": same_vol,
                                "differences": diffs}
    # 2. classification quality ------------------------------------------------------------------------------
    r = reg.copy()
    fwd = (r.close.shift(-30) - r.close) / r.atr
    r["fwd_atr"] = fwd
    r["fwd_cls"] = np.where(fwd >= 1.0, "up", np.where(fwd <= -1.0, "down", "flat"))
    q = r.dropna(subset=["fwd_atr"])
    conf = pd.crosstab(q.cls, q.fwd_cls, normalize="index").round(3)
    res["2_quality"] = {
        "confusion_rowpct": conf.to_dict(orient="index"),
        "bull_then_down_pct": round(float(((q.cls == "bull") & (q.fwd_cls == "down")).sum() / max((q.cls == "bull").sum(), 1) * 100), 1),
        "bear_then_up_pct": round(float(((q.cls == "bear") & (q.fwd_cls == "up")).sum() / max((q.cls == "bear").sum(), 1) * 100), 1),
        "range_then_big_move_pct": round(float(((q.cls == "range") & (q.fwd_atr.abs() >= 2)).sum() / max((q.cls == "range").sum(), 1) * 100), 1),
        "unconditional_up_pct": round(float((q.fwd_cls == "up").mean() * 100), 1),
        "unconditional_down_pct": round(float((q.fwd_cls == "down").mean() * 100), 1),
        "transition_share_pct": round(float(q.transition.mean() * 100), 1),
    }
    rv = q.atr.shift(-30) / q.close.shift(-30)
    hv = q.vol == "high"
    res["2_quality"]["high_vol_next_atr_pct_vs_low"] = round(float(rv[hv].mean() / rv[q.vol == "low"].mean()), 2)
    # 3. regime mix per year ---------------------------------------------------------------------------------
    r["year"] = r.time.dt.year
    mix = r.groupby("year").agg(bull=("cls", lambda x: round((x == "bull").mean() * 100, 1)),
                                bear=("cls", lambda x: round((x == "bear").mean() * 100, 1)),
                                range=("cls", lambda x: round((x == "range").mean() * 100, 1)),
                                high_vol=("vol", lambda x: round((x == "high").mean() * 100, 1)),
                                transition=("transition", lambda x: round(x.mean() * 100, 1)),
                                median_atr_usd=("atr", lambda x: round(float(x.median()), 2)),
                                first_close=("close", "first"), last_close=("close", "last"))
    mix["gold_return_pct"] = ((mix.last_close / mix.first_close - 1) * 100).round(1)
    mix.to_csv(out / "regime_mix_by_year.csv")
    res["3_mix_by_year"] = mix.reset_index().to_dict("records")
    # 4. filter evaluation on lab trades ---------------------------------------------------------------------
    lab = pd.read_csv(ROOT / "reports/next_improvement_phase/strategy_validation/lab_trades_with_asof_regime.csv")
    lab["transition"] = lab.transition.astype(str).str.lower().eq("true")
    lab["dir"] = np.where(lab.side == "BUY", 1, -1)
    align = (~lab.transition) & (((lab.regime == "bull") & (lab.dir == 1)) | ((lab.regime == "bear") & (lab.dir == -1)))
    lab["cell"] = lab.regime.astype(str) + "/" + lab.vol.astype(str) + "/" + lab.side
    tr = lab[lab.split == "train"]
    g = tr.groupby(["strategy", "cell"]).r.agg(["count", "mean"]).reset_index()
    ok = g[(g["count"] >= CELL_MIN_N) & (g["mean"] > 0)]
    cells = {k: sorted(v.cell.tolist()) for k, v in ok.groupby("strategy")}
    (out / "regime_cells_fitted_on_train.json").write_text(json.dumps(cells, indent=1), encoding="utf-8")
    lab["cell_ok"] = [c in cells.get(st, []) for st, c in zip(lab.strategy, lab.cell)]
    ev = {}
    for sp in ("train", "validation", "oos", "forward"):
        x = lab[lab.split == sp]
        a, cmask = align[lab.split == sp], x.cell_ok
        ev[sp] = {"none": stat(x.r), "align": stat(x.r[a]), "align_removed": stat(x.r[~a]),
                  "align_missed_winners": int((x.r[~a] > 0).sum()),
                  "cells": stat(x.r[cmask]), "cells_removed": stat(x.r[~cmask]),
                  "cells_missed_winners": int((x.r[~cmask] > 0).sum())}
    res["4_filter_eval_lab_trades"] = ev
    by = lab.groupby(["split", "regime"]).r.apply(lambda v: stat(v)).unstack()
    res["4b_lab_by_regime_split"] = {f"{a}|{b}": v for (a, b), v in lab.groupby(["split", "regime"]).r.apply(
        lambda v: stat(v)).items()} if False else {
        f"{a}|{b}": stat(v.r) for (a, b), v in lab.groupby(["split", "regime"])}
    res["4c_lab_by_side_regime"] = {f"{a}|{b}": stat(v.r) for (a, b), v in lab.groupby(["side", "regime"])}
    # 5. baseline replay trades by regime --------------------------------------------------------------------
    b = pd.read_csv(base_csv)
    b["entry_utc"] = pd.to_datetime(b.entry_utc, utc=True)
    k = b.entry_utc.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy().astype("datetime64[ns]")
    i = np.searchsorted(reg.key.to_numpy(), k, "right") - 1
    b["regime"], b["vol"] = reg.cls.to_numpy()[i], reg.vol.to_numpy()[i]
    b["transition"] = reg.transition.to_numpy()[i]
    b["aligned"] = (~b.transition) & (((b.regime == "bull") & (b.side == "BUY")) | ((b.regime == "bear") & (b.side == "SELL")))
    res["5_baseline_replay_by_regime"] = {
        "by_regime": {k2: {"n": int(len(v)), "net_usd": round(v.pnl_usd.sum(), 2), "exp_r": round(v.r.mean(), 3)}
                      for k2, v in b.groupby("regime")},
        "by_regime_side": {f"{a}|{c}": {"n": int(len(v)), "net_usd": round(v.pnl_usd.sum(), 2), "exp_r": round(v.r.mean(), 3)}
                           for (a, c), v in b.groupby(["regime", "side"])},
        "aligned": {"n": int(b.aligned.sum()), "net_usd": round(b[b.aligned].pnl_usd.sum(), 2), "exp_r": round(b[b.aligned].r.mean(), 3)},
        "not_aligned": {"n": int((~b.aligned).sum()), "net_usd": round(b[~b.aligned].pnl_usd.sum(), 2),
                        "exp_r": round(b[~b.aligned].r.mean(), 3)},
        "by_year_regime_net": {f"{y}|{a}": round(v.pnl_usd.sum(), 2) for (y, a), v in b.groupby([b.entry_utc.dt.year, "regime"])}}
    b.to_csv(out / "baseline_trades_with_regime.csv", index=False)
    (out / "regime_study.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    return res


if __name__ == "__main__":
    r = main(Path(sys.argv[1]), Path(sys.argv[2]))
    print(json.dumps({k: r[k] for k in ("1_truncation_test", "2_quality")}, default=str)[:2500])
    for sp, v in r["4_filter_eval_lab_trades"].items():
        print(sp, {k: (x.get("n"), x.get("exp_r")) if isinstance(x, dict) else x for k, x in v.items()})
