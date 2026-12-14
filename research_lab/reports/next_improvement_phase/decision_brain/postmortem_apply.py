"""Apply xr.decision_gates.classify_trade to the s3 E6 trades (2014-26, lab engine). Journal evidence only.
regime_exit_dir is not stored in the lab file -> REGIME_CHANGE cannot be labelled here (reported as a gap).
Execution slippage is not stored either (no real fills exist) -> EXECUTION_FAILURE cannot occur here."""
import json, sys
from pathlib import Path
import pandas as pd
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from xr.decision_gates import classify_trade  # noqa: E402
OUT = Path(__file__).parent
t = pd.read_csv(ROOT / "reports/next_improvement_phase/advanced_skills/s3_post_mortem_trades.csv")
dmap = {"bull": 1, "bear": -1}
t["label"] = [classify_trade({"r": r.r, "side": int(r.direction), "regime_entry_dir": dmap.get(r.regime, 0),
                              "mfe_r": r.mfe_r, "minutes": r.hold_h * 60})["label"] for r in t.itertuples()]
g = t.groupby(["period", "label"]).agg(n=("r", "size"), sum_r=("r", "sum")).round(2).reset_index()
g.to_csv(OUT / "postmortem_labels_by_period.csv", index=False)
tot = t.groupby("label").agg(n=("r", "size"), mean_r=("r", "mean"), sum_r=("r", "sum")).round(3)
by_strat = pd.crosstab(t.strategy, t.label)
res = {"n": int(len(t)), "overall": tot.reset_index().to_dict("records"),
       "by_strategy": by_strat.to_dict("index")}
(OUT / "postmortem_result.json").write_text(json.dumps(res, indent=1, default=str))
print(tot); print(by_strat); print(g.pivot(index="period", columns="label", values="n"))
