"""Cross-check (2026-12-14): the near-miss single methods (PF > 1 in all 3 periods in the grand-sweep screen) on the
canonical $10k @ 1 % ONE-position account (production limits incl. 15 % latch), exactly as analyze.py does
(H4-bias filter for non-D1 TFs). Prints FULL-period account + yearly table for each. Research only."""
import sys
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path("../grand_sweep").resolve()))
import analyze as A  # noqa: E402

CANDS = [("dual_thrust", "H4"), ("atr_breakout", "H4"), ("hull_ma", "H4"), ("macd_cross", "H4"), ("multi_rsi", "M30"),
         ("bandtastic", "M30"), ("dual_thrust", "D1"), ("donchian_breakout", "D1"), ("heikin_ashi", "D1"),
         ("bollinger_breakout", "H4"), ("psar", "H4"), ("ema_stack_pullback", "H4")]
lim = dict(A.config.load()["risk"])
bt = A.bias_table()
out = []
for f, tf in CANDS:
    t = pd.read_parquet(A.CACHE / f"{f}_{tf}.parquet")[["entry_utc", "exit_utc", "direction", "entry", "stop", "r_net", "pnl_usd"]]
    t["entry_utc"] = pd.to_datetime(t.entry_utc, utc=True); t["exit_utc"] = pd.to_datetime(t.exit_utc, utc=True)
    if tf != "D1":
        t = pd.merge_asof(t.sort_values("entry_utc"), bt, left_on="entry_utc", right_on="avail")
        t = t[t.direction == t.bias].drop(columns=["avail", "bias"])
    t["strategy"] = f"{f} {tf}"
    res = A.account(t, lim, [f"{f} {tf}"])
    full = res["FULL"]
    yr = A.yearly(res["_cl"])
    losing = int((yr["P/L"] < 0).sum())
    out.append({"method": f"{f} {tf}", **{f"{k}_net": res[k]["net"] for k in "DVO"}, "FULL_net": full["net"],
                "FULL_trades": full["taken"], "win%": full["win_pct"], "maxDD%": full["max_dd_pct"],
                "latch": str(full["dd_latch_utc"])[:10] if full["dd_latch_utc"] else "-",
                "losing_years": f"{losing}/{len(yr)}"})
    yr.to_csv(f"yearly_{f}_{tf}.csv", index=False)
print(pd.DataFrame(out).to_string(index=False))
