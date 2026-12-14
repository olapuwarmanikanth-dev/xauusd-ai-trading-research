"""Cycle 1 diagnosis CORRECTION (2026-12-09, after the first full run; disclosed in the report).
Bug 1: data_ok was set from M1 holes DURING the trade (look-ahead, and short no-tick holes are normal in broker M1
history) -> 50.6 % of losses were wrongly called STALE_OR_GAPPED_DATA. Fix: data state at entry is NOT ASSESSED on
lab trades (no per-trade G1 record exists); in-trade holes are reported only as information.
Bug 2 (rule tightened, disclosed deviation from PREREGISTRATION): a VALID warning sign lowers expectancy but may
still be positive. A loss is called AVOIDABLE only for an "avoidance-grade" sign = valid AND flagged mean R <= 0 in
VALIDATION+OOS and in NEVER-SEEN. Valid-but-positive signs are "caution" signs (sizing / research only).
Counterfactuals, hypotheses and parity are unchanged (they never used these fields)."""
import json, sys
from pathlib import Path
import pandas as pd
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from xr.failure_intel import diagnose  # noqa: E402
OUT = Path(__file__).parent
res = json.loads((OUT / "cycle1_result.json").read_text())
T = pd.read_csv(OUT / "cycle1_trades.csv")
grade = {k for k, v in res["validity"].items() if v["valid"] and (v["val_oos"]["mean_flag"] or 0) <= 0
         and (v["never_seen"]["mean_flag"] or 0) <= 0}
caution = sorted(k for k, v in res["validity"].items() if v["valid"] and k not in grade)
nn = lambda x: None if pd.isna(x) else x
rows = []
for r in T.itertuples():
    d = diagnose({"strategy": r.strategy, "side": r.side, "entry": r.entry, "stop": r.stop, "target": nn(r.target),
                  "r": r.r, "reason": r.reason, "regime_dir": nn(r.regime_dir), "vol": nn(r.vol),
                  "vol_change": nn(r.vol_change), "abnormal": nn(r.abnormal), "cost_r": nn(r.cost_r), "data_ok": None,
                  "mfe_r": r.mfe_r, "mae_r": r.mae_r, "minutes": r.minutes, "target_r": nn(r.target_r),
                  "stop_then_target": bool(r.stop_then_target), "gap_through_stop": bool(r.gap_through_stop),
                  "regime_dir_exit": nn(r.regime_dir_exit), "vol_ratio_in_trade": nn(r.vol_ratio_in_trade),
                  "news_in_trade": None if pd.isna(r.news_in_trade) else bool(r.news_in_trade)}, grade, r.tag)
    rows.append({"tag": r.tag, "period": r.period, "outcome": d.outcome, "quality": d.decision_quality,
                 "codes": "|".join(f.code for f in d.factors), "normal_variance": d.rca["6_normal_variance"],
                 "avoidable_ex_ante": d.rca["7_avoidable_with_entry_information"]})
D = pd.DataFrame(rows)
loss = D[D.outcome == "LOSS"]
codes = loss.codes.str.split("|").explode()
by_p = {p: {"losses": int(len(g)), "normal_variance": round(float(g.normal_variance.mean()), 3),
            "top": (g.codes.str.split("|").explode().value_counts() / len(g)).round(3).head(6).to_dict()}
        for p, g in loss.groupby("period")}
res["diagnosis_v1_buggy"] = res.pop("diagnosis")
res["diagnosis"] = {"trades": int(len(D)), "losses": int(len(loss)),
                    "avoidance_grade_signs": sorted(grade), "caution_signs": caution,
                    "factor_share_of_losses": (codes.value_counts() / len(loss)).round(3).to_dict(),
                    "factors_per_loss_mean": round(float(loss.codes.str.count(r"\|").add(1).mean()), 2),
                    "decision_quality": D.quality.value_counts().to_dict(),
                    "normal_variance_share_of_losses": round(float(loss.normal_variance.mean()), 3),
                    "avoidable_ex_ante_share_of_losses": round(float(loss.avoidable_ex_ante.mean()), 3),
                    "in_trade_m1_holes_info_only": int((T.bars_missing > 0).sum()),
                    "gap_through_stop_trades": int(T.gap_through_stop.sum()), "by_period": by_p,
                    "correction": "see cycle1_rediagnose.py docstring"}
(OUT / "cycle1_result.json").write_text(json.dumps(res, indent=1, default=str))
D.to_csv(OUT / "cycle1_diagnoses.csv", index=False)
print(json.dumps(res["diagnosis"], indent=1))
