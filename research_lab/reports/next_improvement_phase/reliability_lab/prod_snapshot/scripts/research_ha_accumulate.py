"""Operator 2026-12-05 (RESEARCH ONLY - unlimited position adding is forbidden for live use): every closed green
Heikin Ashi candle opens one more 0.01 BUY, every red one opens one more 0.01 SELL, at the next bar's open; nothing
is ever closed. Monthly equity for the last 2 years per timeframe, $500 start.
Model: BUY at ask, SELL at bid; equity = $500 + floating P/L (buys valued at bid, sells at ask); hedged lots need
no margin, net lots need price x 1 oz / 100 (1:100) per 0.01 lot; stop-out when margin level < 50 % (or equity
<= 0) -> everything closed at that bar, account finished. Swap is NOT included (it would add losses).
    python scripts/research_ha_accumulate.py      -> reports/rankings/ha_accumulate_2y.md"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_heikin_ashi import ha_colour  # noqa: E402
from xr import config  # noqa: E402
from xr.data.store import Store  # noqa: E402

TFS = ["M5", "M15", "H1", "H4", "D1"]
START, LEV, STOP_OUT = "2024-11-01", 100.0, 0.50


def run(df, s):
    c = s["costs"]
    col = ha_colour(df)
    o, cl = df.open.to_numpy(), df.close.to_numpy()
    spr = np.maximum(df.spread.to_numpy() / 100.0, c["spread_floor"])
    month = df.time.dt.strftime("%Y-%m").to_numpy()
    start = s["account"]["start_balance"]
    nb = ns = 0
    eb = es = 0.0
    rows, cur, dead = {}, None, None
    peak = start
    for i in range(len(df)):
        if i > 0 and col[i - 1] != 0 and dead is None:            # signal of the previous closed bar -> this open
            if col[i - 1] > 0:
                nb, eb = nb + 1, eb + o[i] + spr[i] + c["slippage_entry"]
            else:
                ns, es = ns + 1, es + o[i] - c["slippage_entry"]
        bid, ask = cl[i], cl[i] + spr[i]
        eq = start + (nb * bid - eb) + (es - ns * ask) if dead is None else dead[1]
        margin = abs(nb - ns) * cl[i] / LEV
        m = month[i]
        if m != cur:
            rows[m] = {"start": eq, "added": 0, "dd": 0.0}
            cur = m
        r = rows[m]
        r["added"] += int(i > 0 and col[i - 1] != 0 and dead is None)
        peak = max(peak, eq)
        r["dd"] = max(r["dd"], (peak - eq) / peak * 100 if peak > 0 else 100.0)
        r.update(end=eq, buys=nb, sells=ns, free=eq - margin, margin=margin)
        if dead is None and (eq <= 0 or (margin > 0 and eq / margin < STOP_OUT)):
            dead = (str(df.time.iat[i]), eq)
            r["stop_out"] = dead[0]
    return rows, dead


def main():
    s = config.load()
    st = Store(s.path("historical"))
    out = ["# Heikin Ashi: add 0.01 BUY on green, 0.01 SELL on red, never close (RESEARCH ONLY)", "",
           f"From {START}, $500, 1:100, stop-out at margin level 50 %, swap not included.", "",
           "| TF | Positions opened | Final buys / sells | End equity | Stop-out |", "|---|---|---|---|---|"]
    detail = []
    for tf in TFS:
        df = st.read(tf, START)
        rows, dead = run(df, s)
        last = list(rows.values())[-1]
        out.append(f"| {tf} | {sum(r['added'] for r in rows.values())} | {last['buys']} / {last['sells']} | "
                   f"${last['end']:.2f} | {dead[0] if dead else 'no'} |")
        detail += ["", f"## {tf}", "",
                   "| Month | Start Equity | P/L | Return | End Equity | Available (free margin) | Positions added | "
                   "Open buys / sells | Max DD |", "|---|---|---|---|---|---|---|---|---|"]
        for m, r in rows.items():
            ret = f"{100 * (r['end'] - r['start']) / r['start']:+.1f}%" if r["start"] > 0 else "-"
            detail.append(f"| {m} | ${r['start']:.2f} | ${r['end'] - r['start']:+.2f} | {ret} | ${r['end']:.2f} | "
                          f"${r['free']:.2f} | {r['added']} | {r['buys']} / {r['sells']} | {r['dd']:.1f}% |"
                          + (f" STOP-OUT {r['stop_out']}" if r.get("stop_out") else ""))
        print(tf, out[-1], flush=True)
    p = s.path("reports") / "rankings" / "ha_accumulate_2y.md"
    p.write_text("\n".join(out + detail), encoding="utf-8")
    print(p)


if __name__ == "__main__":
    main()
