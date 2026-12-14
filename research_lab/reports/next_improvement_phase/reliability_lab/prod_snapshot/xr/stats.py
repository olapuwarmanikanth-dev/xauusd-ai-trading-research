"""Statistics for edge proof (Step 2, 2026-12-07). Pure numpy / stdlib - no scipy / sklearn needed.

* deflated_sharpe  - Bailey & Lopez de Prado (2014): P(true per-trade Sharpe > the best Sharpe expected by luck
                     after N trials), corrected for skew / kurtosis and sample length.
* bootstrap_ci     - percentile bootstrap confidence interval of a statistic (expectancy, profit factor).
* pbo_cscv         - Probability of Backtest Overfitting by combinatorially symmetric cross-validation
                     (Bailey, Borwein, Lopez de Prado, Zhu 2015): how often the in-sample winner of a SET of
                     configurations ranks in the bottom half out of sample.
"""

import math
from itertools import combinations
from statistics import NormalDist

import numpy as np

EULER = 0.5772156649


def expected_max_sr(n_trials: int, var_sr: float) -> float:
    nd, n = NormalDist(), max(int(n_trials), 2)
    return math.sqrt(max(var_sr, 1e-12)) * ((1 - EULER) * nd.inv_cdf(1 - 1 / n) +
                                            EULER * nd.inv_cdf(1 - 1 / (n * math.e)))


def deflated_sharpe(r, n_trials: int, var_sr: float) -> dict:
    r = np.asarray(r, float)
    r = r[np.isfinite(r)]
    t = len(r)
    if t < 30 or r.std() == 0:
        return {"dsr": None, "trades": t}
    sr = r.mean() / r.std(ddof=1)
    sk = float(((r - r.mean()) ** 3).mean() / r.std() ** 3)
    ku = float(((r - r.mean()) ** 4).mean() / r.std() ** 4)
    sr0 = expected_max_sr(n_trials, var_sr)
    den = math.sqrt(max(1 - sk * sr + (ku - 1) / 4 * sr * sr, 1e-12))
    dsr = NormalDist().cdf((sr - sr0) * math.sqrt(t - 1) / den)
    return {"sr": round(sr, 4), "sr0_luck": round(sr0, 4), "trades": t, "dsr": round(dsr, 4)}


def profit_factor(r) -> float:
    r = np.asarray(r, float)
    gl = -r[r < 0].sum()
    return float(r[r > 0].sum() / gl) if gl > 0 else float("inf")


def bootstrap_ci(r, stat=np.mean, level: float = 0.95, runs: int = 2000, seed: int = 5) -> dict:
    r = np.asarray(r, float)
    r = r[np.isfinite(r)]
    if len(r) < 20:
        return {"lo": None, "hi": None, "n": len(r)}
    rng = np.random.default_rng(seed)
    vals = np.array([stat(rng.choice(r, len(r), replace=True)) for _ in range(runs)])
    vals = vals[np.isfinite(vals)]
    a = (1 - level) / 2
    return {"lo": round(float(np.quantile(vals, a)), 4), "hi": round(float(np.quantile(vals, 1 - a)), 4),
            "point": round(float(stat(r)), 4), "n": len(r)}


def pbo_cscv(m: np.ndarray, blocks: int = 8) -> dict:
    """m: periods x configurations (e.g. monthly R). Returns PBO and the logit distribution summary."""
    m = np.asarray(m, float)
    t, n = m.shape
    if n < 2 or t < blocks * 2:
        return {"pbo": None}
    parts = np.array_split(np.arange(t), blocks)
    lam = []
    for ins in combinations(range(blocks), blocks // 2):
        is_idx = np.concatenate([parts[i] for i in ins])
        oos_idx = np.concatenate([parts[i] for i in range(blocks) if i not in ins])
        best = int(np.argmax(m[is_idx].mean(0)))
        oos = m[oos_idx].mean(0)
        rank = (oos < oos[best]).sum() + 1                     # 1 = worst ... n = best
        w = rank / (n + 1)
        lam.append(math.log(w / (1 - w)))
    lam = np.array(lam)
    return {"pbo": round(float((lam <= 0).mean()), 3), "combos": len(lam), "median_logit": round(float(np.median(lam)), 3)}
