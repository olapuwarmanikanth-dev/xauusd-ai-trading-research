"""REPEATED-FAILURE PATTERNS + PREVENTION RESEARCH (research copy, cycle 2, 2026-12-09).

detect_patterns(): for every failure factor seen in FORWARD losses it asks two questions with exact tests (no scipy):
  1 "repeated more than usual?"  binomial upper tail: forward share of losses carrying the factor vs its 2004-2026
                                 share (cycle 1 diagnoses)
  2 "really linked to losing?"   one-sided Fisher exact: loss rate of flagged vs unflagged forward trades
Holm correction over all factors for each test. Status:
  INSUFFICIENT  < 8 flagged forward losses or < 20 forward trades (never a rule from one or two losses)
  SIGNIFICANT   both Holm p < 0.05   -> prevention research is registered automatically
  WATCH         a raw p < 0.05 only  -> keep observing
  RANDOM        otherwise
A strategy in SPRT DECAY is reported as STRATEGY_DETERIORATION (research item; suspension needs approval).

research_pattern(): pre-registers (ledger OBSERVE -> DIAGNOSE -> HYPOTHESIS, hash-chained BEFORE any result) several
solutions and evaluates each against the unchanged baseline with the cycle-1 criteria (PREREGISTRATION.md) PLUS:
forward mean delta >= 0 when >= 30 forward trades; Bonferroni over every solution ever registered (the family grows,
so later tests need stronger evidence); opportunity cost = winners a filter rejects and R lost on winners.
Outcomes: REJECTED / CANDIDATE_FORWARD (continue observing in PAPER forward; never ACTIVE without the operator)."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from xr.learning import LearningLedger, LedgerError
from xr.method_discovery import Hypothesis, evaluate, max_dd, paired_bootstrap_p, random_skip_pct

EX_ANTE = {"AGAINST_REGIME", "CHOPPY_OR_RANGE", "HIGH_VOL", "REGIME_TRANSITION", "HIGH_COST"}
PATTERN_NAMES = {"FALSE_BREAKOUT": "repeated false breakouts", "CHOPPY_OR_RANGE": "entries in ranging markets",
                 "TREND_REVERSAL": "trend-reversal exposure", "HIGH_VOL": "abnormal / high volatility",
                 "ABNORMAL_VOLATILITY": "abnormal volatility in trade", "HIGH_COST": "unfavourable spread/cost",
                 "POOR_ENTRY_TIMING": "poor entry timing", "STOP_PLACEMENT": "stop structure",
                 "TARGET_PLACEMENT": "target structure", "MISSED_EXIT_OPPORTUNITY": "gave back +1R",
                 "AGAINST_REGIME": "against the H4 regime", "REGIME_TRANSITION": "volatility expansion at entry",
                 "INCORRECT_FILL_ASSUMPTION": "gap through stop (execution)", "SLIPPAGE": "execution slippage",
                 "SPREAD_EXPANSION": "spread expansion", "STALE_OR_GAPPED_DATA": "data quality",
                 "MISSING_CANDLES": "data quality", "INCORRECT_DIRECTION": "wrong direction from the start",
                 "REGIME_TRANSITION_IN_TRADE": "regime changed during the trade", "NEWS_MOVE": "news move"}


def binom_sf(k: int, n: int, p: float) -> float:
    """P(X >= k), X ~ Bin(n, p)."""
    if k <= 0:
        return 1.0
    p = min(max(p, 1e-12), 1 - 1e-12)
    return float(min(1.0, sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1))))


def fisher_greater(a: int, b: int, c: int, d: int) -> float:
    """One-sided Fisher exact: flagged loss rate a/(a+b) greater than unflagged c/(c+d)."""
    n1, n2, k = a + b, c + d, a + c
    n = n1 + n2
    den = math.comb(n, k)
    return float(sum(math.comb(n1, x) * math.comb(n2, k - x) for x in range(a, min(n1, k) + 1)
                     if 0 <= k - x <= n2) / den) if den else 1.0


def holm_list(ps: dict) -> dict:
    items = sorted(ps.items(), key=lambda kv: kv[1])
    out, run, m = {}, 0.0, len(items)
    for i, (k, p) in enumerate(items):
        run = max(run, min(1.0, (m - i) * p))
        out[k] = run
    return out


def detect_patterns(fwd: pd.DataFrame, hist_share: dict, min_losses: int = 8, min_trades: int = 20,
                    sprt: dict | None = None) -> list:
    """fwd: one row per forward trade: outcome, codes (list). hist_share: code -> share of historical losses."""
    n_tr = len(fwd)
    loss = fwd[fwd.outcome == "LOSS"]
    codes = sorted({c for cs in fwd.codes for c in cs} | set())
    raw1, raw2, rows = {}, {}, []
    for c in codes:
        flag = fwd.codes.apply(lambda cs: c in cs)
        a = int((flag & (fwd.outcome == "LOSS")).sum())
        b = int((flag & (fwd.outcome != "LOSS")).sum())
        cc = int((~flag & (fwd.outcome == "LOSS")).sum())
        d = int((~flag & (fwd.outcome != "LOSS")).sum())
        p1 = binom_sf(a, len(loss), hist_share.get(c, 0.0)) if len(loss) else 1.0
        p2 = fisher_greater(a, b, cc, d)
        raw1[c], raw2[c] = p1, p2
        rows.append({"code": c, "pattern": PATTERN_NAMES.get(c, c), "ex_ante": c in EX_ANTE,
                     "forward_losses_with": a, "forward_losses": int(len(loss)), "forward_trades": n_tr,
                     "share_of_losses": round(a / len(loss), 3) if len(loss) else None,
                     "hist_share_of_losses": round(hist_share.get(c, 0.0), 3),
                     "loss_rate_flagged": round(a / (a + b), 3) if a + b else None,
                     "loss_rate_unflagged": round(cc / (cc + d), 3) if cc + d else None,
                     "p_repeated": round(p1, 4), "p_linked_to_loss": round(p2, 4)})
    h1, h2 = holm_list(raw1), holm_list(raw2)
    for r in rows:
        r["holm_repeated"], r["holm_linked"] = round(h1[r["code"]], 4), round(h2[r["code"]], 4)
        if r["forward_losses_with"] < min_losses or n_tr < min_trades:
            r["status"] = "INSUFFICIENT"
        elif r["holm_repeated"] < 0.05 and r["holm_linked"] < 0.05:
            r["status"] = "SIGNIFICANT"
        elif r["p_repeated"] < 0.05 or r["p_linked_to_loss"] < 0.05:
            r["status"] = "WATCH"
        else:
            r["status"] = "RANDOM"
    for name, v in (sprt or {}).items():
        if v.get("sprt_verdict") == "DECAY":
            rows.append({"code": f"STRATEGY_DECAY:{name}", "pattern": "strategy deterioration", "ex_ante": True,
                         "status": "SIGNIFICANT", "evidence": v})
    return sorted(rows, key=lambda r: {"SIGNIFICANT": 0, "WATCH": 1, "RANDOM": 2, "INSUFFICIENT": 3}[r["status"]])


def solutions_for(code: str) -> dict:
    """Candidate solutions -> function(frame) returning (variant R, stress R, skip mask or None)."""
    if code in EX_ANTE:
        f = f"f_{code}"
        return {
            "SKIP_WHEN": lambda T: (T.r.where(~T[f], 0.0), T.r_stress.where(~T[f], 0.0), T[f]),
            "HALF_SIZE_WHEN": lambda T: (T.r.where(~T[f], 0.5 * T.r), T.r_stress.where(~T[f], 0.5 * T.r_stress), None),
            "DELAY_WHEN": lambda T: (T.r.where(~T[f], T.r_DELAY_1BAR), T.r_stress.where(~T[f], T.rs_DELAY_1BAR), None),
            "BE_WHEN": lambda T: (T.r.where(~T[f], T.r_BE_1R), T.r_stress.where(~T[f], T.rs_BE_1R), None)}
    # hindsight patterns can only be addressed by trade design applied to every trade
    return {"ALL_BE_1R": lambda T: (T.r_BE_1R, T.rs_BE_1R, None),
            "ALL_WIDE_1_5": lambda T: (T.r_WIDE_1_5, T.rs_WIDE_1_5, None),
            "ALL_DELAY_1BAR": lambda T: (T.r_DELAY_1BAR, T.rs_DELAY_1BAR, None)}


def _dd(T, var):
    x = T.sort_values("entry_utc")
    return max_dd(np.asarray(var.loc[x.index]) * 5.0, 500.0) / 500.0 * 100


def research_pattern(pattern: dict, T: pd.DataFrame, ledger: LearningLedger, tests_so_far: int,
                     now: str, forward_bucket: int) -> dict:
    """T = history + forward trades with columns period, r, r_stress, r_* / rs_* variants, f_* flags, entry_utc,
    outcome. Registers then evaluates. Returns the research record (idempotent per pattern x forward bucket)."""
    code = pattern["code"]
    sols = solutions_for(code)
    vo = T.period.isin(["validation", "oos"])
    out = {"pattern": code, "registered_utc": now, "forward_bucket": forward_bucket, "solutions": {}}
    items = {s: f"cycle2_{code}_{s}_fb{forward_bucket}" for s in sols}
    st = ledger.state()
    if all(i in st for i in items.values()):
        return {"pattern": code, "skipped": "already researched at this forward-evidence level"}
    family = tests_so_far + len(sols)
    for s, item in items.items():                   # PRE-REGISTRATION first (hash-chained, before any result)
        if item in st:
            continue
        ledger.advance(item, "OBSERVE", f"pattern {code} status {pattern['status']}", {"pattern": pattern})
        ledger.advance(item, "DIAGNOSE", PATTERN_NAMES.get(code, code), {"ex_ante": code in EX_ANTE})
        ledger.advance(item, "HYPOTHESIS", f"{s} for {code}",
                       {"criteria": "PREREGISTRATION.md cycle-1 criteria + forward delta >= 0 (n >= 30) + "
                                    f"Bonferroni over {family} solutions ever registered",
                        "registered_before_results": True})
    for s, fn in sols.items():
        item = items[s]
        if ledger.state()[item]["stage"] != "HYPOTHESIS":
            continue
        var, var_s, skip = fn(T)
        df = pd.DataFrame({"period": T.period, "base_r": T.r, "var_r": var})
        p_raw = paired_bootstrap_p((var - T.r)[vo])
        p_adj = min(1.0, p_raw * family)
        rp = random_skip_pct(T.r[vo].to_numpy(), skip[vo].to_numpy()) if skip is not None else None
        smean = float((var_s - T.r_stress)[vo].mean())
        h = Hypothesis(item, code, s, "filter" if skip is not None else "modification", "as-of factor / M1 path")
        v = evaluate(h, df, p_adj, round(smean, 4), _dd(T[T.period != "never_seen"], T.r[T.period != "never_seen"]),
                     _dd(T[T.period != "never_seen"], var[T.period != "never_seen"]), rand_pct=rp)
        fw = T.period == "forward"
        fdelta = float((var - T.r)[fw].mean()) if fw.sum() else None
        v.checks["7_forward_delta_ge_0_if_n30"] = True if fw.sum() < 30 else fdelta >= 0
        if not v.checks["7_forward_delta_ge_0_if_n30"]:
            v.failed.append("7_forward_delta_ge_0_if_n30")
            v.status = "REJECTED"
        win = T.r > 0
        opp = {"winners_rejected": int((skip & win).sum()) if skip is not None else 0,
               "winner_R_rejected": round(float(T.r[skip & win].sum()), 2) if skip is not None else 0.0,
               "R_lost_on_winners": round(float((T.r - var)[win].clip(lower=0).sum()), 2),
               "R_saved_on_losers": round(float((var - T.r)[~win].clip(lower=0).sum()), 2)}
        rec = {"status": v.status, "failed": v.failed, "p_raw": round(p_raw, 4), "p_bonferroni": round(p_adj, 4),
               "forward_mean_delta": None if fdelta is None else round(fdelta, 4), "opportunity_cost": opp,
               "by_period": v.stats["by_period"], "random_pct": rp, "stress_mean_delta": v.stats["stress_mean_delta"]}
        try:
            ledger.advance(item, "RESEARCH", "counterfactual on the same M1 path", {"opportunity_cost": opp})
            ledger.advance(item, "BACKTEST", "train", {"train": v.stats["by_period"]["train"]})
            ledger.advance(item, "WALK_FORWARD", "validation + never-seen",
                           {"validation": v.stats["by_period"]["validation"],
                            "never_seen": v.stats["by_period"]["never_seen"]})
            ledger.advance(item, "OUT_OF_SAMPLE", "OOS + forward", {"oos": v.stats["by_period"]["oos"],
                                                                     "forward": v.stats["by_period"]["forward"],
                                                                     "verdict": v.status})
            if v.status == "REJECTED":
                ledger.advance(item, "REJECTED", "criteria failed: " + ", ".join(v.failed), {"checks": v.checks})
        except LedgerError as e:
            rec["ledger_error"] = str(e)
        rec["decision"] = ("REJECT" if v.status == "REJECTED" else
                           "LEARN_CANDIDATE: continue observing in PAPER forward (needs >= 30 forward trades after "
                           "registration + operator approval)")
        out["solutions"][s] = rec
    return out
