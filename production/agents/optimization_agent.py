"""AGENT 6 - Optimisation on TRAIN only, controlled search spaces, every trial stored.
Uses Optuna (TPE) when installed, otherwise a seeded random search (no extra package needed).
The chosen parameters are NOT the single best trial: the score is the median of a trial and its two nearest
neighbours (parameter stability), and trials with too few trades score -inf."""

import json
import math
import random

from agents.backtest_agent import BacktestAgent
from strategies import library
from xr.db import now
from xr.guard import assert_fit_range

SPACES = {
    "ema_cross": {"fast": ("int", 5, 50), "slow": ("int", 30, 200)},
    "ema_pullback": {"fast": ("int", 10, 50), "slow": ("int", 60, 250)},
    "rsi_reversion": {"n": ("int", 5, 21), "lo": ("int", 15, 40), "hi": ("int", 60, 85)},
    "macd_cross": {"fast": ("int", 6, 18), "slow": ("int", 20, 40), "signal": ("int", 5, 12)},
    "bollinger_reversion": {"n": ("int", 10, 40), "k": ("float", 1.5, 3.0)},
    "bollinger_breakout": {"n": ("int", 10, 40), "k": ("float", 1.5, 3.0)},
    "donchian_breakout": {"n": ("int", 10, 120)},
    "atr_breakout": {"k": ("float", 0.8, 3.0)},
    "liquidity_sweep": {"k": ("int", 2, 5)},
    "fvg_retest": {"look": ("int", 3, 30)},
    "bos_choch": {"k": ("int", 2, 5)},
    "order_block": {"k": ("int", 2, 5), "look": ("int", 5, 40)},
    "vwap_reversion": {"k": ("float", 0.8, 3.0)},
    "sr_bounce": {"k": ("int", 2, 6), "tol_atr": ("float", 0.05, 0.5), "wick_frac": ("float", 0.3, 0.7)},
    "bos_continuation": {"k": ("int", 2, 5)},
    "ema_stack_pullback": {"e1": ("int", 5, 13), "e2": ("int", 18, 30), "e3": ("int", 40, 60), "e4": ("int", 150, 250)},
    "sr_break_retest": {"k": ("int", 2, 6), "look": ("int", 5, 40), "tol_atr": ("float", 0.05, 0.5)},
}
from strategies.library2 import SPACES2  # noqa: E402
SPACES.update(SPACES2)
from strategies.library3 import SPACES3  # noqa: E402
SPACES.update(SPACES3)
COMMON_SPACE = {"sl_atr": ("float", 0.8, 3.0), "rr": ("float", 1.0, 4.0), "max_hold": ("int", 6, 96)}


def space_for(family: str) -> dict:
    return {**SPACES.get(family.split(":")[-1].split("+")[0], {}), **COMMON_SPACE}


def _sample(space, rnd):
    return {k: (rnd.randint(a, b) if t == "int" else round(rnd.uniform(a, b), 3)) for k, (t, a, b) in space.items()}


def _dist(a, b, space):
    return math.sqrt(sum(((a[k] - b[k]) / ((hi - lo) or 1)) ** 2 for k, (_, lo, hi) in space.items()))


def objective(m: dict, min_trades: int) -> float:
    if not m or m.get("trades", 0) < min_trades or m.get("expectancy_r") is None:
        return float("-inf")
    return float(m["expectancy_r"]) * math.sqrt(m["trades"])          # edge x evidence, not raw profit


class OptimizationAgent:
    name = "optimization"

    def __init__(self, settings, db, backtester: BacktestAgent = None):
        self.s, self.db = settings, db
        self.bt = backtester or BacktestAgent(settings, db)

    def optimize(self, family: str, tf: str, n_trials: int = None, start=None, end=None) -> dict:
        o = self.s["optimization"]
        n_trials = n_trials or o["trials_per_study"]
        tr0, tr1 = self.s.splits["train"]
        start, end = start or tr0, end or tr1
        assert_fit_range(self.s, start, end, f"optimize {family} {tf}")     # OOS lock (Step 1)
        space = space_for(family)
        study = f"{family}|{tf}|{start:%Y%m%d}-{end:%Y%m%d}"
        trials = []

        def evaluate(params):
            params = {**params}
            if library.validate_params(family, {**library.COMMON, **params}):
                return float("-inf"), None
            res = self.bt.run(family, params, tf, start, end, split="train", save_trades=False)
            return objective(res["metrics"], o["min_trades"]), res["run_id"]

        try:
            import optuna                                   # optional
            optuna.logging.set_verbosity(optuna.logging.WARNING)
            st = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=o["seed"]))

            def f(trial):
                p = {k: (trial.suggest_int(k, a, b) if t == "int" else trial.suggest_float(k, a, b))
                     for k, (t, a, b) in space.items()}
                v, rid = evaluate(p)
                trials.append((p, v, rid))
                return v if math.isfinite(v) else -1e9
            st.optimize(f, n_trials=n_trials)
            engine = "optuna"
        except ImportError:
            rnd = random.Random(o["seed"])
            for _ in range(n_trials):
                p = _sample(space, rnd)
                v, rid = evaluate(p)
                trials.append((p, v, rid))
            engine = "random"
        for i, (p, v, rid) in enumerate(trials):
            self.db.insert("optimization_trials", study=study, trial=i, params_json=p,
                           value=v if math.isfinite(v) else None, run_id=rid, added_utc=now())
        best, best_score, stab = None, float("-inf"), None
        for p, v, _ in trials:
            if not math.isfinite(v):
                continue
            near = sorted((x for x in trials if x[0] is not p), key=lambda x: _dist(p, x[0], space))[:2]
            vals = sorted([v] + [x[1] if math.isfinite(x[1]) else -1e9 for x in near])
            score = vals[len(vals) // 2]
            if score > best_score:
                best, best_score = p, score
                stab = sum(1 for x in near if math.isfinite(x[1]) and x[1] > 0) / max(len(near), 1)
        self.db.log(self.name, f"{study}: {len(trials)} trials ({engine}), chosen {best} score {best_score}")
        return {"study": study, "engine": engine, "trials": len(trials), "best_params": best,
                "robust_score": best_score, "neighbour_positive_share": stab}

    def walk_forward(self, family: str, tf: str, first_test_year: int, last_test_year: int, n_trials: int = 8):
        """Anchored walk-forward: optimise on [train start, year), test the chosen params on that year."""
        tr0 = self.s.splits["train"][0]
        out = []
        for y in range(first_test_year, last_test_year + 1):
            import pandas as pd
            cut = pd.Timestamp(f"{y}-01-01").to_pydatetime()
            opt = self.optimize(family, tf, n_trials, tr0, cut)
            if not opt["best_params"]:
                out.append({"year": y, "net": None})
                continue
            res = self.bt.run(family, opt["best_params"], tf, cut, pd.Timestamp(f"{y + 1}-01-01").to_pydatetime(),
                              split=f"wf{y}")
            out.append({"year": y, "params": opt["best_params"], "net": res["metrics"].get("net_profit"),
                        "expectancy_r": res["metrics"].get("expectancy_r")})
        self.db.log(self.name, f"walk-forward {family} {tf}: {json.dumps(out, default=str)[:400]}")
        return out
