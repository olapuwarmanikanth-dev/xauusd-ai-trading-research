"""CAPITAL-FIT RESEARCH (operator decision 2026-12-09: option (a) as a LIMITED research experiment).
Two SEPARATE virtual PAPER scenarios, A = $2,500 and B = $10,000, identical policy:
  - E6 trades (ema_stack_pullback H4, ema_pullback H4, atr_breakout H4), ONE position at a time, lab engine trades
    (2004-13 never-seen + 2014-26), P/L scales linearly from the stored 0.01-lot P/L.
  - size = RiskEngine.lots_for (the production function): 1 % of equity, rounded DOWN to the 0.01 step; below the
    broker minimum lot -> SKIP (never rounded up).
  - production halts: daily loss 3 %, weekly loss 6 %, 4 consecutive losses -> 24 h pause, max drawdown 15 % ->
    HARD LATCH (trading stops for good, never reset). A second run without the latch is DIAGNOSTIC only.
  - Each period also restarts from the scenario capital (never-seen 2004-13, train 2014-21, validation 2022-23,
    OOS 2024-25, forward 2026) so one bad period does not hide the next.
Results of B must NOT be read as suitability for a $2,500 account. Nothing here changes production."""
import json, sys, tempfile
from pathlib import Path
import numpy as np
import pandas as pd
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "reports/next_improvement_phase/never_seen_2004_2013"))
from xr import config                          # noqa: E402
from xr.broker import load_spec                # noqa: E402
from xr.db import DB                           # noqa: E402
from xr.risk import RiskEngine                 # noqa: E402
OUT = Path(__file__).parent
E6 = ["ema_stack_pullback H4", "ema_pullback H4", "atr_breakout H4"]
s = config.load()
spec = load_spec(ROOT / "data/context/broker_spec.json")
risk = RiskEngine(s, spec, DB(Path(tempfile.mkdtemp()) / "c.sqlite3"), mode="paper", control_dir=Path(tempfile.mkdtemp()))
L = s["risk"]


def load():
    from never_seen_eval import load_old           # noqa: E402  (the 2004-13 loader used by every study)
    old = load_old()
    new = pd.read_csv(ROOT / "reports/next_improvement_phase/strategy_validation/lab_trades_with_asof_regime.csv")
    for c in ("entry_utc", "exit_utc"):
        new[c] = pd.to_datetime(new[c], utc=True, format="mixed")
    t = pd.concat([old[old.strategy.isin(E6)], new[new.strategy.isin(E6)]], ignore_index=True)
    t = t.sort_values("entry_utc")
    rows, busy = [], None
    for r in t.itertuples():                       # ONE position, same rule as every E6 study
        if busy is not None and r.entry_utc < busy:
            continue
        rows.append(r); busy = r.exit_utc
    t = pd.DataFrame(rows)
    y = t.entry_utc.dt.year
    t["period"] = np.select([y <= 2013, y <= 2021, y <= 2023, y <= 2025], ["never_seen_2004_13", "train_2014_21",
                            "validation_2022_23", "oos_2024_25"], "forward_2026")
    return t


def run(t, capital, latch=True, eng=None):
    eng = eng or risk
    eq, peak, streak, pause_until, latched = capital, capital, 0, None, None
    day, wk, day_eq, wk_eq = None, None, capital, capital
    out = []
    for r in t.itertuples():
        d, w = r.entry_utc.normalize(), r.entry_utc.tz_convert(None).to_period("W")
        if d != day:
            day, day_eq = d, eq
        if w != wk:
            wk, wk_eq = w, eq
        why = None
        if latched is not None:
            why = "dd_latch"
        elif (day_eq - eq) / day_eq * 100 >= L["daily_loss_pct"]:
            why = "daily_loss"
        elif (wk_eq - eq) / wk_eq * 100 >= L["weekly_loss_pct"]:
            why = "weekly_loss"
        elif pause_until is not None and r.entry_utc < pause_until:
            why = "streak_pause"
        lots = 0.0
        if why is None:
            lots, _ = eng.lots_for(r.entry, r.stop, eq)
            if lots <= 0:
                why = "below_min_lot"
        if why:
            out.append({"entry_utc": r.entry_utc, "period": r.period, "taken": False, "why": why, "r": r.r,
                        "lots": 0.0, "pnl": 0.0, "equity": eq}); continue
        pnl = r.pnl_usd * lots / 0.01
        eq += pnl
        peak = max(peak, eq)
        streak = streak + 1 if pnl < 0 else 0
        if streak >= L["max_consecutive_losses"]:
            pause_until, streak = r.exit_utc + pd.Timedelta(hours=L["pause_hours_after_streak"]), 0
        if latch and (peak - eq) / peak * 100 >= L["max_drawdown_pct"] and latched is None:
            latched = r.exit_utc
        out.append({"entry_utc": r.entry_utc, "period": r.period, "taken": True, "why": "", "r": r.r, "lots": lots,
                    "pnl": pnl, "equity": eq})
    return pd.DataFrame(out), latched


