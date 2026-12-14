"""METHOD DISCOVERY - pre-registered hypothesis evaluation (research copy, 2026-12-09).

A failure pattern becomes a Hypothesis (rule + data + criteria written BEFORE results). `evaluate` applies the fixed
criteria of PREREGISTRATION.md and returns REJECTED or CANDIDATE_FORWARD. Nothing here can return ACTIVE: activation
needs PAPER-forward evidence and the operator (learning_ledger enforces it).

Statistics
  paired_bootstrap_p   one-sided p that mean(delta) <= 0 (resampling trades with replacement)
  holm                 Holm-Bonferroni adjusted p-values for a family of hypotheses
  random_skip_pct      share of random skip masks (same skip rate) whose total R is below the rule's total R
  max_dd               max drawdown of a cumulative-R path on a fixed start (for the portfolio check)"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd

PERIODS = ("never_seen", "train", "validation", "oos", "forward")


@dataclass
class Hypothesis:
    hid: str
    failure_pattern: str
    rule: str
    kind: str                  # "modification" | "filter"
    data_needed: str
    criteria: str = "PREREGISTRATION.md (cycle 1)"


@dataclass
class Verdict:
    hid: str
    status: str                # REJECTED | CANDIDATE_FORWARD
    checks: dict = field(default_factory=dict)
    stats: dict = field(default_factory=dict)
    failed: list = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


def paired_bootstrap_p(delta, n_boot: int = 10_000, seed: int = 7) -> float:
    d = np.asarray(delta, dtype=float)
    d = d[~np.isnan(d)]
    if len(d) < 2:
        return 1.0
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(d), size=(n_boot, len(d)))
    means = d[idx].mean(axis=1)
    return float((means <= 0).mean())


def holm(pvals: dict) -> dict:
    items = sorted(pvals.items(), key=lambda kv: kv[1])
    m, out, run = len(items), {}, 0.0
    for i, (k, p) in enumerate(items):
        run = max(run, min(1.0, (m - i) * p))
        out[k] = run
    return out


def random_skip_pct(base_r, skip_mask, n: int = 1000, seed: int = 11) -> float:
    """Percentile of the rule (sum of kept base R) among random masks skipping the same number of trades."""
    r = np.asarray(base_r, dtype=float)
    k = int(np.asarray(skip_mask, dtype=bool).sum())
    rule_total = float(r[~np.asarray(skip_mask, dtype=bool)].sum())
    if k == 0 or k == len(r):
        return 0.0
    rng = np.random.default_rng(seed)
    tot = np.empty(n)
    for i in range(n):
        m = np.zeros(len(r), dtype=bool)
        m[rng.choice(len(r), k, replace=False)] = True
        tot[i] = r[~m].sum()
    return float((tot < rule_total).mean())


def max_dd(r_seq, start: float = 0.0) -> float:
    eq = start + np.cumsum(np.asarray(r_seq, dtype=float))
    eq = np.concatenate([[start], eq])
    return float((np.maximum.accumulate(eq) - eq).max())


def evaluate(h: Hypothesis, df: pd.DataFrame, holm_p: float, stress_delta_mean: float | None,
             dd_base: float, dd_var: float, dd_tol: float = 2.0, rand_pct: float | None = None) -> Verdict:
    """df: one row per base trade with columns period, base_r, var_r (skipped = 0). Criteria = PREREGISTRATION."""
    df = df.assign(delta=df.var_r - df.base_r)
    st = {p: {"n": int((df.period == p).sum()), "mean_delta": round(float(df.delta[df.period == p].mean()), 4)
              if (df.period == p).any() else None,
              "base_R": round(float(df.base_r[df.period == p].sum()), 2),
              "variant_R": round(float(df.var_r[df.period == p].sum()), 2)} for p in PERIODS}
    c = {
        "1_delta_pos_train_val_oos": all(st[p]["mean_delta"] is not None and st[p]["mean_delta"] > 0
                                         for p in ("train", "validation", "oos")),
        "2_holm_p_lt_0.05": holm_p < 0.05,
        "3_random_benchmark_95": True if h.kind != "filter" else (rand_pct is not None and rand_pct >= 0.95),
        "4_never_seen_delta_ge_0": st["never_seen"]["mean_delta"] is not None and st["never_seen"]["mean_delta"] >= 0,
        "5_cost_stress_delta_pos": stress_delta_mean is not None and stress_delta_mean > 0,
        "6_portfolio_dd_not_worse": dd_var <= dd_base + dd_tol,
    }
    failed = [k for k, v in c.items() if not v]
    stats = {"by_period": st, "holm_p": round(holm_p, 4), "random_pct": rand_pct, "stress_mean_delta": stress_delta_mean,
             "portfolio_dd_base_pct": round(dd_base, 2), "portfolio_dd_variant_pct": round(dd_var, 2)}
    return Verdict(h.hid, "CANDIDATE_FORWARD" if not failed else "REJECTED", c, stats, failed)


def diagnostic_validity(df: pd.DataFrame, factor_col: str) -> dict:
    """Ex-ante factor is a VALID warning sign only if flagged trades have lower mean R than unflagged in TRAIN, and the
    same sign holds in VALIDATION+OOS and in NEVER-SEEN (PREREGISTRATION.md)."""
    out = {}
    groups = {"train": df.period == "train", "val_oos": df.period.isin(["validation", "oos"]),
              "never_seen": df.period == "never_seen"}
    for g, m in groups.items():
        x = df[m]
        a, b = x.r[x[factor_col]], x.r[~x[factor_col]]
        out[g] = {"n_flag": int(len(a)), "mean_flag": round(float(a.mean()), 4) if len(a) else None,
                  "mean_other": round(float(b.mean()), 4) if len(b) else None,
                  "lower": bool(len(a) >= 20 and len(b) and a.mean() < b.mean())}
    out["valid"] = all(out[g]["lower"] for g in groups)
    return out
