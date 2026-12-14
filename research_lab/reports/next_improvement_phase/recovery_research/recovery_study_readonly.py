"""READ-ONLY research: permanent DD halt vs operator-reviewed conditional resume, on recorded replay trade streams.

Nothing in the research copy or production is modified; all inputs are opened read-only, output goes to OUT (scratchpad).
APPROXIMATION (stated in the report): policies are applied by SKIPPING trades of a recorded stream. In a real replay a
skipped trade would free the one-position slot and other signals could be taken (path dependence), so these numbers
are indicative; a proper replay variant is needed after approval.

Usage: python -I recovery_study.py RESEARCH_COPY_ROOT OUT_DIR"""

import json
import sys
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

ROOT, OUT = Path(sys.argv[1]), Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)
PH = ROOT / "reports/next_improvement_phase"
START = 500.0
SPLITS = {"train": ("2014-01-01", "2022-01-01"), "validation": ("2022-01-01", "2024-01-01"),
          "oos": ("2024-01-01", "2026-01-01"), "forward": ("2026-01-01", "2100-01-01")}
ENTRY_SLIP, STOP_SLIP = 0.05, 0.10


def load_stream(path):
    t = pd.read_csv(path)
    t["entry_utc"] = pd.to_datetime(t.entry_utc, utc=True, format="mixed")
    t["exit_utc"] = pd.to_datetime(t.exit_utc, utc=True, format="mixed")
    t = t.sort_values("entry_utc").reset_index(drop=True)
    lots = t.lots.astype(float) if "lots" in t else pd.Series(0.01, index=t.index)
    t["risk_usd"] = ((t.entry - t.stop).abs() + t.entry_spread.fillna(0) + ENTRY_SLIP + STOP_SLIP) * 100 * lots
    return t


LAB = pd.read_csv(PH / "strategy_validation/lab_trades_with_asof_regime.csv",
                  usecols=["exit_utc", "r", "strategy"])
LAB["exit_utc"] = pd.to_datetime(LAB.exit_utc, utc=True, format="mixed")
LAB = LAB.sort_values("exit_utc").reset_index(drop=True)
LAB_T = LAB.exit_utc.dt.tz_localize(None).to_numpy().astype("datetime64[ns]")


def lab_evidence(now, universe, window_days=180):
    """Recent validated evidence: fixed-parameter lab trades of the agent's strategy universe that EXITED in
    [now - window, now). As-of; nothing after `now` is used."""
    lo = np.searchsorted(LAB_T, (now - pd.Timedelta(days=window_days)).tz_localize(None).to_datetime64(), "left")
    hi = np.searchsorted(LAB_T, now.tz_localize(None).to_datetime64(), "left")
    x = LAB.iloc[lo:hi]
    r = x[x.strategy.isin(universe)].r.to_numpy(dtype=float)
    if len(r) < 30:
        return False, {"n": int(len(r))}
    gp, gl = r[r > 0].sum(), -r[r < 0].sum()
    pf = gp / gl if gl > 0 else np.inf
    h = len(r) // 2
    ok = r.mean() > 0 and pf >= 1.2 and r[:h].mean() > 0 and r[h:].mean() > 0
    return bool(ok), {"n": int(len(r)), "mean_r": round(float(r.mean()), 3), "pf": round(float(pf), 2)}


