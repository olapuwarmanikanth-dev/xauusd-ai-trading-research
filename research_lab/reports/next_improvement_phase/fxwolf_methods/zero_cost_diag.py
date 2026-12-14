"""Diagnostic (not a strategy test): FX WOLF methods with real-broker spread (0.15 floor, as now) vs ZERO spread and
ZERO slippage. If even zero cost loses, the cost is not the reason the method fails."""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT)); sys.path.insert(0, str(OUT.parent / "velocity_box"))
import velocity_box_study as vb, fxwolf_methods_study as f
bt = pd.merge_asof(vb.bias("H4",4,True).sort_values("avail"), vb.bias("H1",1,False).sort_values("avail"), on="avail")
at = vb.atr15().sort_values("avail")
m15 = vb.load("M15", vb.YEARS, ("time","close"))
me = pd.DataFrame({"avail": m15.time+pd.Timedelta(minutes=15), "e20": vb.ema(m15.close.to_numpy(),20), "e50": vb.ema(m15.close.to_numpy(),50)})
res = {k: {"real": [], "zero": []} for k in ("BOX_BREACH_N20_BE3", "W2_2R", "W3_E20")}
for y in vb.YEARS:
    m1 = vb.M1(y); b = f.m3_frame(m1, bt, at, me)
    sb = vb.signals(m1, 20, bt, at); s2 = f.sig_w2(b); s3 = f.sig_w3(b, "e20")
    for mult, slip, key in ((1.0, 0.10, "real"), (0.0, 0.0, "zero")):
        res["BOX_BREACH_N20_BE3"][key] += [t["r"] for t in vb.run_variant(m1, sb, True, 3.0, mult, slip, year=y)]
        res["W2_2R"][key] += [t["r"] for t in f.run(m1, s2, "W2_2R", y, mult, slip)]
        res["W3_E20"][key] += [t["r"] for t in f.run(m1, s3, "W3_E20", y, mult, slip)]
    print(y, flush=True)
out = {k: {c: {"trades": len(v), "pf": round(vb.pf(v), 3), "mean_r": round(float(np.mean(v)), 4)} for c, v in d.items()} for k, d in res.items()}
(OUT / "zero_cost_diag.json").write_text(json.dumps(out, indent=1)); print(json.dumps(out, indent=1))
