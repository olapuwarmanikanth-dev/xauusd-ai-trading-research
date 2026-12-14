"""Operator 2026-12-13: New York session only. Level = open of the first M1 candle at NY 08:00 local (18:30 IST winter /
17:30 IST summer); +/-DIST trigger, SL = level, one trade, re-armed at once after an SL, exit at the broker day close
(server 22:59). 0.01 lot, spread $0.30, worst / best same-bar order. Usage: python ny_distance.py 5 10"""
import sys
import numpy as np
import pandas as pd
sys.path.insert(0, "<HOME>/XAUUSD_AI_RESEARCH")
from xr.data.store import Store  # noqa: E402

src = open("audit_tp.py").read()
one_day_src = src[src.index("def one_day"):src.index("print(\"Rule")]
SP = 0.30
d = Store("<HOME>/XAUUSD_AI_RESEARCH/data/historical").read("M1", pd.Timestamp("2004-01-01", tz="UTC"))
d["day"] = d.time.dt.tz_convert("Europe/Athens").dt.date
days = pd.Index(sorted(d.day.unique()))
ny = dict(zip(days, [pd.Timestamp(f"{x} 08:00").tz_localize("America/New_York").tz_convert("UTC") for x in days]))
x = d[d.time >= d.day.map(ny)]
seg = [(k, g.open.to_numpy(), g.high.to_numpy(), g.low.to_numpy(), g.close.to_numpy())
       for k, g in x.groupby("day", sort=True) if len(g) >= 30]
print(f"NY sessions: {len(seg)}")
for dist in [float(a) for a in sys.argv[1:]] or [5.0]:
    D = dist
    g = {"SP": SP, "D": D}; exec(one_day_src, g)
    for order in ("worst", "best"):
        rows = []
        for k, O, H, Lo, C in seg:
            rows += [(k, p) for p in g["one_day"](O, H, Lo, C, None, order)]
        t = pd.DataFrame(rows, columns=["day", "pnl"]); t["year"] = pd.to_datetime(t.day).dt.year
        t.to_csv(f"ny_d{int(D)}_{order}.csv", index=False)
        cum = t.pnl.cumsum(); dd = (cum.cummax().clip(lower=0) - cum).max()
        dy = t.groupby("day").pnl.sum(); yr = t.groupby("year").pnl.sum()
        per = lambda a, b: t[(t.year >= a) & (t.year <= b)].pnl.sum()
        print(f"\n=== NY +/-${D:.0f} | {order}: trades {len(t)} win% {100*(t.pnl>0).mean():.1f} total ${t.pnl.sum():+,.0f} "
              f"maxDD ${dd:,.0f} | 2004-14 {per(2004,2014):+,.0f} 2015-19 {per(2015,2019):+,.0f} 2020-26 {per(2020,2026):+,.0f} "
              f"| days>=+$10 {100*(dy>=10).mean():.1f}% losing days {100*(dy<0).mean():.1f}% | losing years {(yr<0).sum()}/{len(yr)}")
        if D == 5:
            bal = 10_000.0
            print("Year|Start Balance|P/L|Return|End Balance|Trades|Win %|Max DD")
            for y, gy in t.groupby("year"):
                eq = bal + gy.pnl.cumsum().to_numpy(); pk = np.maximum.accumulate(np.r_[bal, eq])
                mdd = ((pk - np.r_[bal, eq]) / pk).max() * 100; pl = gy.pnl.sum()
                print(f"{y}{'*' if y in (2004, 2026) else ''}|${bal:,.0f}|{pl:+,.0f}|{100*pl/bal:+.2f}%|${bal+pl:,.0f}|{len(gy)}|{100*(gy.pnl>0).mean():.1f}|{mdd:.2f}%")
                bal += pl