def simulate(t, policy, p, universe, record=False):
    """policy: 'none' | 'A' (permanent halt) | 'B' (reviewed resume, same risk) | 'C' (reviewed resume, reduced risk).
    p: dd (halt %), hard (absolute DD % from all-time peak -> permanent, never resumed), cooldown, review, shadow_n,
    cap (C: max actual risk % of equity during probation), probation (trades)."""
    eq, peak_all, seg_peak = START, START, START
    state, halt_t, next_review = "ACTIVE", None, None
    shadow = []                    # trades the agent WOULD have taken while halted (paper-tracked only)
    day_pl, week_pl, day_k, week_k, day_eq, week_eq = 0.0, 0.0, None, None, START, START
    streak, pause_until = 0, None
    probation_left = 0
    taken, events, skipped = [], [], []
    min_eq, max_dd = START, 0.0
    for r in t.itertuples():
        now = r.entry_utc
        # ------------------------------------------------ daily / weekly / streak limits (always on, A/B/C/none)
        dk, wk = now.date(), (now.isocalendar().year, now.isocalendar().week)
        if dk != day_k:
            day_k, day_pl, day_eq = dk, 0.0, eq
        if wk != week_k:
            week_k, week_pl, week_eq = wk, 0.0, eq
        # ------------------------------------------------ halted: cooldown + review
        if state == "HALTED":
            if policy in ("B", "C") and now >= next_review:
                ev_ok, ev = lab_evidence(now, universe)
                sh = [x for x in shadow if x[0] < now]                       # shadow trades CLOSED before now
                sh_r = np.array([x[1] for x in sh[-p["shadow_n"]:]]) if sh else np.array([])
                checks = {
                    "cooldown_done": now >= halt_t + pd.Timedelta(days=p["cooldown"]),
                    "hard_dd_not_breached": (peak_all - eq) / peak_all * 100 < p["hard"],
                    "equity_covers_margin_and_one_full_loss": eq > 2 * 0.01 * 100 * r.entry / 100 + r.risk_usd,
                    "no_open_exposure": True,                                 # stream: previous trade closed
                    "recent_lab_evidence": ev_ok,
                    "shadow_performance": len(sh_r) >= p["shadow_n"] and sh_r.sum() > 0 if p["shadow_n"] else True,
                    "daily_weekly_not_breached": day_pl > -0.03 * day_eq and week_pl > -0.06 * week_eq,
                }
                if all(checks.values()):
                    state, seg_peak = "ACTIVE", eq                            # explicit, journaled new segment
                    probation_left = p.get("probation", 0) if policy == "C" else 0
                    events.append({"time": str(now), "event": "RESUME (operator-approved when all rules pass)",
                                   "equity": round(eq, 2), "dd_from_all_time_peak_pct":
                                   round((peak_all - eq) / peak_all * 100, 2), "evidence": ev})
                    shadow = []
                else:
                    next_review = now + pd.Timedelta(days=p["review"])
                    events.append({"time": str(now), "event": "REVIEW FAIL", "failed":
                                   [k for k, v in checks.items() if not v], "equity": round(eq, 2)})
            if state == "HALTED":
                shadow.append((r.exit_utc, r.r))
                skipped.append(r.Index)
                continue
        if state == "STOPPED":
            skipped.append(r.Index)
            continue
        # ------------------------------------------------ entry filters
        if pause_until is not None and now < pause_until:
            skipped.append(r.Index); continue
        if day_pl <= -0.03 * day_eq or week_pl <= -0.06 * week_eq:
            skipped.append(r.Index); continue
        if policy == "C" and probation_left > 0 and r.risk_usd > p["cap"] / 100 * eq:
            skipped.append(r.Index); continue
        # ------------------------------------------------ take the trade
        eq += r.pnl_usd
        day_pl += r.pnl_usd
        week_pl += r.pnl_usd
        taken.append(r.Index)
        if policy == "C" and probation_left > 0:
            probation_left -= 1
        streak = streak + 1 if r.pnl_usd < 0 else 0
        if streak >= 4:
            pause_until, streak = r.exit_utc + pd.Timedelta(hours=24), 0
        peak_all, seg_peak = max(peak_all, eq), max(seg_peak, eq)
        dd_all = (peak_all - eq) / peak_all * 100
        min_eq, max_dd = min(min_eq, eq), max(max_dd, dd_all)
        if policy == "none":
            continue
        if dd_all >= p["hard"] and policy in ("B", "C"):
            state = "STOPPED"
            events.append({"time": str(r.exit_utc), "event": "HARD DD LATCH (permanent, operator only)",
                           "equity": round(eq, 2), "dd_pct": round(dd_all, 2)})
            continue
        if (seg_peak - eq) / seg_peak * 100 >= p["dd"]:
            if policy == "A":
                state = "STOPPED"
            else:
                state, halt_t = "HALTED", r.exit_utc
                next_review = halt_t + pd.Timedelta(days=p["cooldown"])
            events.append({"time": str(r.exit_utc), "event": "DD HALT", "equity": round(eq, 2),
                           "dd_segment_pct": round((seg_peak - eq) / seg_peak * 100, 2), "dd_all_pct": round(dd_all, 2)})
    res = {"final": round(eq, 2), "net": round(eq - START, 2), "max_dd_pct": round(max_dd, 2), "min_equity": round(min_eq, 2),
           "trades": len(taken)}
    if record:
        res.update(taken=taken, skipped=skipped, events=events)
    return res


