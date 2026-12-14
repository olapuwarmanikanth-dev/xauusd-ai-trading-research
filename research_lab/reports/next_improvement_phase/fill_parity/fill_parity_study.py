"""Entry-fill convention gap: paper engine vs backtest/reference (research only, 2026-12-10).
paper  = close of the last completed M1 bar at decision time (bar stamped fill_time - 2 min)
live~  = open of the M1 bar in which a real order sent at decision + 5 s would arrive (fill_time - 1 min)
ref    = open of the first M1 bar strictly after the decision (the engine convention; = lab entry_utc)
delta = (ref - paper) x side, in USD per 0.01 lot (1 USD move = 1 USD). delta > 0 -> the paper fill is BETTER than the
backtest fill (paper optimistic vs the evidence base). Spread / slippage are applied identically by both and cancel."""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd
NEXT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(NEXT))
from xr.data.store import Store
lab = pd.read_csv(NEXT / "reports/next_improvement_phase/strategy_validation/lab_trades_with_asof_regime.csv")
lab["entry_utc"] = pd.to_datetime(lab.entry_utc, utc=True)
m1 = pd.concat([Store(NEXT / "data/historical").read("M1", f"{y}-01-01", f"{y+1}-01-01") for y in range(2004, 2027)])
m1 = m1.set_index(pd.to_datetime(m1.time, utc=True))[["open", "close"]]
m1 = m1[~m1.index.duplicated()]
side = np.where(lab.direction > 0, 1, -1)
t = lab.entry_utc.dt.floor("min")
ref = m1.open.reindex(t).to_numpy()
paper = m1.close.reindex(t - pd.Timedelta(minutes=2)).to_numpy()
live = m1.open.reindex(t - pd.Timedelta(minutes=1)).to_numpy()
d = pd.DataFrame({"strategy": lab.strategy, "year": t.dt.year, "d_ref_paper": (ref - paper) * side,
                  "d_live_paper": (live - paper) * side, "d_ref_live": (ref - live) * side}).dropna()
def st(x):
    x = np.asarray(x, float); n = len(x); m = x.mean(); se = x.std(ddof=1) / np.sqrt(n)
    return {"n": n, "mean_usd": round(m, 4), "median": round(float(np.median(x)), 3), "t": round(m / se, 2),
            "share_pos": round(float((x > 0).mean()), 3), "p95_abs": round(float(np.percentile(np.abs(x), 95)), 2)}
out = {"coverage": f"{len(d)}/{len(lab)} lab trades with all three M1 prices",
       "ref_minus_paper": st(d.d_ref_paper), "live_minus_paper": st(d.d_live_paper), "ref_minus_live": st(d.d_ref_live),
       "by_strategy_ref_minus_paper": {k: st(g.d_ref_paper) for k, g in d.groupby("strategy") if len(g) >= 100},
       "lifecycle_cases_usd": {"SL": 0.92, "TP": 1.40, "EXPIRE": 0.51}}
s = out["by_strategy_ref_minus_paper"]
out["strategies_significant_t_gt_2"] = sorted(k for k, v in s.items() if abs(v["t"]) > 2)
(Path(__file__).parent / "results.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
print(json.dumps({k: v for k, v in out.items() if k != "by_strategy_ref_minus_paper"}, indent=1))
