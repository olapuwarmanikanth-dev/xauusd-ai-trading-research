"""PERSONAL SETUP backtest (operator rule 2026-12-13), research only.
Rule: level L = open of the first M1 bar of the broker (server EET/EU-DST) day. Flat + price reaches L+10 -> BUY,
SL = L; reaches L-10 -> SELL, SL = L. No TP (exit only at SL). One trade at a time; after SL the same rule repeats
with the level of the day the account is flat in. 0.01 lot (1 oz -> $1 per $1 move). Bars are bid; buys pay the
spread at entry, sells at exit. Same-bar ambiguity -> worst case (SL). Gaps fill at the bar open. Swap ignored
(listed as a caveat). Usage: python backtest.py [spread_usd]"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, "<HOME>/XAUUSD_AI_RESEARCH")
from xr.data.store import Store  # noqa: E402

DIST, LOT_OZ, START = 10.0, 1.0, 10_000.0
spread = float(sys.argv[1]) if len(sys.argv) > 1 else 0.30
d = Store("<HOME>/XAUUSD_AI_RESEARCH/data/historical").read("M1", pd.Timestamp("2004-01-01", tz="UTC"))
day = d.time.dt.tz_convert("Europe/Athens").dt.date.to_numpy()
o, h, l = d.open.to_numpy(), d.high.to_numpy(), d.low.to_numpy()
t = d.time.to_numpy()
newday = np.r_[True, day[1:] != day[:-1]]

trades, pos, L = [], None, None
for i in range(len(o)):
    if newday[i]:
        level_today = o[i]
    if pos is None:
        L = level_today
        up, dn = L + DIST, L - DIST
        hit_up, hit_dn = h[i] >= up, l[i] <= dn
        if not (hit_up or hit_dn):
            continue
        side = 1 if (hit_up and not hit_dn) else (-1 if hit_dn and not hit_up else (1 if o[i] >= L else -1))
        trig = up if side == 1 else dn
        fill = max(trig, o[i]) if side == 1 else min(trig, o[i])
        pos = dict(side=side, entry=fill + (spread if side == 1 else 0.0), sl=L, t0=t[i])
        # same bar: did it also come back to the SL? (worst case)
        if (side == 1 and l[i] <= L) or (side == -1 and h[i] + spread >= L):
            pass
        else:
            continue
    # manage open position on this bar
    s = pos["side"]
    if s == 1 and l[i] <= pos["sl"]:
        ex = min(pos["sl"], o[i]) if not newday[i] or o[i] < pos["sl"] else pos["sl"]
        ex = min(pos["sl"], o[i])
    elif s == -1 and h[i] + spread >= pos["sl"]:
        ex = max(pos["sl"], o[i] + spread)
    else:
        continue
    pnl = (ex - pos["entry"]) * s * LOT_OZ * 100 * 0.01
    trades.append((pos["t0"], t[i], s, pos["entry"], ex, pnl))
    pos = None

tr = pd.DataFrame(trades, columns=["open", "close", "side", "entry", "exit", "pnl"])
open_pnl = 0.0
if pos is not None:
    open_pnl = (o[-1] - pos["entry"]) * pos["side"]
tr["year"] = pd.to_datetime(tr.close).dt.year
out = Path(__file__).with_name(f"trades_spread{spread:.2f}.csv")
tr.to_csv(out, index=False)

rows, bal = [], START
for y, g in tr.groupby("year"):
    eq = bal + g.pnl.cumsum()
    peak = np.maximum.accumulate(np.r_[bal, eq.to_numpy()])
    dd = ((peak - np.r_[bal, eq.to_numpy()]) / peak).max() * 100
    pl = g.pnl.sum()
    rows.append((y, bal, pl, 100 * pl / bal, bal + pl, len(g), 100 * (g.pnl > 0).mean(), dd))
    bal += pl
print(f"spread ${spread}  trades {len(tr)}  total P/L ${tr.pnl.sum():,.2f}  win% {100*(tr.pnl>0).mean():.1f}  "
      f"avg win ${tr.pnl[tr.pnl>0].mean():.2f}  avg loss ${tr.pnl[tr.pnl<=0].mean():.2f}  "
      f"max trade ${tr.pnl.max():,.2f}  median hold h {((pd.to_datetime(tr.close)-pd.to_datetime(tr.open)).dt.total_seconds()/3600).median():.1f}"
      f"  open at end {open_pnl:+.2f}")
print("Year|Start Balance|P/L|Return|End Balance|Trades|Win %|Max DD")
for r in rows:
    print(f"{r[0]}|${r[1]:,.0f}|{r[2]:+,.0f}|{r[3]:+.1f}%|${r[4]:,.0f}|{r[5]}|{r[6]:.1f}|{r[7]:.1f}%")
# top-10 share of profit
top = tr.pnl.sort_values(ascending=False)
print(f"top-10 trades sum ${top.head(10).sum():,.0f}; all others ${top.iloc[10:].sum():,.0f}")
