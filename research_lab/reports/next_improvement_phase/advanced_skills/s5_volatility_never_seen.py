"""Skill 5 confirmation on NEVER-SEEN 2004-07..2013-12 (stated before running): E6_3 ONE 0.01 $500 with V_SKIP_HIGH must
have net >= baseline AND lower max closed DD. Vol labels: xr.regime.classify on H4 (causal past_rank), as-of = last
label whose bar had CLOSED (avail <= entry). Usage: python s5_volatility_never_seen.py"""
import json
import sys
from pathlib import Path
import pandas as pd
ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "reports/next_improvement_phase/training/multi_position"))
sys.path.insert(0, str(ROOT / "reports/next_improvement_phase/never_seen_2004_2013"))
from multi_position_study import run  # noqa: E402
from never_seen_eval import load_old   # noqa: E402
from xr import config, regime          # noqa: E402
from xr.data.store import Store        # noqa: E402
s = config.load()
h4 = Store(s.path("historical")).read("H4", "2002-01-01", "2014-01-01")
lab = regime.classify(h4)
lab["avail"] = lab.time + pd.Timedelta(hours=4)
lab = lab[["avail", "vol"]].sort_values("avail")
E6 = ["ema_stack_pullback H4", "ema_pullback H4", "atr_breakout H4"]
old = load_old()
old = old[old.strategy.isin(E6)].sort_values("entry_utc")
old = pd.merge_asof(old, lab, left_on="entry_utc", right_on="avail", direction="backward")
res = {"vol_counts": old.vol.value_counts().to_dict(), "expR_by_vol": old.groupby("vol").r.mean().round(3).to_dict()}
for name, tt in (("BASE", old), ("V_SKIP_HIGH", old[old.vol != "high"])):
    r, _ = run(tt.copy(), "ONE", None)
    res[name] = {k: r[k] for k in ("trades", "final", "pf", "closed_max_dd%", "min_closed_equity", "years_positive")}
res["PASS"] = bool(res["V_SKIP_HIGH"]["final"] >= res["BASE"]["final"]
                   and res["V_SKIP_HIGH"]["closed_max_dd%"] < res["BASE"]["closed_max_dd%"])
(OUT / "s5_volatility_never_seen.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
print(json.dumps(res, indent=1, default=str))
