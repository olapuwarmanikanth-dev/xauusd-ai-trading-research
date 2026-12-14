"""AGENT 7 - Risk & validation. A strategy configuration passes only if EVERY predefined rule in
settings [validation] holds: out-of-sample, yearly walk-forward consistency, Monte Carlo, drawdown, profit factor,
expectancy, cost stress (spread / slippage x2), monthly consistency, parameter stability. Regime analysis is
reported. Failures go to failed_strategies with the reasons."""

import uuid

import numpy as np
import pandas as pd

from agents.backtest_agent import BacktestAgent
from agents.optimization_agent import space_for
from xr import indicators as ind
from xr.db import now


def monte_carlo(pnl: np.ndarray, start: float, runs: int = 1000, seed: int = 7) -> dict:
    if len(pnl) == 0:
        return {"p5_net": None, "p95_max_dd_pct": None}
    rng = np.random.default_rng(seed)
    nets, dds = [], []
    for _ in range(runs):
        s = rng.choice(pnl, size=len(pnl), replace=True)
        eq = start + np.cumsum(s)
        peak = np.maximum.accumulate(np.concatenate([[start], eq]))[1:]
        nets.append(s.sum())
        dds.append(np.nanmax(np.where(peak > 0, (peak - eq) / peak, 1.0)) * 100)
    return {"p5_net": round(float(np.percentile(nets, 5)), 2), "p50_net": round(float(np.percentile(nets, 50)), 2),
            "p95_max_dd_pct": round(float(np.percentile(dds, 95)), 1)}


def regimes(tr: pd.DataFrame, store, tf: str = "H4") -> dict:
    """Expectancy (R) by volatility tercile (ATR, ranked within year) and by H4 trend (EMA50 slope)."""
    if tr.empty:
        return {}
    bars = store.read(tf, tr.entry_utc.min() - pd.Timedelta(days=400), tr.exit_utc.max())
    if bars.empty:
        return {}
    bars["atr"] = ind.atr(bars)
    # causal volatility rank (Step 1 fix): ATR% among the PREVIOUS 500 bars only - the old version ranked within the
    # calendar year and so used later months of the same year
    bars["vol_rank"] = (bars.atr / bars.close).rolling(500, min_periods=100).apply(
        lambda w: (w[:-1] < w[-1]).mean(), raw=True)
    bars["trend"] = np.sign(ind.ema(bars.close, 50).diff(5))
    bars["avail"] = bars.time + pd.Timedelta(hours=4)
    lab = pd.merge_asof(tr.sort_values("entry_utc"), bars[["avail", "atr", "trend", "vol_rank"]], left_on="entry_utc",
                        right_on="avail")
    lab["vol"] = pd.cut(lab.vol_rank, [-0.01, 1 / 3, 2 / 3, 1.01], labels=["low", "mid", "high"]).astype(str)
    lab["with_trend"] = np.where(lab.trend * lab.direction > 0, "with H4 trend", "against H4 trend")
    out = {}
    for col in ("vol", "with_trend"):
        g = lab.groupby(col, observed=True).r
        out[col] = {str(k): {"trades": int(v.count()), "expectancy_r": round(float(v.mean()), 3)} for k, v in g}
    return out