def summary(o, capital):
    tk = o[o.taken]
    eq = pd.concat([pd.Series([capital]), tk.equity], ignore_index=True)
    pk = eq.cummax()
    return {"start": capital, "end": round(float(eq.iloc[-1]), 2), "net": round(float(eq.iloc[-1] - capital), 2),
            "trades": int(len(tk)), "signals": int(len(o)), "skipped": o[~o.taken].why.value_counts().to_dict(),
            "skipped_r_sum": round(float(o[~o.taken].r.sum()), 2), "win_pct": round(float((tk.pnl > 0).mean() * 100), 1) if len(tk) else None,
            "max_dd_pct": round(float(((pk - eq) / pk).max() * 100), 1), "median_lots": float(tk.lots.median()) if len(tk) else 0}


def yearly(o, capital):
    rows, bal = [], capital
    for y, g in o.groupby(o.entry_utc.dt.year):
        tk = g[g.taken]
        start = bal
        eq = pd.concat([pd.Series([start]), tk.equity], ignore_index=True)
        pk = eq.cummax()
        bal = float(eq.iloc[-1])
        rows.append({"Year": f"{y}*" if y == 2026 else y, "Start Balance": round(start, 2), "P/L": round(bal - start, 2),
                     "Return %": round((bal - start) / start * 100, 1), "End Balance": round(bal, 2),
                     "Available": round(bal, 2), "Trades": len(tk),
                     "Win %": round(float((tk.pnl > 0).mean() * 100), 1) if len(tk) else 0,
                     "Max DD %": round(float(((pk - eq) / pk).max() * 100), 1),
                     "Skipped (min lot)": int((g.why == "below_min_lot").sum()), "Skipped (halts)": int(((~g.taken) & (g.why != "below_min_lot")).sum())})
    return pd.DataFrame(rows)


t = load()
res = {"policy": "1 % risk, RiskEngine.lots_for, min lot skip, production halts, 15 % DD hard latch", "scenarios": {}}
for name, cap in (("A_2500", 2500.0), ("B_10000", 10000.0)):
    sc = {}
    for p, g in t.groupby("period", sort=False):
        o, lat = run(g, cap, latch=True)
        o2, _ = run(g, cap, latch=False)
        sc[p] = {"with_latch": {**summary(o, cap), "latch_utc": str(lat) if lat is not None else None},
                 "no_latch_diagnostic": summary(o2, cap)}
    cont = t[t.entry_utc >= pd.Timestamp("2014-01-01", tz="UTC")]
    o, lat = run(cont, cap, latch=True)
    o2, _ = run(cont, cap, latch=False)
    sc["continuous_2014_26"] = {"with_latch": {**summary(o, cap), "latch_utc": str(lat) if lat is not None else None},
                                "no_latch_diagnostic": summary(o2, cap)}
    yearly(o2, cap).to_csv(OUT / f"capital_fit_{name}_yearly_nolatch.csv", index=False)
    yearly(o, cap).to_csv(OUT / f"capital_fit_{name}_yearly_latch.csv", index=False)
    o2.to_csv(OUT / f"capital_fit_{name}_trades_nolatch.csv", index=False)
    res["scenarios"][name] = sc
# COUNTERFACTUAL "smaller position" (diagnostic, not a policy change): same rules at 0.5 % risk per trade.
import dataclasses                                                                  # noqa: E402
half = RiskEngine(s, spec, DB(Path(tempfile.mkdtemp()) / "h.sqlite3"), mode="paper", control_dir=Path(tempfile.mkdtemp()))
half.limits = dataclasses.replace(half.limits, risk_per_trade_pct=0.5)
res["smaller_position_0_5pct_diagnostic"] = {}
for name, cap in (("A_2500", 2500.0), ("B_10000", 10000.0)):
    sc = {}
    for p, g in t.groupby("period", sort=False):
        o, lat = run(g, cap, latch=True, eng=half)
        sc[p] = {**summary(o, cap), "latch_utc": str(lat) if lat is not None else None}
    cont = t[t.entry_utc >= pd.Timestamp("2014-01-01", tz="UTC")]
    o, lat = run(cont, cap, latch=True, eng=half)
    sc["continuous_2014_26"] = {**summary(o, cap), "latch_utc": str(lat) if lat is not None else None}
    yearly(o, cap).to_csv(OUT / f"capital_fit_{name}_half_risk_yearly_latch.csv", index=False)
    res["smaller_position_0_5pct_diagnostic"][name] = sc
(OUT / "capital_fit_result.json").write_text(json.dumps(res, indent=1, default=str))
for n, sc in res["smaller_position_0_5pct_diagnostic"].items():
    print("== 0.5% ", n)
    for p, a in sc.items():
        print(f"{p:22s} net {a['net']:>9} tr {a['trades']:>4}/{a['signals']:<4} dd {a['max_dd_pct']:>5} latch {a['latch_utc']} skip {a['skipped']}")
for n, sc in res["scenarios"].items():
    print("==", n)
    for p, v in sc.items():
        a, b = v["with_latch"], v["no_latch_diagnostic"]
        print(f"{p:22s} latch: net {a['net']:>9} tr {a['trades']:>4}/{a['signals']:<4} dd {a['max_dd_pct']:>5} latch {a['latch_utc']} | nolatch net {b['net']:>9} dd {b['max_dd_pct']:>5} skip {b['skipped']}")
