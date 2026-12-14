"""Skill 1 - "bad luck or lost edge?" (research only, 2026-12-09). PRE-REGISTERED before running:
Per strategy (20), trades in time order. Baseline mu0 / sigma from the never-seen 2004-07..2013-12 lab trades (same
fixed params; independent of where params were fitted). Monitoring period 2014-01..2026-12.
Rules (a quarantined strategy takes no further trades in the monitoring period - same as the replays):
  NONE     never quarantine
  STREAK8  8 consecutive losses (production Q2)
  SPRT     Wald SPRT per strategy, H0: mean R = mu0 (only if mu0 > 0.05, else the strategy is not tradeable -> skip),
           H1: mean R = 0. Normal LLR increment (x*(mu1-mu0) - (mu1^2-mu0^2)/2)/sigma^2 with x = R clipped to [-1.5, 6].
           alpha 0.05, beta 0.20: LLR >= ln((1-b)/a) -> quarantine; LLR <= ln(b/(1-a)) -> accept H0, restart at 0.
PASS (SPRT replaces STREAK8) iff: total kept R (2014-26, strategies with mu0 > 0.05) SPRT > STREAK8, AND the trades
SPRT skipped have mean R <= 0 (it stopped real decay, not bad luck). Also reported: false quarantines (skipped mean
R > 0) and the probability of an 8-loss streak by luck at each strategy's win rate.
Usage: python s1_statistical_health.py"""
import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd
ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "reports/next_improvement_phase/never_seen_2004_2013"))
from never_seen_eval import load_old   # noqa: E402

A, B = 0.05, 0.20
UP, LO = np.log((1 - B) / A), np.log(B / (1 - A))


def p_streak(n, p_loss, k=8, sims=4000, rng=np.random.default_rng(7)):
    x = rng.random((sims, n)) < p_loss
    hit = 0
    for row in x:
        run = 0
        for v in row:
            run = run + 1 if v else 0
            if run >= k:
                hit += 1
                break
    return hit / sims


def monitor(r, rule, mu0, sd):
    """index of the first skipped trade (len(r) if never quarantined)"""
    if rule == "NONE":
        return len(r)
    if rule == "STREAK8":
        run = 0
        for i, v in enumerate(r):
            run = run + 1 if v < 0 else 0
            if run >= 8:
                return i + 1
        return len(r)
    llr, mu1 = 0.0, 0.0
    for i, v in enumerate(np.clip(r, -1.5, 6)):
        llr += (v * (mu1 - mu0) - (mu1 ** 2 - mu0 ** 2) / 2) / sd ** 2
        if llr >= UP:
            return i + 1
        if llr <= LO:
            llr = 0.0
    return len(r)


old = load_old()
new = pd.read_csv(ROOT / "reports/next_improvement_phase/strategy_validation/lab_trades_with_asof_regime.csv")
new["entry_utc"] = pd.to_datetime(new.entry_utc, utc=True, format="mixed")
rows = []
for s in sorted(set(new.strategy)):
    o = old[old.strategy == s].r.to_numpy(float)
    r = new[new.strategy == s].sort_values("entry_utc").r.to_numpy(float)
    if len(o) < 30:
        continue
    mu0, sd = float(np.clip(o, -1.5, 6).mean()), float(np.clip(o, -1.5, 6).std(ddof=1))
    rec = {"strategy": s, "mu0_2004_13": round(mu0, 3), "n_2014_26": len(r), "R_all_2014_26": round(float(r.sum()), 1),
           "tradeable": mu0 > 0.05, "win%": round(float((r > 0).mean() * 100), 1),
           "P(8-loss streak by luck)": round(p_streak(len(r), float((r <= 0).mean())), 2)}
    for rule in ("NONE", "STREAK8", "SPRT"):
        k = monitor(r, rule, mu0, sd)
        rec[f"{rule}_kept_R"] = round(float(r[:k].sum()), 1)
        rec[f"{rule}_skipped_n"] = int(len(r) - k)
        rec[f"{rule}_skipped_meanR"] = round(float(r[k:].mean()), 3) if k < len(r) else None
        rec[f"{rule}_stop_date"] = (str(new[new.strategy == s].sort_values("entry_utc").entry_utc.iloc[k - 1])[:10]
                                    if k < len(r) else None)
    rows.append(rec)
d = pd.DataFrame(rows)
d.to_csv(OUT / "s1_statistical_health.csv", index=False)
t = d[d.tradeable]
summ = {"strategies_tradeable": int(len(t))}
for rule in ("NONE", "STREAK8", "SPRT"):
    sk = []
    for s in t.strategy:
        r = new[new.strategy == s].sort_values("entry_utc").r.to_numpy(float)
        rec = t[t.strategy == s].iloc[0]
        n = int(rec[f"{rule}_skipped_n"])
        sk += list(r[len(r) - n:]) if n else []
    summ[rule] = {"kept_R": round(float(t[f"{rule}_kept_R"].sum()), 1), "quarantined": int((t[f"{rule}_skipped_n"] > 0).sum()),
                  "false_quarantines(skipped mean R>0)": int((t[f"{rule}_skipped_meanR"].fillna(-1) > 0).sum()),
                  "skipped_trades": len(sk), "skipped_mean_R": round(float(np.mean(sk)), 3) if sk else None}
summ["PASS_SPRT_replaces_STREAK8"] = bool(summ["SPRT"]["kept_R"] > summ["STREAK8"]["kept_R"]
                                          and (summ["SPRT"]["skipped_mean_R"] is None or summ["SPRT"]["skipped_mean_R"] <= 0))
(OUT / "s1_statistical_health.json").write_text(json.dumps(summ, indent=1), encoding="utf-8")
pd.set_option("display.width", 250)
print(d[["strategy", "mu0_2004_13", "n_2014_26", "win%", "P(8-loss streak by luck)", "NONE_kept_R", "STREAK8_kept_R",
         "STREAK8_stop_date", "STREAK8_skipped_meanR", "SPRT_kept_R", "SPRT_stop_date", "SPRT_skipped_meanR"]].to_string(index=False))
print(json.dumps(summ, indent=1))