class ValidationAgent:
    name = "validation"

    def __init__(self, settings, db, backtester: BacktestAgent = None):
        self.s, self.db = settings, db
        self.bt = backtester or BacktestAgent(settings, db)

    def validate(self, family: str, params: dict, tf: str, strategy_version_id=None, stability_samples: int = 4):
        v, sp = self.s["validation"], self.s.splits
        res = {k: self.bt.run(family, params, tf, *sp[k], split=k, strategy_version_id=strategy_version_id)
               for k in ("train", "validation", "oos")}
        m = {k: r["metrics"] for k, r in res.items()}
        stress = self.bt.run(family, params, tf, sp["validation"][0], sp["oos"][1], split="stress",
                             spread_mult=2.0, slip_mult=2.0, save_trades=False)["metrics"]
        all_tr = self.bt.trades(family, params, tf, sp["train"][0], sp["oos"][1])
        years = all_tr.groupby(all_tr.exit_utc.dt.year).pnl_usd.sum() if not all_tr.empty else pd.Series(dtype=float)
        wf_share = float((years > 0).mean()) if len(years) else 0.0
        mc = monte_carlo(all_tr.pnl_usd.to_numpy(), self.s["account"]["start_balance"], v["mc_runs"])
        # parameter stability: small random perturbations of the chosen parameters, train expectancy > 0
        rng, space, ok = np.random.default_rng(1), space_for(family), 0
        for _ in range(stability_samples):
            q = dict(params)
            for k, (t, lo, hi) in space.items():
                if k in q:
                    q[k] = q[k] + rng.normal(0, 0.1) * (hi - lo)
                    q[k] = int(round(min(max(q[k], lo), hi))) if t == "int" else round(min(max(q[k], lo), hi), 3)
            try:
                mm = self.bt.run(family, q, tf, *sp["train"], split="stability", save_trades=False)["metrics"]
                ok += (mm.get("expectancy_r") or -1) > 0
            except ValueError:
                pass
        stab = ok / stability_samples if stability_samples else 1.0

        def pf(x):
            return x.get("profit_factor") or 0.0

        def er(x):
            return x.get("expectancy_r") if x.get("expectancy_r") is not None else -1.0

        checks = {
            "min_trades_train": m["train"].get("trades", 0) >= v["min_trades_train"],
            "pf_train": pf(m["train"]) >= v["min_pf_train"],
            "pf_validation": pf(m["validation"]) >= v["min_pf_validation"],
            "pf_oos": pf(m["oos"]) >= v["min_pf_oos"],
            "expectancy_all_splits": all(er(m[k]) > v["min_expectancy_r"] for k in m),
            "walk_forward_years": wf_share >= v["min_walkforward_positive_share"],
            "monte_carlo": (mc["p5_net"] or -1) > 0 and (mc["p95_max_dd_pct"] or 999) <= v["max_mc_p95_dd_pct"],
            "cost_stress": pf(stress) >= v["min_pf_cost_stress"],
            "max_drawdown": all((m[k].get("max_dd_pct") or 0) <= v["max_dd_pct"] for k in m),
            "monthly_consistency": all((m[k].get("positive_months_pct") or 0) >= v["min_positive_months_pct"]
                                       for k in m),
            "parameter_stability": stab >= v["min_param_stability_share"],
        }
        passed = all(checks.values())
        detail = {"metrics": {k: {x: y for x, y in mm.items() if x not in ("monthly",)} for k, mm in m.items()},
                  "stress": {k: stress.get(k) for k in ("profit_factor", "net_profit", "trades")},
                  "yearly": {int(k): round(float(x), 2) for k, x in years.items()}, "walk_forward_share": wf_share,
                  "monte_carlo": mc, "parameter_stability": stab,
                  "regimes": regimes(all_tr, self.bt.store) if not all_tr.empty else {}}
        vid = uuid.uuid4().hex                                   # one id per validation run (groups its checks)
        for name, ok_ in checks.items():
            self.db.insert("validations", strategy_version_id=strategy_version_id, check_name=name, passed=int(ok_),
                           detail_json={"family": family, "tf": tf, "params": params, "vid": vid}, added_utc=now())
        if not passed:
            self.db.insert("failed_strategies", strategy_version_id=strategy_version_id,
                           reason=", ".join(k for k, ok_ in checks.items() if not ok_),
                           detail_json={"family": family, "tf": tf, "params": params, **detail}, added_utc=now())
        self.db.log(self.name, f"{family} {tf} {params}: {'PASS' if passed else 'FAIL'}")
        return {"passed": passed, "checks": checks, **detail}