def stats(t, idx):
    x = t.loc[idx]
    p = x.pnl_usd.to_numpy()
    gp, gl = p[p > 0].sum(), -p[p < 0].sum()
    r = x.r.to_numpy(dtype=float)
    return {"trades": int(len(x)), "net_usd": round(float(p.sum()), 2), "pf": round(float(gp / gl), 3) if gl > 0 else None,
            "win": round(float((p > 0).mean()), 3) if len(p) else None,
            "exp_r": round(float(r.mean()), 3) if len(r) else None,
            "t_r": round(float(r.mean() / (r.std(ddof=1) / np.sqrt(len(r)))), 2) if len(r) > 2 else None}


def split_of(ts):
    for k, (a, b) in SPLITS.items():
        if pd.Timestamp(a, tz="UTC") <= ts < pd.Timestamp(b, tz="UTC"):
            return k


def equity_dd(t, idx):
    p = t.loc[sorted(idx)].pnl_usd.to_numpy()
    eq = START + np.r_[0, np.cumsum(p)]
    pk = np.maximum.accumulate(eq)
    return float(((pk - eq) / pk).max() * 100), float(eq.min())


def recovery_days(t, rec):
    """Days from each DD HALT until equity regains the pre-halt all-time peak (None = never)."""
    out = []
    taken = sorted(rec["taken"])
    eq = START + t.loc[taken].pnl_usd.cumsum()
    times = t.loc[taken].exit_utc
    for e in rec["events"]:
        if e["event"] != "DD HALT":
            continue
        ht = pd.Timestamp(e["time"])
        pk = float((START + t.loc[taken].pnl_usd.cumsum())[times <= ht].max()) if (times <= ht).any() else START
        after = eq[(times > ht) & (eq >= pk)]
        out.append(None if after.empty else int((times[after.index[0]] - ht).days))
    return out


# =============================================================== 1. E3a / E3b investigation
res = {}
e2 = load_stream(PH / "experiments/E2_corrected_execution/report/replay_trades.csv")
e1 = load_stream(PH / "experiments/E1_baseline/report/replay_trades.csv")
universe = sorted(set(e2.strategy) | set(e1.strategy))
inv = {}
for name, trig, eq_at, peak in (("E3a_dd10", "2014-02-04 06:01", 463.26, 526.56), ("E3b_dd15", "2014-07-31 17:01", 484.19, 570.2)):
    ts = pd.Timestamp(trig, tz="UTC")
    d = {"trigger": trig, "equity_at_trigger": eq_at, "peak": peak, "dd_pct": round((peak - eq_at) / peak * 100, 2)}
    for sn, s in (("E2_stream", e2), ("E1_stream", e1)):
        after = s[s.entry_utc >= ts]
        p = after.pnl_usd.to_numpy()
        eq = eq_at + np.r_[0, np.cumsum(p)]
        pk = np.maximum.accumulate(eq)
        yr = after.groupby(after.entry_utc.dt.year).pnl_usd.sum().round(2).to_dict()
        d[sn] = {"trades_missed": int(len(after)), "net_if_continued": round(float(p.sum()), 2),
                 "final_if_continued": round(float(eq[-1]), 2), "min_equity_if_continued": round(float(eq.min()), 2),
                 "min_equity_time": str(after.exit_utc.iloc[int(np.argmin(eq[1:]))]) if len(p) else None,
                 "max_dd_pct_if_continued": round(float(((pk - eq) / pk).max() * 100), 2),
                 "first_12m_net": round(float(after[after.entry_utc < ts + pd.Timedelta(days=365)].pnl_usd.sum()), 2),
                 "by_year": {int(k): v for k, v in yr.items()},
                 "by_split": {k: round(float(after[[split_of(x) == k for x in after.entry_utc]].pnl_usd.sum()), 2)
                              for k in SPLITS}}
    inv[name] = d
# per-trade risk vs guard size
rp = (e2.risk_usd / (START + e2.pnl_usd.cumsum().shift(1).fillna(0))) * 100
inv["guard_vs_trade_risk"] = {"median_actual_risk_pct": round(float(rp.median()), 2), "mean_actual_risk_pct": round(float(rp.mean()), 2),
                              "losses_to_hit_10pct_at_median": round(10 / float(rp.median()), 1),
                              "losses_to_hit_15pct_at_median": round(15 / float(rp.median()), 1),
                              "win_rate_E2": round(float((e2.pnl_usd > 0).mean()), 3)}
