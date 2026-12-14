"""Fixed rule (2026-12-13 audit: SL hit -> armed at once; after a TP price must come back inside the band) with a
fixed TP of $X from the entry, day-end close kept. Worst / best same-bar order. Usage: python audit_tp.py"""
import sys
import pandas as pd
sys.path.insert(0, "<HOME>/XAUUSD_AI_RESEARCH")
from xr.data.store import Store  # noqa: E402

SP, D = 0.30, 10.0
d = Store("<HOME>/XAUUSD_AI_RESEARCH/data/historical").read("M1", pd.Timestamp("2004-01-01", tz="UTC"))
d["day"] = d.time.dt.tz_convert("Europe/Athens").dt.date
days = [(k, g.open.to_numpy(), g.high.to_numpy(), g.low.to_numpy(), g.close.to_numpy()) for k, g in d.groupby("day", sort=True)]


def one_day(O, H, Lo, C, tpu, order):
    L = O[0]; up, dn = L + D, L - D
    out, pos, armed = [], None, True
    for o, h, l, c in zip(O, H, Lo, C):
        if pos is None:
            if not armed:
                armed = dn < c < up
                continue
            if not (h >= up or l <= dn):
                continue
            s = 1 if h >= up and (l > dn or o >= L) else -1
            e = max(up, o) + SP if s == 1 else min(dn, o)
            tp = e + s * tpu if tpu else None
            pos, armed = (s, e, tp), False
            sl_now = (l <= L) if s == 1 else (h + SP >= L)
            tp_now = tp is not None and ((h >= tp) if s == 1 else (l + SP <= tp))
            if order == "worst" and sl_now:
                x = min(L, o) if s == 1 else max(L, o + SP); out.append((x - e) * s); pos, armed = None, True
            elif order == "best" and tp_now:
                out.append(tpu); pos = None
            continue
        s, e, tp = pos
        sl_hit = (l <= L) if s == 1 else (h + SP >= L)
        tp_hit = tp is not None and ((h >= tp) if s == 1 else (l + SP <= tp))
        if sl_hit and (order == "worst" or not tp_hit):
            x = min(L, o) if s == 1 else max(L, o + SP); out.append((x - e) * s); pos, armed = None, True
        elif tp_hit:
            x = max(tp, o) if s == 1 else min(tp, o + SP); out.append((x - e) * s); pos = None
    if pos is not None:
        s, e, _ = pos; x = C[-1] if s == 1 else C[-1] + SP; out.append((x - e) * s)
    return out


print("Rule | order | trades | win% | total P/L | maxDD | 2004-14 | 2015-19 | 2020-26 | days>=+$10 | losing days | losing years")
for tpu in (10.0, 20.0, None):
    for order in ("worst", "best"):
        rows = []
        for k, O, H, Lo, C in days:
            rows += [(k, p) for p in one_day(O, H, Lo, C, tpu, order)]
        t = pd.DataFrame(rows, columns=["day", "pnl"]); t["year"] = pd.to_datetime(t.day).dt.year
        cum = t.pnl.cumsum(); dd = (cum.cummax().clip(lower=0) - cum).max()
        dy = t.groupby("day").pnl.sum(); yr = t.groupby("year").pnl.sum()
        per = lambda a, b: t[(t.year >= a) & (t.year <= b)].pnl.sum()
        name = f"TP ${tpu:.0f}" if tpu else "No TP (current)"
        print(f"{name} | {order} | {len(t)} | {100*(t.pnl>0).mean():.1f} | {t.pnl.sum():+,.0f} | {dd:,.0f} | {per(2004,2014):+,.0f} | "
              f"{per(2015,2019):+,.0f} | {per(2020,2026):+,.0f} | {100*(dy>=10).mean():.1f}% | {100*(dy<0).mean():.1f}% | {(yr<0).sum()}/{len(yr)}")
        t.to_csv(f"audit_tp_{'none' if not tpu else int(tpu)}_{order}.csv", index=False)
