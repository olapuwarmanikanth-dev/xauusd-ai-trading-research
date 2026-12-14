"""AGENT 15 - Nested walk-forward (Step 4, 2026-12-07).

For each outer test year Y (chronological, rolling forward):
  fit window   = [fit_start, Y)          split into inner-train (first 75 %) and inner-validation (last 25 %)
  inner step   = optimise ONLY on inner-train (OOS lock enforced by the optimiser), then measure the chosen
                 parameters on inner-validation; if inner-validation expectancy <= 0 the window stays FLAT
                 (the nested decision "trade this config next year or not" is made without the test year)
  outer step   = the chosen parameters are run once on the unseen test year Y
Outer years stop before the locked splits (validation years are allowed as outer tests; OOS / forward are not).
`final_oos` (separate call) re-fits on [fit_start, lock start) with the same nested rule and evaluates ONCE on the
locked OOS + forward period; every view of locked data is recorded (window = 'final_oos').
Every window is appended to `walkforward_runs`; regime-specific results come from agent 13's causal labels."""

import json

import pandas as pd

from agents.optimization_agent import OptimizationAgent
from xr.db import now
from xr.guard import lock_start


class WalkForwardAgent:
    name = "walkforward"

    def __init__(self, settings, db, optimizer: OptimizationAgent = None):
        self.s, self.db = settings, db
        self.opt = optimizer or OptimizationAgent(settings, db)
        self.bt = self.opt.bt
        self.cfg = {"first_test": "2018-01-01", "step_months": 12, "inner_share": 0.75, "trials": 12,
                    **(settings.raw.get("walkforward") or {})}

    def _nested_fit(self, family, tf, a: pd.Timestamp, b: pd.Timestamp, trials: int) -> dict:
        cut = a + (b - a) * self.cfg["inner_share"]
        cut = pd.Timestamp(cut.date())
        o = self.opt.optimize(family, tf, trials, a.to_pydatetime(), cut.to_pydatetime())
        if not o.get("best_params"):
            return {"params": None, "inner_val": None, "trade": False, "inner_cut": str(cut.date())}
        iv = self.bt.run(family, o["best_params"], tf, cut.to_pydatetime(), b.to_pydatetime(), split="wf_inner",
                         save_trades=False)["metrics"]
        trade = (iv.get("expectancy_r") or -1) > 0 and iv.get("trades", 0) >= 10
        return {"params": o["best_params"], "inner_val": {k: iv.get(k) for k in ("trades", "expectancy_r",
                                                                                  "profit_factor")},
                "trade": trade, "inner_cut": str(cut.date())}

    def _record(self, family, tf, window, fa, fb, ta, tb, fit, metrics):
        self.db.insert("walkforward_runs", family=family, tf=tf, window=window, fit_start=str(fa.date()),
                       fit_end=str(fb.date()), test_start=str(ta.date()), test_end=str(tb.date()),
                       params_json=fit, metrics_json=metrics, added_utc=now())

    def run(self, family: str, tf: str, trials: int = None) -> dict:
        trials = trials or self.cfg["trials"]
        fa = pd.Timestamp(self.s.splits["train"][0])
        lock = pd.Timestamp(lock_start(self.s))
        years, total = [], []
        ta = pd.Timestamp(self.cfg["first_test"])
        while ta < lock:
            tb = min(ta + pd.DateOffset(months=int(self.cfg["step_months"])), lock)
            y = f"{ta:%Y-%m}"
            fit = self._nested_fit(family, tf, fa, ta, trials)
            m = {"trades": 0, "flat": True}
            if fit["trade"]:
                tr = self.bt.trades(family, fit["params"], tf, ta, tb)
                r = tr.r if len(tr) else pd.Series(dtype=float)
                m = {"trades": int(len(r)), "flat": False, "sum_r": round(float(r.sum()), 2),
                     "exp_r": round(float(r.mean()), 3) if len(r) else None}
                total.append(tr.assign(year=y))
            self._record(family, tf, f"wf{y}", fa, ta, ta, tb, fit, m)
            years.append({"year": y, **m, "inner_val": fit["inner_val"]})
            ta = tb
        all_tr = pd.concat(total, ignore_index=True) if total else pd.DataFrame(columns=["r", "entry_utc"])
        out = {"family": family, "tf": tf, "years": years,
               "traded_years": sum(1 for x in years if not x["flat"]),
               "positive_years": sum(1 for x in years if (x.get("sum_r") or 0) > 0),
               "total_trades": int(len(all_tr)),
               "exp_r": round(float(all_tr.r.mean()), 3) if len(all_tr) else None,
               "regimes": self._regimes(all_tr)}
        self.db.log(self.name, f"{family} {tf}: {json.dumps({k: out[k] for k in ('traded_years', 'positive_years', 'total_trades', 'exp_r')})}")
        return out

    def final_oos(self, family: str, tf: str, trials: int = None) -> dict:
        """One evaluation on locked data, AFTER the walk-forward; recorded so repeated peeking is visible."""
        trials = trials or self.cfg["trials"]
        fa, lock = pd.Timestamp(self.s.splits["train"][0]), pd.Timestamp(lock_start(self.s))
        views = self.db.query("SELECT COUNT(*) n FROM walkforward_runs WHERE family=? AND tf=? AND window='final_oos'",
                              (family, tf))[0]["n"]
        fit = self._nested_fit(family, tf, fa, lock, trials)
        end = pd.Timestamp.now().normalize()
        m = {"flat": True, "trades": 0, "previous_views": views}
        if fit["trade"]:
            tr = self.bt.trades(family, fit["params"], tf, lock, end)
            m = {"flat": False, "trades": int(len(tr)), "previous_views": views,
                 "exp_r": round(float(tr.r.mean()), 3) if len(tr) else None,
                 "sum_r": round(float(tr.r.sum()), 2) if len(tr) else 0.0}
        self._record(family, tf, "final_oos", fa, lock, lock, end, fit, m)
        return {"family": family, "tf": tf, "fit": fit, "locked_result": m}

    def _regimes(self, tr: pd.DataFrame) -> dict:
        if tr.empty:
            return {}
        try:
            from agents.regime_lab import RegimeLab
            lab = RegimeLab(self.s, self.db).labels()
        except Exception as e:                          # labels need real H4 data; report instead of failing
            return {"unavailable": f"{type(e).__name__}"}
        x = tr.sort_values("entry_utc").copy()
        x["entry_utc"] = pd.to_datetime(x.entry_utc, utc=True).astype("datetime64[us, UTC]")
        lab = lab.assign(avail=lab.avail.astype("datetime64[us, UTC]"))
        x = pd.merge_asof(x, lab[["avail", "trend", "vol"]], left_on="entry_utc", right_on="avail")
        return {f"{a}/{b}": {"trades": int(len(g)), "exp_r": round(float(g.r.mean()), 3)}
                for (a, b), g in x.groupby(["trend", "vol"])}