# how often a 10 % / 15 % DD from a running peak happens in the uncapped stream
for L in (10, 15):
    eq = START + np.r_[0, np.cumsum(e2.pnl_usd.to_numpy())]
    cnt, pk, inside = 0, eq[0], False
    for v in eq:
        if v >= pk:
            pk, inside = v, False
        elif (pk - v) / pk * 100 >= L and not inside:
            cnt, inside = cnt + 1, True
    inv["guard_vs_trade_risk"][f"dd{L}_episodes_in_E2_uncapped"] = cnt
res["1_investigation"] = inv

# =============================================================== 2. policy grid, fitted on TRAIN only
train = e2[e2.entry_utc < pd.Timestamp(SPLITS["train"][1], tz="UTC")].reset_index(drop=True)
grid = []
for L, hard in ((10, 25), (15, 30)):
    a = simulate(train, "A", {"dd": L, "hard": hard}, universe)
    grid.append({"policy": "A", "dd": L, "hard": hard, **a})
    for cd, sh in product((30, 60, 90), (0, 10)):
        b = simulate(train, "B", {"dd": L, "hard": hard, "cooldown": cd, "review": 30, "shadow_n": sh}, universe)
        grid.append({"policy": "B", "dd": L, "hard": hard, "cooldown": cd, "shadow_n": sh, **b})
        for cap in (2.0, 3.0):
            c = simulate(train, "C", {"dd": L, "hard": hard, "cooldown": cd, "review": 30, "shadow_n": sh, "cap": cap,
                                      "probation": 20}, universe)
            grid.append({"policy": "C", "dd": L, "hard": hard, "cooldown": cd, "shadow_n": sh, "cap": cap, **c})
g = pd.DataFrame(grid)
g["mar"] = (g.net / START * 100) / g.max_dd_pct.replace(0, np.nan)
g.to_csv(OUT / "train_grid.csv", index=False)


def pick(pol, L):
    x = g[(g.policy == pol) & (g.dd == L) & (g.min_equity > 0.5 * START)]
    x = x if len(x) else g[(g.policy == pol) & (g.dd == L)]
    return x.sort_values(["mar", "net"], ascending=False).iloc[0].to_dict()


chosen = {f"{pol}_dd{L}": pick(pol, L) for pol in ("A", "B", "C") for L in (10, 15)}
res["2_train_grid_chosen"] = chosen

# =============================================================== 3. full-period evaluation of the chosen policies
full = {}
recs = {}
for sname, s in (("E2", e2), ("E1", e1)):
    base = simulate(s, "none", {}, universe, record=True)
    dd_b, me_b = equity_dd(s, base["taken"])
    full[f"{sname}|none(daily/weekly/streak only)"] = {**base, "max_dd_pct": round(dd_b, 2), "min_equity": round(me_b, 2),
                                                        **{k: v for k, v in stats(s, base["taken"]).items()},
                                                        "taken": None, "skipped": None, "events": None}
    for key, c in chosen.items():
        pol = key[0]
        p = {k: (int(v) if k in ("cooldown", "shadow_n", "dd", "hard") else v) for k, v in c.items()
             if k in ("dd", "hard", "cooldown", "shadow_n", "cap") and not (isinstance(v, float) and np.isnan(v))}
        p.update(review=30, probation=20)
        rec = simulate(s, pol, p, universe, record=True)
        recs[(sname, key)] = rec
        tk, sk = rec["taken"], rec["skipped"]
        after_resume = []
        res_times = [pd.Timestamp(e["time"]) for e in rec["events"] if e["event"].startswith("RESUME")]
        if res_times:
            first = res_times[0]
            after_resume = [i for i in tk if s.entry_utc[i] >= first]
        miss = s.loc[sk]
        full[f"{sname}|{key}"] = {
            "params": p, "final": rec["final"], "net": rec["net"], "max_dd_pct": rec["max_dd_pct"], "min_equity": rec["min_equity"],
            "return_over_dd": round((rec["net"] / START * 100) / rec["max_dd_pct"], 2) if rec["max_dd_pct"] else None,
            **stats(s, tk),
            "halts": sum(e["event"] == "DD HALT" for e in rec["events"]),
            "resumes": len(res_times),
            "hard_latch": any(e["event"].startswith("HARD") for e in rec["events"]),
            "review_fails": sum(e["event"] == "REVIEW FAIL" for e in rec["events"]),
            "trades_after_first_resume": len(after_resume),
            "net_after_first_resume": round(float(s.loc[after_resume].pnl_usd.sum()), 2) if after_resume else 0.0,
            "losses_after_first_resume": round(float(s.loc[after_resume].pnl_usd.clip(upper=0).sum()), 2) if after_resume else 0.0,
            "skipped_trades": len(sk), "skipped_net": round(float(miss.pnl_usd.sum()), 2),
            "missed_winners": int((miss.pnl_usd > 0).sum()), "missed_winner_usd": round(float(miss.pnl_usd.clip(lower=0).sum()), 2),
            "avoided_losers_usd": round(float(miss.pnl_usd.clip(upper=0).sum()), 2),
            "recovery_days_per_halt": recovery_days(s, rec),
            "by_split_net": {k: round(float(s.loc[[i for i in tk if split_of(s.entry_utc[i]) == k]].pnl_usd.sum()), 2) for k in SPLITS},
            "by_year_net": {int(y): round(float(v), 2) for y, v in s.loc[tk].groupby(s.loc[tk].entry_utc.dt.year).pnl_usd.sum().items()},
            "events": rec["events"][:40]}
