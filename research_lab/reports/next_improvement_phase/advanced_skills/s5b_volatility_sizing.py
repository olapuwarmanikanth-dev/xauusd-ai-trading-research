"""Volatility-aware risk, full evaluation (research only, 2026-12-09). PRE-REGISTERED before running.
Account: $2,500, 1 % risk per trade (the new production paper setup), ONE position, E6_3 lab trades (costs included),
lots = floor(equity * pct / (stop distance + $0.30 costs) / $1 per 0.01) x 0.01; < 0.01 -> trade skipped (min lot).
Variants (vol = as-of regime label; 2004-13 labels from xr.regime.classify, avail = bar close):
  BASE       1 % always
  SKIP_HIGH  no entry when vol = high
  HALF_HIGH  0.5 % risk when vol = high (min-lot rule still applies)
Periods: 2004-13 (never seen), train 2014-21, validation 2022-23, OOS 2024-25, forward 2026 - each starts at $2,500.
Metrics: net $, max DD, MC P(max DD > 30 %) (2,000 bootstraps of per-trade % returns, whole 2004-26), opportunity
cost = P/L of the BASE trades that the variant removed / reduced.
ACTIVATE a variant only if: net >= BASE in >= 3 of the 4 independent periods (2004-13, validation, OOS, forward)
AND whole-period max DD lower AND MC P(DD > 30 %) lower. Usage: python s5b_volatility_sizing.py"""
import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd
ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "reports/next_improvement_phase/never_seen_2004_2013"))
from never_seen_eval import load_old    # noqa: E402
from xr import config, regime           # noqa: E402
from xr.data.store import Store         # noqa: E402
E6 = ["ema_stack_pullback H4", "ema_pullback H4", "atr_breakout H4"]
s = config.load()
h4 = Store(s.path("historical")).read("H4", "2002-01-01", "2014-01-01")
lab = regime.classify(h4); lab["avail"] = lab.time + pd.Timedelta(hours=4)
old = load_old(); old = old[old.strategy.isin(E6)].sort_values("entry_utc")
old = pd.merge_asof(old, lab[["avail", "vol"]].sort_values("avail"), left_on="entry_utc", right_on="avail")
old["period"] = "2004_13"
new = pd.read_csv(ROOT / "reports/next_improvement_phase/strategy_validation/lab_trades_with_asof_regime.csv")
new = new[new.strategy.isin(E6)].copy()
for c in ("entry_utc", "exit_utc"):
    new[c] = pd.to_datetime(new[c], utc=True, format="mixed")
new["period"] = new.split
cols = ["entry_utc", "exit_utc", "entry", "stop", "pnl_usd", "vol", "period"]
t = pd.concat([old[cols], new[cols]], ignore_index=True).sort_values("entry_utc").reset_index(drop=True)
t["dist"] = (t.entry - t.stop).abs() + 0.30


def sim(g, variant, start=2500.0):
    eq, busy, out = start, None, []
    for r in g.itertuples():
        if busy is not None and r.entry_utc < busy:
            continue
        pct = 1.0
        if r.vol == "high":
            if variant == "SKIP_HIGH":
                continue
            if variant == "HALF_HIGH":
                pct = 0.5
        units = int(np.floor(eq * pct / 100 / r.dist + 1e-9))
        if units < 1:
            continue
        pnl = r.pnl_usd * units
        out.append((r.entry_utc, pnl, pnl / eq, units, r.vol))
        eq += pnl
        busy = r.exit_utc
    d = pd.DataFrame(out, columns=["t", "pnl", "ret", "units", "vol"])
    e = start + d.pnl.cumsum(); pk = e.cummax().clip(lower=start)
    return {"trades": len(d), "net": round(float(d.pnl.sum()), 2), "final": round(float(e.iloc[-1]), 2) if len(d) else start,
            "max_dd%": round(float(((pk - e) / pk).max() * 100), 1) if len(d) else 0.0,
            "pf": round(float(d.pnl[d.pnl > 0].sum() / -d.pnl[d.pnl < 0].sum()), 3) if (d.pnl < 0).any() else None}, d


def mc(d, n=2000, rng=np.random.default_rng(9)):
    r = d.ret.to_numpy(); hit = 0
    for _ in range(n):
        e = np.cumprod(1 + rng.choice(r, len(r))); pk = np.maximum.accumulate(np.r_[1, e])[1:]
        hit += ((pk - e) / pk).max() > 0.30
    return round(hit / n, 3)


res = {"vol_counts": t.vol.value_counts().to_dict()}
whole = {}
for v in ("BASE", "SKIP_HIGH", "HALF_HIGH"):
    res[v] = {p: sim(t[t.period == p], v)[0] for p in ("2004_13", "train", "validation", "oos", "forward")}
    w, d = sim(t, v)
    whole[v] = d
    res[v]["WHOLE_2004_26"] = {**w, "mc_P(dd>30%)": mc(d)}
for v in ("SKIP_HIGH", "HALF_HIGH"):
    ind = ["2004_13", "validation", "oos", "forward"]
    wins = sum(res[v][p]["net"] >= res["BASE"][p]["net"] for p in ind)
    b = whole["BASE"]
    opp = float(b[b.vol == "high"].pnl.sum())
    res[v]["periods_net_ge_base"] = f"{wins}/4"
    res[v]["opportunity_cost_base_high_vol_pnl"] = round(opp, 2)
    res[v]["ACTIVATE"] = bool(wins >= 3 and res[v]["WHOLE_2004_26"]["max_dd%"] < res["BASE"]["WHOLE_2004_26"]["max_dd%"]
                              and res[v]["WHOLE_2004_26"]["mc_P(dd>30%)"] < res["BASE"]["WHOLE_2004_26"]["mc_P(dd>30%)"])
(OUT / "s5b_volatility_sizing.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
for v in ("BASE", "SKIP_HIGH", "HALF_HIGH"):
    print(v, {p: (x["net"], x["max_dd%"], x["trades"]) for p, x in res[v].items() if isinstance(x, dict)},
          {k: res[v][k] for k in ("periods_net_ge_base", "opportunity_cost_base_high_vol_pnl", "ACTIVATE") if k in res[v]},
          "MC", res[v]["WHOLE_2004_26"]["mc_P(dd>30%)"])
