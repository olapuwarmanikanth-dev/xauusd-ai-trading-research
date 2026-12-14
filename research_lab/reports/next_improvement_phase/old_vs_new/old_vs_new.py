"""OLD project (MyLwcProject, read-only numbers from its reports) vs NEW (NEXT lab trades) on the SAME basis as the
old reports: $500 start, 0.01 lot, one position, 2015-01-01 .. 2026-10-15, split 2015-23 (old never-seen) vs
2024-26, +$0.30 per trade cost stress. Nothing in the old project is run or changed. Usage: python old_vs_new.py"""

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "reports/next_improvement_phase/training/multi_position"))
from multi_position_study import run   # noqa: E402

OLD = Path("<HOME>/MyLwc/MyLwcProject/data/research")
UNIS = {"E6_3": ["ema_stack_pullback H4", "ema_pullback H4", "atr_breakout H4"],
        "ROBUST4": ["ema_stack_pullback H4", "simple_momentum H4", "bos_choch H4", "ichimoku H4"],
        "TRAIN_SEL": ["atr_breakout H4", "bos_choch H4", "ema_pullback H4", "ema_stack_pullback H4", "trend_rider H4"]}
A, Z = pd.Timestamp("2015-01-01", tz="UTC"), pd.Timestamp("2026-10-15 23:59", tz="UTC")


def stats(pnl, years, start=500.0):
    eq = start + pnl.cumsum()
    pk = pd.concat([pd.Series([start]), eq]).cummax().iloc[1:].to_numpy()
    g, l = pnl[pnl > 0].sum(), -pnl[pnl < 0].sum()
    yr = pnl.groupby(years.to_numpy()).sum()
    return {"trades": int(len(pnl)), "net": round(float(pnl.sum()), 2), "final": round(float(eq.iloc[-1]), 2),
            "pf": round(float(g / l), 2) if l else None, "win_pct": round(float((pnl > 0).mean() * 100), 1),
            "max_dd_pct": round(float(((pk - eq) / pk).max() * 100), 1), "lowest": round(float(eq.min()), 2),
            "years_pos": f"{int((yr > 0).sum())}/{len(yr)}"}


def main():
    lab = pd.read_csv(ROOT / "reports/next_improvement_phase/strategy_validation/lab_trades_with_asof_regime.csv")
    for c in ("entry_utc", "exit_utc"):
        lab[c] = pd.to_datetime(lab[c], utc=True, format="mixed")
    lab = lab[(lab.entry_utc >= A) & (lab.entry_utc <= Z)]
    res = {"new": {}, "old": {}}
    for u, names in UNIS.items():
        t = lab[lab.strategy.isin(names)].copy()
        _, d = run(t, "ONE", None)                      # $500, 0.01 lot, one position, margin check
        d = d.sort_values("x").reset_index(drop=True)
        pnl, yrs = d.pnl.astype(float), d.year
        r = {"full_2015_2026": stats(pnl, yrs), "old_never_seen_2015_2023": stats(pnl[yrs <= 2023], yrs[yrs <= 2023]),
             "recent_2024_2026": stats(pnl[yrs >= 2024].reset_index(drop=True), yrs[yrs >= 2024].reset_index(drop=True)),
             "stress_+0.30_full_net": round(float((pnl - 0.30).sum()), 2)}
        res["new"][u] = r
    o = json.loads((OLD / "s3_history_oos" / "results.json").read_text())
    res["old"]["source"] = "MyLwcProject/data/research/s3_history_oos/REPORT.md + scalp_mtf/REPORT.md (read-only)"
    res["old"]["S3_PRODUCTION (SMC H1)"] = {"full_2015_2026": {"trades": 559, "net": 257.98, "pf": 1.13, "max_dd_pct": 39.8},
                                            "old_never_seen_2015_2023": {"trades": 417, "net": -90.46, "pf": 0.92, "max_dd_pct": 36.0},
                                            "stress_+0.30_2015_2023_net": -215.56}
    res["old"]["S3_M5 (M15 setup, M5 entry)"] = {"full_2015_2026": {"trades": 841, "net": 548.00, "pf": 1.19, "max_dd_pct": 57.0},
                                                 "old_never_seen_2015_2023": {"trades": 646, "net": -173.93, "pf": 0.90, "max_dd_pct": 55.9},
                                                 "stress_+0.30_2015_2023_net": -367.73}
    res["old"]["SCALP A_PULLBACK (2024-26 only)"] = {"trades": 908, "net": -444.32, "pf": 0.75}
    res["old"]["SCALP B_SWEEP (2024-26 only)"] = {"trades": 439, "net": -141.48, "pf": 0.82}
    res["old"]["SCALP C_ORB (2024-26 only)"] = {"trades": 236, "net": -90.01, "pf": 0.79}
    res["old_raw_keys"] = list(o)
    (OUT / "old_vs_new_results.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps(res["new"], indent=1))


if __name__ == "__main__":
    main()
