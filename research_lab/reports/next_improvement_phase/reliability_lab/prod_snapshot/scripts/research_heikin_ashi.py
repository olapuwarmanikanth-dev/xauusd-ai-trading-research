"""Operator 2026-12-05: Heikin Ashi colour, always in the market. Green HA candle closes -> BUY at the next bar's
open, red -> SELL (stop and reverse; no SL / TP - none was given). Variant: the colour must repeat on `confirm`
candles. Timeframes M5..D1, 2014-01 .. data end. Costs: spread = max(bar spread, floor) at entry/exit, slippage on
both sides; 0.01 lot ($1 per $1); $500 account.   python scripts/research_heikin_ashi.py
Output: reports/rankings/heikin_ashi.md"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from xr import config  # noqa: E402
from xr.data.store import Store  # noqa: E402
from xr.metrics import summary, yearly_table  # noqa: E402

TFS = ["M5", "M15", "H1", "H4", "D1"]
START = "2014-01-01"


def ha_colour(df):
    hc = ((df.open + df.high + df.low + df.close) / 4).to_numpy()
    ho = np.empty(len(hc))
    ho[0] = (df.open.iat[0] + df.close.iat[0]) / 2
    for i in range(1, len(hc)):
        ho[i] = (ho[i - 1] + hc[i - 1]) / 2
    return np.sign(hc - ho).astype(int)


def trades(df, confirm, s):
    c = s["costs"]
    col = ha_colour(df)
    if confirm > 1:                                   # colour held for `confirm` closed candles
        run = pd.Series(col).groupby((pd.Series(col) != pd.Series(col).shift()).cumsum()).cumcount() + 1
        want = np.where(run.to_numpy() >= confirm, col, 0)
    else:
        want = col
    o = df.open.to_numpy()
    spr = np.maximum(df.spread.to_numpy() / 100.0, c["spread_floor"])
    t = df.time.to_numpy()
    out, pos, e, et = [], 0, 0.0, None
    for i in range(len(df) - 1):
        w = want[i]
        if w == 0 or w == pos:
            continue
        j = i + 1                                     # act at the next bar's open (the colour is known at close)
        if pos != 0:                                  # close the open trade
            px = o[j] - c["slippage_entry"] if pos == 1 else o[j] + spr[j] + c["slippage_entry"]
            out.append({"entry_utc": et, "exit_utc": t[j], "direction": pos, "pnl_usd": (px - e) * pos, "r": np.nan})
        pos = w
        e = o[j] + spr[j] + c["slippage_entry"] if pos == 1 else o[j] - c["slippage_entry"]
        et = t[j]
    f = pd.DataFrame(out)
    if not f.empty:
        f["entry_utc"] = pd.to_datetime(f.entry_utc, utc=True)
        f["exit_utc"] = pd.to_datetime(f.exit_utc, utc=True)
    return f


def main():
    s = config.load()
    st = Store(s.path("historical"))
    sp = s.splits
    lines = ["# Heikin Ashi colour - always in the market (green = BUY, red = SELL, reverse on colour change)", "",
             f"{START} .. data end, $500, 0.01 lot, spread floor ${s['costs']['spread_floor']} + slippage "
             f"${s['costs']['slippage_entry']} each side. No SL / TP.", "",
             "| TF | Confirm | Trades | Net $ | PF | Win % | Max DD % | Train $ | Validation $ | OOS $ | 2026 $ | All 3 splits + |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    tables = []
    for tf in TFS:
        df = st.read(tf, START)
        for confirm in (1, 2):
            tr = trades(df, confirm, s)
            m = summary(tr, s["account"]["start_balance"])
            seg = {k: round(float(tr[(tr.exit_utc >= pd.Timestamp(a, tz="UTC")) & (tr.exit_utc < pd.Timestamp(b, tz="UTC"))]
                                     .pnl_usd.sum()), 2) for k, (a, b) in sp.items()}
            ok = all(seg[k] > 0 for k in ("train", "validation", "oos"))
            lines.append(f"| {tf} | {confirm} | {m['trades']} | {m['net_profit']:+.2f} | {m['profit_factor']} | "
                         f"{m['win_rate']} | {m['max_dd_pct']} | {seg['train']:+.2f} | {seg['validation']:+.2f} | "
                         f"{seg['oos']:+.2f} | {seg['forward']:+.2f} | {'YES' if ok else '-'} |")
            tables.append((tf, confirm, yearly_table(tr, s["account"]["start_balance"])))
            print(tf, confirm, m["trades"], m["net_profit"], m["profit_factor"], seg, flush=True)
    for tf, confirm, rows in tables:
        lines += ["", f"## {tf}, confirm {confirm}", "",
                  "| Year | Start Balance | P/L | Return | End Balance | Available | Trades | Win % | Max DD |",
                  "|---|---|---|---|---|---|---|---|---|"]
        lines += [f"| {r['year']} | ${r['start']:.2f} | ${r['pnl']:+.2f} | {r['return_pct']}% | ${r['end']:.2f} | "
                  f"${r['end']:.2f} | {r['trades']} | {r['win_pct']}% | {r['max_dd_pct']}% |" for r in rows]
    out = s.path("reports") / "rankings" / "heikin_ashi.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
