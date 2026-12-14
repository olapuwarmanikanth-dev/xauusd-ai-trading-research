"""Skill 5 - volatility-aware risk (research only, 2026-12-09). Rule picked MECHANICALLY on TRAIN 2014-21 only: the as-of
vol bucket with the lowest train exp R (pooled 20 strategies) = "high" (0.049 vs low 0.133 / mid 0.104) -> candidate
rule V_SKIP_HIGH: no new entry when the as-of vol label is "high". (Disclosure: the pooled per-split means were printed
once before this script ran; the choice above uses train only.) 0.01 is the minimum lot, so "half size" is impossible.
PASS iff for E6_3 (ONE position, 0.01, $500, 2014-26 path): net $ over validation+oos+forward >= baseline AND max closed
DD over 2022-26 lower than baseline. ALL20 reported for information. Usage: python s5_volatility.py"""
import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd
ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "reports/next_improvement_phase/training/multi_position"))
from multi_position_study import run  # noqa: E402
E6 = ["ema_stack_pullback H4", "ema_pullback H4", "atr_breakout H4"]
lab = pd.read_csv(ROOT / "reports/next_improvement_phase/strategy_validation/lab_trades_with_asof_regime.csv")
for c in ("entry_utc", "exit_utc"):
    lab[c] = pd.to_datetime(lab[c], utc=True, format="mixed")
res = {}
for uni, t in (("E6_3", lab[lab.strategy.isin(E6)]), ("ALL20", lab)):
    res[uni] = {}
    for name, tt in (("BASE", t), ("V_SKIP_HIGH", t[t.vol != "high"])):
        r, d = run(tt.copy(), "ONE", None)
        d = d.sort_values("x")
        eq = 500 + d.pnl.cumsum(); pk = eq.cummax().clip(lower=500)
        late = d.split.isin(["validation", "oos", "forward"]).to_numpy()
        dd_late = float(((pk[late] - eq[late]) / pk[late]).max() * 100)
        res[uni][name] = {"final": r["final"], "pf": r["pf"], "maxdd%": r["closed_max_dd%"], "lowest": r["min_closed_equity"],
                          "trades": r["trades"], "by_split": r["by_split"],
                          "net_2022_26": round(sum(v for k, v in r["by_split"].items() if k != "train"), 2),
                          "maxdd_2022_26%": round(dd_late, 1),
                          "expR_by_split": tt.groupby("split").r.mean().round(3).to_dict()}
b, v = res["E6_3"]["BASE"], res["E6_3"]["V_SKIP_HIGH"]
res["PASS"] = bool(v["net_2022_26"] >= b["net_2022_26"] and v["maxdd_2022_26%"] < b["maxdd_2022_26%"])
(OUT / "s5_volatility.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
print(json.dumps(res, indent=1))
