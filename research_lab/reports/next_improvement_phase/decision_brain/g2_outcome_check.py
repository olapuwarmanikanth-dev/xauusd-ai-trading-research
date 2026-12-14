"""G2 OUTCOME CHECK (after the parity run). For each engine BUY/SELL in 2024-07..2026-11 (OOS + forward: the engine's
calibration uses train+validation only), find the lab trade of the chosen E6 strategy entered at that bar and compare
the realised R of trades G2 KEPT vs G2 REJECTED. Pre-stated: G2 is useful only if rejected mean R < kept mean R and the
rejected group's mean R is <= 0. Not adopted for production by this check alone."""
import json, sys
from pathlib import Path
import pandas as pd
D = Path(__file__).parent
ROOT = D.parents[2]
rows = []
for l in open(D / "parity_journal.jsonl"):
    r = json.loads(l)["record"]
    if r["old"] != "WAIT":
        rows.append({"ts": pd.Timestamp(r["ts"]), "side": 1 if r["old"] == "BUY" else -1, "kept": r["gated"] != "WAIT",
                     "net_r": (r["gates"].get("G2") or {}).get("net_r")})
d = pd.DataFrame(rows)
lab = pd.read_csv(ROOT / "reports/next_improvement_phase/strategy_validation/lab_trades_with_asof_regime.csv")
lab = lab[lab.strategy.isin(["ema_stack_pullback H4", "ema_pullback H4", "atr_breakout H4"])].copy()
lab["entry_utc"] = pd.to_datetime(lab.entry_utc, utc=True)
d = d.sort_values("ts")
lab = lab.sort_values("entry_utc")
m = pd.merge_asof(d, lab[["entry_utc", "direction", "r", "strategy"]], left_on="ts", right_on="entry_utc",
                  direction="nearest", tolerance=pd.Timedelta(minutes=15))
m = m[m.r.notna() & (m.direction == m.side)]
g = m.groupby("kept").r.agg(["size", "mean", "sum"]).round(3)
res = {"engine_trades": int(len(d)), "matched": int(len(m)), "by_kept": g.reset_index().to_dict("records")}
res["useful"] = bool(len(g) == 2 and g.loc[False, "mean"] < g.loc[True, "mean"] and g.loc[False, "mean"] <= 0)
(D / "g2_outcome_result.json").write_text(json.dumps(res, indent=1))
print(json.dumps(res, indent=1))