res["3_full_period"] = full

# =============================================================== 4. Monte Carlo + random benchmark (E2 stream)
rng = np.random.default_rng(2026)
mc = {}
N = 300
for key in ("A_dd10", "B_dd10", "C_dd10", "A_dd15", "B_dd15", "C_dd15", "none"):
    finals, dds, ruin = [], [], 0
    for k in range(N):
        idx = rng.integers(0, len(e2), len(e2))                       # bootstrap of trade outcomes, order randomised
        s = e2.iloc[idx].reset_index(drop=True)
        s["entry_utc"] = e2.entry_utc.values                           # keep the calendar (cooldowns / reviews)
        s["exit_utc"] = e2.exit_utc.values
        if key == "none":
            r = simulate(s, "none", {}, universe)
        else:
            c = chosen[key]
            p = {kk: (int(v) if kk in ("cooldown", "shadow_n", "dd", "hard") else v) for kk, v in c.items()
                 if kk in ("dd", "hard", "cooldown", "shadow_n", "cap") and not (isinstance(v, float) and np.isnan(v))}
            p.update(review=30, probation=20)
            r = simulate(s, key[0], p, universe)
        finals.append(r["final"]); dds.append(r["max_dd_pct"]); ruin += r["min_equity"] < 0.5 * START
    f = np.array(finals)
    mc[key] = {"runs": N, "p_net_positive": round(float((f > START).mean()), 3), "median_final": round(float(np.median(f)), 2),
               "p5_final": round(float(np.percentile(f, 5)), 2), "p95_final": round(float(np.percentile(f, 95)), 2),
               "median_max_dd_pct": round(float(np.median(dds)), 2), "p_equity_below_250": round(ruin / N, 3)}
res["4_monte_carlo_E2_bootstrap"] = mc
# random benchmark for B: same number of halted-period trades skipped, but chosen at random among post-first-halt trades
rb = {}
for key in ("B_dd10", "B_dd15", "C_dd10", "C_dd15"):
    rec = recs[("E2", key)]
    halts = [pd.Timestamp(e["time"]) for e in rec["events"] if e["event"] == "DD HALT"]
    if not halts:
        continue
    pool = [i for i in range(len(e2)) if e2.entry_utc[i] >= halts[0]]
    n_take = sum(1 for i in rec["taken"] if e2.entry_utc[i] >= halts[0])
    own = float(e2.loc[[i for i in rec["taken"] if e2.entry_utc[i] >= halts[0]]].pnl_usd.sum())
    sims = np.array([e2.loc[rng.choice(pool, n_take, replace=False)].pnl_usd.sum() for _ in range(2000)])
    rb[key] = {"post_first_halt_trades_taken": n_take, "of_pool": len(pool), "policy_net_after_first_halt": round(own, 2),
               "random_mean": round(float(sims.mean()), 2), "random_p5": round(float(np.percentile(sims, 5)), 2),
               "random_p95": round(float(np.percentile(sims, 95)), 2),
               "p_random_ge_policy": round(float((sims >= own).mean()), 3)}
res["5_random_resume_benchmark_E2"] = rb
(OUT / "recovery_study.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
print(json.dumps(res["1_investigation"], indent=1, default=str)[:4000])
print(g.sort_values(["dd", "policy", "mar"], ascending=[True, True, False]).to_string(index=False)[:6000])
for k, v in full.items():
    print(k, {x: v.get(x) for x in ("final", "net", "max_dd_pct", "min_equity", "return_over_dd", "pf", "trades", "halts",
                                     "resumes", "hard_latch", "net_after_first_resume", "skipped_net", "by_split_net")})
print(json.dumps(mc, indent=1)); print(json.dumps(rb, indent=1))
