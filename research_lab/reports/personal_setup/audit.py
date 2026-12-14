"""Independent re-implementation (audit 2026-12-13) of the personal rule with day-end close, written from scratch,
per broker day. Same-bar order: 'worst' (SL first) and 'best' (favourable first) to bound the M1 ambiguity.
Prints totals per variant + the last 5 broker days trade by trade (server time) for a chart check."""
import sys
import numpy as np
import pandas as pd
sys.path.insert(0, "<HOME>/XAUUSD_AI_RESEARCH")
from xr.data.store import Store  # noqa: E402

SP, D = 0.30, 10.0
d = Store("<HOME>/XAUUSD_AI_RESEARCH/data/historical").read("M1", pd.Timestamp("2004-01-01", tz="UTC"))
d["srv"] = d.time.dt.tz_convert("Europe/Athens").dt.tz_localize(None)
d["day"] = d.srv.dt.date


def one_day(x, order):
    L = x.open.iat[0]; up, dn = L + D, L - D
    out, pos, armed = [], None, True
    for t, o, h, l, c in zip(x.srv, x.open, x.high, x.low, x.close):
        if pos is None:
            if not armed:
                armed = dn < c < up
                continue
            if h >= up or l <= dn:
                s = 1 if h >= up and (l > dn or o >= L) else -1
                e = max(up, o) + SP if s == 1 else min(dn, o)
                pos, armed = (s, e, t), False
                hit_sl = (l <= L) if s == 1 else (h + SP >= L)
                if hit_sl and order == "worst":
                    x_ = min(L, o) if s == 1 else max(L, o + SP)
                    out.append((pos[2], t, s, e, x_, (x_ - e) * s)); pos = None
                    armed = True
                continue
        else:
            s, e, t0 = pos
            if (s == 1 and l <= L) or (s == -1 and h + SP >= L):
                x_ = min(L, o) if s == 1 else max(L, o + SP)
                out.append((t0, t, s, e, x_, (x_ - e) * s)); pos = None
                armed = True        # FIX 2026-12-13: an SL hit = price touched the day open -> armed again at once
    if pos is not None:
        s, e, t0 = pos
        c = x.close.iat[-1]; x_ = c if s == 1 else c + SP
        out.append((t0, x.srv.iat[-1], s, e, x_, (x_ - e) * s))
    return out


for order in ("worst", "best"):
    rows = []
    for day, x in d.groupby("day", sort=True):
        rows += [(day, *r) for r in one_day(x, order)]
    t = pd.DataFrame(rows, columns=["day", "open", "close", "side", "entry", "exit", "pnl"])
    t.to_csv(f"audit_trades_{order}.csv", index=False)
    dd = t.groupby("day").pnl.sum()
    y = t.groupby(pd.to_datetime(t.day).dt.year).pnl.sum()
    print(f"{order}: trades {len(t)} total ${t.pnl.sum():+,.0f} win% {100*(t.pnl>0).mean():.1f} "
          f"days>=+10 {100*(dd>=10).mean():.1f}% losing days {100*(dd<0).mean():.1f}% losing years {(y<0).sum()}/{len(y)}")
    print("  per year:", {int(k): round(v) for k, v in y.items()})
last = t[pd.to_datetime(t.day) >= pd.Timestamp("2026-12-10")]
print(last.assign(open=last.open.astype(str).str[5:16], close=last.close.astype(str).str[11:16]).round(2).to_string(index=False))
