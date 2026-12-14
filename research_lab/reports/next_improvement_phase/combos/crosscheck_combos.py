"""Account-level cross-check of the top pre-registered-pass combos ($10k @ 1 % ONE position, production limits)."""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
sys.path.insert(0, str(Path("../grand_sweep").resolve()))
import analyze as A  # noqa: E402

lim = dict(A.config.load()["risk"])
c = pd.read_csv("combos.csv")
c = c[(c.D_n >= 30) & (c.V_n >= 15) & (c.O_n >= 15) & (c.D_mean > 0) & (c.V_mean > 0) & (c.O_mean > 0) & (c.O_t >= 2)]
top = pd.concat([c[c.tf == "H4"].nlargest(6, "R"), c[c.tf == "D1"].nlargest(3, "R"), c[c.tf == "H1"].nlargest(2, "R"),
                 c[c.tf == "M30"].nlargest(2, "R"), c[c.tf == "M15"].nlargest(1, "R")])
out = []
for _, r in top.iterrows():
    a = pd.read_parquet(A.CACHE / f"{r.A}_{r.tf}.parquet").sort_values("entry_utc")
    b = pd.read_parquet(A.CACHE / f"{r.B}_{r.tf}.parquet").sort_values("entry_utc")
    ea, eb, xb = (a.entry_utc.astype("int64").to_numpy(), b.entry_utc.astype("int64").to_numpy(), b.exit_utc.astype("int64").to_numpy())
    i = np.searchsorted(eb, ea, side="right") - 1
    j = np.where(i >= 0, i, 0)
    ok = (i >= 0) & (xb[j] > ea) & (b.direction.to_numpy()[j] == a.direction.to_numpy())
    t = a[ok][["entry_utc", "exit_utc", "direction", "entry", "stop", "r_net", "pnl_usd"]].copy()
    t["entry_utc"] = pd.to_datetime(t.entry_utc, utc=True); t["exit_utc"] = pd.to_datetime(t.exit_utc, utc=True)
    name = f"{r.A}|{r.B} {r.tf}"; t["strategy"] = name
    res = A.account(t, lim, [name]); full = res["FULL"]; yr = A.yearly(res["_cl"])
    yr.to_csv(f"yearly_combo_{r.A}__{r.B}_{r.tf}.csv", index=False)
    out.append({"combo": name, **{f"{k}_net": res[k]["net"] for k in "DVO"}, "FULL_net": full["net"], "trades": full["taken"],
                "win%": full["win_pct"], "maxDD%": full["max_dd_pct"],
                "latch": str(full["dd_latch_utc"])[:10] if full["dd_latch_utc"] else "-",
                "losing_yrs": f"{int((yr['P/L'] < 0).sum())}/{len(yr)}"})
print(pd.DataFrame(out).to_string(index=False))
