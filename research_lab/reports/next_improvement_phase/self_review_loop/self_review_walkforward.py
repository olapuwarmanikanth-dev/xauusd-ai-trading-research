"""Self-review loop, walk-forward simulation (research only, 2026-12-09). Item L of the master checklist.

Every month M the agent re-scores all 20 strategies using ONLY lab trades that had CLOSED before M (expanding window
from 2004-07) and sets the active list for month M. Rules are fixed in advance (no tuning on results):
  PROMOTE / KEEP  n >= 50 closed trades, exp R >= 0.10, t >= 2.0 on the whole history
                  AND exp R > 0 over the last 24 months (decay check)
  DEMOTE          any rule fails -> inactive next month (it can come back later when the rules pass again)
Trading: trades entered in month M by active strategies; ONE position at a time, 0.01 lot, $500 start, costs incl.
Benchmarks on the same path: static ALL20 and static E6_3. Risk limits are never changed by the loop.
Caveat: lab parameters were fitted on 2014-2021, so 2014-2021 is in-sample for the trades themselves; clean periods
are 2008-2013 (never seen) and 2022-2026. The first decision month is 2008-01 (3.5 years of history).
Usage: python self_review_walkforward.py"""
import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd
ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "reports/next_improvement_phase/training/multi_position"))
sys.path.insert(0, str(ROOT / "reports/next_improvement_phase/never_seen_2004_2013"))
from multi_position_study import run          # noqa: E402
from never_seen_eval import load_old          # noqa: E402
E6 = ["ema_stack_pullback H4", "ema_pullback H4", "atr_breakout H4"]
RULE = {"min_n": 50, "min_exp_r": 0.10, "min_t": 2.0, "recent_months": 24}

old = load_old()
new = pd.read_csv(ROOT / "reports/next_improvement_phase/strategy_validation/lab_trades_with_asof_regime.csv")
for c in ("entry_utc", "exit_utc"):
    new[c] = pd.to_datetime(new[c], utc=True, format="mixed")
cols = ["strategy", "entry_utc", "exit_utc", "direction", "entry", "stop", "target", "r", "pnl_usd", "year"]
t = pd.concat([old[cols], new[cols]], ignore_index=True).sort_values("entry_utc").reset_index(drop=True)
t["month"] = t.entry_utc.dt.tz_convert(None).dt.to_period("M")
t["split"] = np.where(t.year <= 2013, "clean_2008_13", np.where(t.year <= 2021, "insample_14_21", "clean_22_26"))

months = pd.period_range("2008-01", t.month.max(), freq="M")
active_log, keep = [], []
for m in months:
    cut = m.to_timestamp().tz_localize("UTC")
    hist = t[t.exit_utc < cut]
    act = []
    for s, g in hist.groupby("strategy"):
        r = g.r.to_numpy(float)
        if len(r) < RULE["min_n"]:
            continue
        tt = r.mean() / (r.std(ddof=1) / np.sqrt(len(r)))
        rec = g[g.exit_utc >= cut - pd.DateOffset(months=RULE["recent_months"])].r
        if r.mean() >= RULE["min_exp_r"] and tt >= RULE["min_t"] and len(rec) and rec.mean() > 0:
            act.append(s)
    active_log.append({"month": str(m), "active": sorted(act)})
    keep.append(t[(t.month == m) & t.strategy.isin(act)])
loop = pd.concat(keep, ignore_index=True)
base = t[t.month >= months[0]]
res = {"rule": RULE}
for name, tr in (("SELF_REVIEW", loop), ("STATIC_ALL20", base), ("STATIC_E6_3", base[base.strategy.isin(E6)])):
    r, d = run(tr.copy(), "ONE", None)
    d["yr"] = pd.to_datetime(d.x * 60, unit="s").dt.year
    bal, rows = 500.0, []
    for y, g in d.groupby("yr"):
        e = bal + g.pnl.cumsum().to_numpy(); pk = np.maximum.accumulate(np.r_[bal, e])[1:]
        p = float(g.pnl.sum())
        rows.append({"Year": int(y), "Start Balance": round(bal, 2), "P/L": round(p, 2), "Return %": round(p / bal * 100, 1),
                     "End Balance": round(bal + p, 2), "Trades": len(g), "Win %": round((g.pnl > 0).mean() * 100, 1),
                     "Max DD %": round(float(((pk - e) / pk).max() * 100), 1)})
        bal += p
    res[name] = {k: r[k] for k in ("trades", "final", "pf", "win%", "closed_max_dd%", "min_closed_equity", "years_positive", "by_split")}
    res[name]["yearly"] = rows
    pd.DataFrame(rows).to_csv(OUT / f"yearly_{name}.csv", index=False)
cnt = pd.Series([len(a["active"]) for a in active_log])
res["active_count"] = {"mean": round(float(cnt.mean()), 1), "min": int(cnt.min()), "max": int(cnt.max()),
                       "months_with_none": int((cnt == 0).sum())}
freq = pd.Series([s for a in active_log for s in a["active"]]).value_counts()
res["months_active_by_strategy"] = freq.to_dict()
(OUT / "active_by_month.json").write_text(json.dumps(active_log, indent=0), encoding="utf-8")
(OUT / "self_review_results.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
for k in ("SELF_REVIEW", "STATIC_ALL20", "STATIC_E6_3"):
    print(k, json.dumps({a: b for a, b in res[k].items() if a != "yearly"}))
print(res["active_count"]); print(freq.to_string())
print(pd.DataFrame(res["SELF_REVIEW"]["yearly"]).to_string(index=False))
