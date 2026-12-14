import json, sys
from pathlib import Path
import numpy as np, pandas as pd
OUT = Path(__file__).resolve().parent
NEXT = OUT.parents[2]; PROD = Path(r"<HOME>/XAUUSD_AI_RESEARCH")
sys.path.insert(0, str(NEXT))
from xr.portfolio_account import simulate  # noqa
from xr.engine import rollovers  # noqa
from xr import config  # noqa
sys.path.insert(1, str(PROD))
import importlib.util
spec = importlib.util.spec_from_file_location("st", OUT / "study.py")
s = config.load(); lim = dict(s["risk"]); cr = s.raw.get("costs_realistic", {})
SL, SS, TW = float(cr.get("swap_long_usd_per_lot", -12.6)), float(cr.get("swap_short_usd_per_lot", -4.6)), int(cr.get("triple_swap_weekday", 2))
# recompute the two features exactly as study.py (import its module-level frames)
import io, contextlib
with contextlib.redirect_stdout(io.StringIO()):
    st = importlib.util.module_from_spec(spec); spec.loader.exec_module(st)
X = st.X
A = pd.read_parquet(OUT.parent / "signal_conflict/trades_full/ema_stack_pullback_H4.parquet")
A["entry_utc"] = pd.to_datetime(A.entry_utc, utc=True); A["exit_utc"] = pd.to_datetime(A.exit_utc, utc=True)
A["strategy"] = "ema_stack_pullback_H4"
A["status"] = np.where(A.exit_utc >= pd.Timestamp("2026-12-10 16:00", tz="UTC"), "OPEN", "CLOSED")
A["pnl_usd"] = A.pnl_usd + [(SL if r.direction > 0 else SS) / 100 * rollovers(r.entry_utc, r.exit_utc, TW) for r in A.itertuples()]
ext = (X.dist_EMA50 > 1.76).to_numpy(); d1a = (X.D1_trend_agree == "against").to_numpy()
SETS = {"BASE": A, "F_EXT": A[~ext], "F_D1": A[~d1a], "F_BOTH": A[~ext & ~d1a]}
PER = {"D": ("2004-01-01", "2015-01-01"), "V": ("2015-01-01", "2020-01-01"), "O": ("2020-01-01", "2027-01-01"), "FULL": ("2004-01-01", "2027-01-01")}
res = {}
for n, t in SETS.items():
    res[n] = {}
    for p, (a, b) in PER.items():
        g = t[(t.entry_utc >= pd.Timestamp(a, tz="UTC")) & (t.entry_utc < pd.Timestamp(b, tz="UTC"))]
        _, summ, cl = simulate(g, 10000.0, lim, "ONE", "NONE", priority=["ema_stack_pullback_H4"])
        res[n][p] = {k: summ.get(k) for k in ("net", "taken", "max_dd_pct", "dd_latch_utc")}
        if p == "FULL":
            cl.to_csv(OUT / f"closed_FULL_{n}.csv", index=False)
b = res["BASE"]
better = [n for n in ("F_EXT", "F_D1", "F_BOTH") if not any(res[n][p]["dd_latch_utc"] for p in "DVO")
          and res[n]["V"]["net"] > b["V"]["net"] and res[n]["O"]["net"] > b["O"]["net"] and res[n]["O"]["max_dd_pct"] <= b["O"]["max_dd_pct"]]
best = max(better, key=lambda n: res[n]["O"]["net"]) if better else None
(OUT / "filter_account_results.json").write_text(json.dumps({"results": res, "better": better, "best": best}, indent=1, default=str))
for n, v in res.items():
    print(n, " | ".join(f"{p}: net {v[p]['net']:.0f} dd {v[p]['max_dd_pct']}% n {v[p]['taken']} latch {v[p]['dd_latch_utc']}" for p in PER))
print("BETTER", better, "BEST", best, "| skipped EXT", int(ext.sum()), "D1", int(d1a.sum()))
