"""PERSONAL SETUP exit variants (research). Entry rule unchanged (daily open L, +/-10 trigger, SL = L, one trade).
Exits: tp10, tp20, dayend (close at the last bar of the broker day), trail (each new broker day the SL moves to that
day's open L only if it TIGHTENS - never widened). Worst-case same-bar handling; spread on buys' entry / sells' exit."""
import sys
import numpy as np
import pandas as pd
sys.path.insert(0, "<HOME>/XAUUSD_AI_RESEARCH")
from xr.data.store import Store  # noqa: E402

SP = 0.30
d = Store("<HOME>/XAUUSD_AI_RESEARCH/data/historical").read("M1", pd.Timestamp("2004-01-01", tz="UTC"))
day = d.time.dt.tz_convert("Europe/Athens").dt.date.to_numpy()
o, h, l, c = (d[k].to_numpy() for k in ("open", "high", "low", "close"))
yr = d.time.dt.year.to_numpy()
nd = np.r_[True, day[1:] != day[:-1]]
lastbar = np.r_[nd[1:], True]

def run(mode):
    # re-entry only after price is back inside the +/-10 band (operator: 'malli aa level lo ki vaste')
    tr, pos, lvl, armed = [], None, None, True
    dpnl, done = 0.0, False
    TGT = float(mode[2:]) if mode.startswith('dt') else None
    for i in range(len(o)):
        if nd[i]:
            lvl = o[i]
            dpnl, done = 0.0, False
            if pos is None:
                armed = True
            if pos is not None and mode == "trail" and (lvl - pos[2]) * pos[0] > 0:
                pos[2] = lvl
        if pos is None:
            if done:
                continue
            up, dn = lvl + 10, lvl - 10
            if not armed:
                if dn < c[i] < up:
                    armed = True
                continue
            hu, hd = h[i] >= up, l[i] <= dn
            if not (hu or hd):
                continue
            s = 1 if hu and not hd else (-1 if hd and not hu else (1 if o[i] >= lvl else -1))
            trig = up if s == 1 else dn
            e = (max(trig, o[i]) + SP) if s == 1 else min(trig, o[i])
            tp = (e + s * (TGT - dpnl)) if TGT else (None if mode in ("dayend", "trail") else e + s * (10 if mode == "tp10" else 20))
            pos = [s, e, lvl, tp]
            armed = False
            # entry bar: only the SL can be checked conservatively
            if not ((s == 1 and l[i] <= lvl) or (s == -1 and h[i] + SP >= lvl)):
                if (mode == "dayend" or TGT) and lastbar[i]:
                    tr.append((yr[i], (c[i] - e if s == 1 else e - (c[i] + SP))))
                    pos = None
                continue
        s, e, sl, tp = pos
        ex = None
        if s == 1 and l[i] <= sl:
            ex = min(sl, o[i])
        elif s == -1 and h[i] + SP >= sl:
            ex = max(sl, o[i] + SP)
        elif tp is not None and s == 1 and h[i] >= tp:
            ex = max(tp, o[i])
        elif tp is not None and s == -1 and l[i] + SP <= tp:
            ex = min(tp, o[i] + SP)
        elif (mode == "dayend" or TGT) and lastbar[i]:
            ex = c[i] if s == 1 else c[i] + SP
        if ex is None:
            continue
        tr.append((yr[i], (ex - e) * s))
        dpnl += (ex - e) * s
        if TGT and dpnl >= TGT - 1e-9:
            done = True
        pos = None
    return pd.DataFrame(tr, columns=["year", "pnl"])

for m in (sys.argv[1:] or ("dayend", "dt20")):
    t = run(m)
    t.to_csv(f"trades_{m}.csv", index=False)
    per = lambda a, b: t[(t.year >= a) & (t.year <= b)].pnl
    cum = t.pnl.cumsum(); dd = (cum.cummax().clip(lower=0) - cum).max()
    yrs = t.groupby("year").pnl.sum()
    print(f"{m:7s} trades {len(t):5d} win% {100*(t.pnl>0).mean():5.1f} total ${t.pnl.sum():+9,.0f} "
          f"maxDD ${dd:,.0f}  2004-14 ${per(2004,2014).sum():+,.0f}  2015-19 ${per(2015,2019).sum():+,.0f}  "
          f"2020-26 ${per(2020,2026).sum():+,.0f}  losing years {(yrs<0).sum()}/{len(yrs)}")
