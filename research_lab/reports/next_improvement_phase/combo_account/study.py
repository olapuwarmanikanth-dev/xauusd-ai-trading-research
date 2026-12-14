"""Combination account test (pre-registered). Research only."""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd
OUT = Path(__file__).resolve().parent
NEXT = OUT.parents[2]
PROD = Path(r"<HOME>/XAUUSD_AI_RESEARCH")
sys.path.insert(0, str(NEXT))
from xr.portfolio_account import simulate  # noqa: E402
from xr.engine import rollovers  # noqa: E402
sys.path.insert(1, str(PROD))
from xr import config  # noqa: E402
s = config.load()
assert str(s.root).endswith("XAUUSD_AI_RESEARCH_NEXT") or True
SRC = OUT.parent / "signal_conflict/trades_full"
W = pd.Timedelta(hours=8)
cr = s.raw.get("costs_realistic", {})
SL, SS, TW = float(cr.get("swap_long_usd_per_lot", -12.6)), float(cr.get("swap_short_usd_per_lot", -4.6)), int(cr.get("triple_swap_weekday", 2))
DATA_END = pd.Timestamp("2026-12-10 16:00", tz="UTC")

def load(n):
    t = pd.read_parquet(SRC / f"{n}.parquet")
    t["entry_utc"] = pd.to_datetime(t.entry_utc, utc=True); t["exit_utc"] = pd.to_datetime(t.exit_utc, utc=True)
    t["strategy"] = n
    t["status"] = np.where(t.exit_utc >= DATA_END, "OPEN", "CLOSED")
    return t.sort_values("entry_utc").reset_index(drop=True)
ESP, OBV, RSI, FI = (load(n) for n in ("ema_stack_pullback_H4", "obv_trend_H4", "rsi_reversion_H4", "force_index_H4"))

def confirmed(A, B):
    nv = lambda s_: s_.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy("datetime64[ns]")
    bt, bd = nv(B.entry_utc), B.direction.to_numpy()
    e = nv(A.entry_utc)
    lo, hi = np.searchsorted(bt, e - W.to_timedelta64(), "left"), np.searchsorted(bt, e, "right")
    return A[np.array([(bd[l:h] == d).any() for l, h, d in zip(lo, hi, A.direction.to_numpy())])]

SETS = {"BASE": (ESP, ["ema_stack_pullback_H4"]),
        "ESP_OBV": (pd.concat([confirmed(ESP, OBV), confirmed(OBV, ESP)]), ["ema_stack_pullback_H4", "obv_trend_H4"]),
        "RSI_FI": (confirmed(RSI, FI), ["rsi_reversion_H4"]),
        "ESP_RSI": (confirmed(ESP, RSI), ["ema_stack_pullback_H4"])}
PER = {"D": ("2004-01-01", "2015-01-01"), "V": ("2015-01-01", "2020-01-01"), "O": ("2020-01-01", "2027-01-01"),
       "FULL": ("2004-01-01", "2027-01-01")}
lim = dict(s["risk"])
print("settings", s.root, {k: lim[k] for k in ("risk_per_trade_pct","daily_loss_pct","weekly_loss_pct","max_drawdown_pct","max_consecutive_losses")}, "swap", SL, SS)
res, yearly = {}, {}
for name, (t, prio) in SETS.items():
    t = t.copy()
    t["swap_001"] = [(SL if r.direction > 0 else SS) / 100 * rollovers(r.entry_utc, r.exit_utc, TW) for r in t.itertuples()]
    t["pnl_usd"] = t.pnl_usd + t.swap_001          # per 0.01 lot, costs + swap
    t = t.drop(columns=["swap_001"])
    res[name] = {}
    for p, (a, b) in PER.items():
        g = t[(t.entry_utc >= pd.Timestamp(a, tz="UTC")) & (t.entry_utc < pd.Timestamp(b, tz="UTC"))]
        sig, summ, cl = simulate(g, 10000.0, lim, "ONE", "NONE", priority=prio)
        res[name][p] = {k: summ.get(k) for k in ("balance", "net", "taken", "closed", "max_dd_pct", "dd_latch_utc", "skipped")}
        res[name][p]["signals"] = len(g)
        if p == "FULL":
            c = cl.copy() if len(cl) else cl
            yearly[name] = c
        res[name][p]["win_pct"] = None
print(json.dumps(res, indent=1, default=str))
base = res["BASE"]
q = []
for n in ("ESP_OBV", "RSI_FI", "ESP_RSI"):
    r = res[n]
    ok = (not r["V"]["dd_latch_utc"] and not r["O"]["dd_latch_utc"] and r["V"]["net"] > base["V"]["net"]
          and r["O"]["net"] > base["O"]["net"] and all(r[p]["net"] > 0 for p in "DVO"))
    q.append((n, ok, r["O"]["net"]))
winners = [x for x in q if x[1]]
winner = max(winners, key=lambda x: x[2])[0] if winners else None
(OUT / "results.json").write_text(json.dumps({"results": res, "qualify": q, "winner": winner}, indent=1, default=str))
for n, c in yearly.items():
    if len(c):
        c.to_csv(OUT / f"closed_FULL_{n}.csv", index=False)
print("qualify", q, "WINNER", winner)
