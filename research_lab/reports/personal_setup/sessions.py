"""Operator 2026-12-13: the personal rule per SESSION instead of per broker day. Sessions inside each broker day
(server EET/EU-DST date): Asia = day open .. London 08:00 local; London = London 08:00 .. New York 08:00 local;
New York = NY 08:00 .. broker close. Level = first candle open of the session, +/-10 trigger, SL = level, re-armed
at once after an SL (fixed rule), after a TP only back inside the band; open trade closed at the session end.
Same-bar order worst / best. Uses audit_tp.one_day logic (imported by copy to stay independent)."""
import sys
import numpy as np
import pandas as pd
sys.path.insert(0, "<HOME>/XAUUSD_AI_RESEARCH")
from xr.data.store import Store  # noqa: E402

src = open("audit_tp.py").read()
one_day_src = src[src.index("def one_day"):src.index("print(\"Rule")]
SP, D = 0.30, 10.0
exec(one_day_src)

d = Store("<HOME>/XAUUSD_AI_RESEARCH/data/historical").read("M1", pd.Timestamp("2004-01-01", tz="UTC"))
d["day"] = d.time.dt.tz_convert("Europe/Athens").dt.date
days = pd.Index(sorted(d.day.unique()))
lon = pd.DatetimeIndex([pd.Timestamp(f"{x} 08:00").tz_localize("Europe/London").tz_convert("UTC") for x in days])
ny = pd.DatetimeIndex([pd.Timestamp(f"{x} 08:00").tz_localize("America/New_York").tz_convert("UTC") for x in days])
bmap_l, bmap_n = dict(zip(days, lon)), dict(zip(days, ny))
lo_b, ny_b = d.day.map(bmap_l), d.day.map(bmap_n)
d["sess"] = np.where(d.time < lo_b, "Asia", np.where(d.time < ny_b, "London", "NewYork"))
print("bars per session:", d.sess.value_counts().to_dict())
segs = {s: [(k, g.open.to_numpy(), g.high.to_numpy(), g.low.to_numpy(), g.close.to_numpy())
            for k, g in d[d.sess == s].groupby("day", sort=True) if len(g) >= 30] for s in ("Asia", "London", "NewYork")}

print("Session | Rule | order | trades | win% | total P/L | maxDD | 2004-14 | 2015-19 | 2020-26 | losing years")
allrows = {}
for sess, seg in segs.items():
    for tpu in (None, 10.0, 20.0):
        for order in ("worst", "best"):
            rows = []
            for k, O, H, Lo, C in seg:
                rows += [(k, p) for p in one_day(O, H, Lo, C, tpu, order)]
            t = pd.DataFrame(rows, columns=["day", "pnl"]); t["year"] = pd.to_datetime(t.day).dt.year
            allrows[(sess, tpu, order)] = t
            cum = t.pnl.cumsum(); dd = (cum.cummax().clip(lower=0) - cum).max()
            yr = t.groupby("year").pnl.sum(); per = lambda a, b: t[(t.year >= a) & (t.year <= b)].pnl.sum()
            name = f"TP ${tpu:.0f}" if tpu else "No TP"
            print(f"{sess} | {name} | {order} | {len(t)} | {100*(t.pnl>0).mean():.1f} | {t.pnl.sum():+,.0f} | {dd:,.0f} | "
                  f"{per(2004,2014):+,.0f} | {per(2015,2019):+,.0f} | {per(2020,2026):+,.0f} | {(yr<0).sum()}/{len(yr)}")
for tpu in (None, 10.0, 20.0):
    for order in ("worst", "best"):
        t = pd.concat([allrows[(s, tpu, order)] for s in segs]).sort_values("day", kind="stable")
        yr = t.groupby("year").pnl.sum(); cum = t.pnl.cumsum(); dd = (cum.cummax().clip(lower=0) - cum).max()
        print(f"ALL 3 sessions | {'TP $%d' % tpu if tpu else 'No TP'} | {order} | {len(t)} | total {t.pnl.sum():+,.0f} | maxDD ~{dd:,.0f} | losing years {(yr<0).sum()}/{len(yr)}")
