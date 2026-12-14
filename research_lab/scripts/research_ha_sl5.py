"""Operator 2026-12-05: Heikin Ashi with a colour-based stop. Green HA close -> BUY at the next open; while long,
every red HA candle sets SL = that candle's real low - $5 (only ever raised); a later green candle keeps the trade.
Mirror for SELL (green candle high + $5, only lowered). SL hits are checked on M1 bid/ask; after a stop the next
closed candle's colour opens the next trade. 0.01 lot, spread floor + slippage, $500.
    python scripts/research_ha_sl5.py [START] [TF ...]"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_heikin_ashi import ha_colour  # noqa: E402
from xr import config  # noqa: E402
from xr.data.store import TF_MINUTES, Store  # noqa: E402

BUF = 5.0


def run(tf, start, s, st, cost_mult=1.0, buf=None):
    """cost_mult scales spread (floor and bar) and slippage (Agent 7 cost stress); buf overrides BUF."""
    buf = BUF if buf is None else buf
    c = {k: (v * cost_mult if k in ("spread_floor", "slippage_entry", "slippage_stop") else v)
         for k, v in s["costs"].items()}
    df = st.read(tf, pd.Timestamp(start) - pd.Timedelta(days=60))
    col = ha_colour(df)
    m1 = st.read("M1", start)
    mt = m1.time.dt.tz_localize(None).to_numpy()
    mh, ml, mo = m1.high.to_numpy(), m1.low.to_numpy(), m1.open.to_numpy()
    msp = np.maximum(m1.spread.to_numpy() / 100.0 * cost_mult, c["spread_floor"])
    t, h, l = df.time.dt.tz_localize(None).to_numpy(), df.high.to_numpy(), df.low.to_numpy()
    step = np.timedelta64(TF_MINUTES[tf], "m")
    t0 = np.datetime64(pd.Timestamp(start, tz="UTC").tz_localize(None))
    out, pos = [], None
    for i in range(len(df) - 1):
        if t[i] < t0:
            continue
        a = np.searchsorted(mt, t[i + 1])
        b = np.searchsorted(mt, t[i + 1] + step)
        if pos is None and col[i] != 0 and a < len(mt):                  # open at the next bar's first M1 open
            d = int(col[i])
            e = mo[a] + msp[a] + c["slippage_entry"] if d == 1 else mo[a] - c["slippage_entry"]
            pos = {"d": d, "e": e, "t": mt[a], "sl": None}
        if pos is None:
            continue
        # the colour of bar i (just closed) updates the stop for the bar i+1
        if pos["d"] == 1 and col[i] < 0:
            new = l[i] - buf
            pos["sl"] = new if pos["sl"] is None else max(pos["sl"], new)
        if pos["d"] == -1 and col[i] > 0:
            new = h[i] + buf
            pos["sl"] = new if pos["sl"] is None else min(pos["sl"], new)
        if pos["sl"] is None:
            continue
        for j in range(a, min(b, len(mt))):                              # stop inside bar i+1 (M1)
            d, sl = pos["d"], pos["sl"]
            if (ml[j] <= sl) if d == 1 else (mh[j] + msp[j] >= sl):
                gap = (mo[j] < sl) if d == 1 else (mo[j] + msp[j] > sl)
                px = ((mo[j] if gap else sl) - c["slippage_stop"]) if d == 1 else \
                     ((mo[j] + msp[j] if gap else sl) + c["slippage_stop"])
                out.append({"entry_utc": pos["t"], "exit_utc": mt[j], "direction": d, "pnl_usd": (px - pos["e"]) * d})
                pos = None
                break
    f = pd.DataFrame(out)
    if not f.empty:
        f["entry_utc"] = pd.to_datetime(f.entry_utc).dt.tz_localize("UTC")
        f["exit_utc"] = pd.to_datetime(f.exit_utc).dt.tz_localize("UTC")
    return f


def monthly(tr, start_bal=500.0):
    bal, peak, rows = start_bal, start_bal, []
    for m, g in tr.sort_values("exit_utc").groupby(tr.exit_utc.dt.strftime("%Y-%m")):
        s0, dd = bal, 0.0
        for v in g.pnl_usd:
            bal += v
            peak = max(peak, bal)
            dd = max(dd, (peak - bal) / peak * 100 if peak > 0 else 100)
        rows.append((m, s0, bal - s0, bal, len(g), 100 * (g.pnl_usd > 0).mean(), dd))
    return rows


if __name__ == "__main__":
    s = config.load()
    st = Store(s.path("historical"))
    start = sys.argv[1] if len(sys.argv) > 1 else "2024-11-01"
    tfs = sys.argv[2:] or ["H4"]
    for tf in tfs:
        tr = run(tf, start, s, st)
        rows = monthly(tr)
        print(f"\n### {tf} from {start}: {len(tr)} trades, P/L ${tr.pnl_usd.sum():+.2f}, end ${500 + tr.pnl_usd.sum():.2f},"
              f" positive months {sum(1 for r in rows if r[2] > 0)}/{len(rows)}, max DD {max((r[6] for r in rows), default=0):.1f}%,"
              f" worst trade ${tr.pnl_usd.min():.2f}")
        if tf == "H4" or len(tfs) == 1:
            print("| Month | Start Balance | P/L | Return | End Balance | Available | Trades | Win % | Max DD |\n|---|---|---|---|---|---|---|---|---|")
            for m, s0, pl, end, n, w, dd in rows:
                print(f"| {m} | ${s0:.2f} | ${pl:+.2f} | {100 * pl / s0 if s0 > 0 else 0:+.1f}% | ${end:.2f} | ${end:.2f} | {n} | {w:.1f}% | {dd:.1f}% |")
