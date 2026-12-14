"""SELF-LEARNING CYCLE 1 (research copy). Follows PREREGISTRATION.md (sha256 in PREREGISTRATION.sha256) exactly.
OBSERVE (regenerate every E6 trade 2004-2026 with the validated engine, parity vs stored lab trades) -> DIAGNOSE
(failure_intel on every trade) -> diagnostic validity of ex-ante factors -> COUNTERFACTUALS on the same path ->
HYPOTHESES H1-H6 evaluated with the pre-registered criteria -> ledger + playbook update (never ACTIVE).
No orders, no production access (reads the NEXT bar store only). Usage: python cycle1.py [--quick]"""
import json, sys, time
from pathlib import Path
import numpy as np
import pandas as pd
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from agents.backtest_agent import WARMUP_BARS                  # noqa: E402
from strategies import library                                 # noqa: E402
from xr import config                                          # noqa: E402
from xr.data.store import Store                                # noqa: E402
from xr.engine import Costs                                    # noqa: E402
from xr.regime import classify                                 # noqa: E402
from xr.counterfactual import Path as MPath, base_frame, run_variant, tag_orders   # noqa: E402
from xr.failure_intel import diagnose                          # noqa: E402
from xr.method_discovery import (Hypothesis, diagnostic_validity, evaluate, holm, max_dd,   # noqa: E402
                                 paired_bootstrap_p, random_skip_pct)
from xr.learning import LearningLedger, Situation, SituationPlaybook   # noqa: E402

OUT = Path(__file__).parent
QUICK = "--quick" in sys.argv
E6 = ["ema_stack_pullback H4", "ema_pullback H4", "atr_breakout H4"]
YEARS = range(2012, 2014) if QUICK else range(2004, 2027)
END = pd.Timestamp("2026-12-01", tz="UTC")
s = config.load()
assert (s.raw.get("safety") or {}).get("LIVE_TRADING") is False
store = Store(s.path("historical"))
c = s["costs"]
BASE = Costs(c["spread_floor"], c["slippage_entry"], c["slippage_stop"], c["contract_size"], c["commission_per_lot"])
STRESS = Costs(c["spread_floor"] * 2, c["slippage_entry"] * 2, c["slippage_stop"] * 2, c["contract_size"],
               c["commission_per_lot"])
COST_USD = c["spread_floor"] + c["slippage_entry"] + c["slippage_stop"]
VARIANTS = ["BE_1R", "WIDE_1_5", "DELAY_1BAR"]
t0 = time.time()
log = lambda m: print(f"[{time.time() - t0:7.0f}s] {m}", flush=True)


def period(ts):
    y = ts.year
    return "never_seen" if y <= 2013 else "train" if y <= 2021 else "validation" if y <= 2023 else \
        "oos" if y <= 2025 else "forward"


# ---------------------------------------------------------------- regimes (as-of), 2003-2026, + parity vs stored
f_reg = OUT / "regimes_H4_2003_2026.parquet"
if f_reg.exists():
    reg = pd.read_parquet(f_reg)
else:
    h4 = store.read("H4", pd.Timestamp("2003-01-01", tz="UTC"), END + pd.Timedelta(days=1))
    h1 = store.read("H1", pd.Timestamp("2003-01-01", tz="UTC"), END + pd.Timedelta(days=1))
    cal = pd.read_parquet(ROOT / "data/context/calendar.parquet")
    reg = classify(h4, h1, cal.time)[["time", "avail", "direction", "vol", "vol_change", "abnormal", "atr"]]
    reg.to_parquet(f_reg, index=False)
stored = pd.read_parquet(ROOT / "data/processed/regime_lab/regimes_H4.parquet")[["time", "direction", "vol"]]
pm = stored.merge(reg[["time", "direction", "vol"]], on="time", suffixes=("_s", "_n"))
pm = pm[pm.time >= pd.Timestamp("2015-01-01", tz="UTC")]
regime_parity = {"rows": int(len(pm)), "direction_match": round(float((pm.direction_s == pm.direction_n).mean()), 4),
                 "vol_match": round(float((pm.vol_s == pm.vol_n).mean()), 4)}
log(f"regime parity {regime_parity}")
reg = reg.assign(avail=pd.to_datetime(reg.avail, utc=True).astype("datetime64[us, UTC]")).sort_values("avail")

# ---------------------------------------------------------------- OBSERVE: regenerate orders + base/stress/variants
snap = {f"{x['family']} {x['tf']}": x for x in json.loads((ROOT / "reports/next_improvement_phase/experiments/"
        "E2_corrected_execution/run/candidates_snapshot.json").read_text())}
rows = []
for name in E6:
    cand = snap[name]
    fam, tf = cand["family"], cand["tf"]
    p = {**library.DEFAULTS.get(fam.split(":")[-1].split("+")[0], library.COMMON), **cand["params"]}
    for y in YEARS:
        lo, hi = pd.Timestamp(f"{y}-01-01", tz="UTC"), min(pd.Timestamp(f"{y + 1}-01-01", tz="UTC"), END)
        bars = store.read(tf, lo - pd.Timedelta(days=400), hi)
        if bars.empty:
            continue
        df = pd.concat([bars[bars.time < lo].tail(WARMUP_BARS), bars[bars.time >= lo]], ignore_index=True)
        orders = tag_orders([o for o in library.generate(df, fam, p, tf) if lo <= o.time < hi], f"{name}|{y}")
        if not orders:
            continue
        m1 = store.read("M1", lo, hi + pd.Timedelta(days=15))
        base = base_frame(orders, m1, BASE)
        stress = base_frame(orders, m1, STRESS)
        var = {v: run_variant(orders, m1, base, v, tf, BASE).set_index("tag").r for v in VARIANTS}
        vst = {v: run_variant(orders, m1, stress, v, tf, STRESS).set_index("tag").r for v in VARIANTS}
        path = MPath(m1, c["spread_floor"])
        omap = {o.tag: o for o in orders}
        st_r = stress.set_index("tag").r
        for b in base.itertuples():
            o = omap[b.tag]
            risk = abs(b.entry - b.stop)
            pf = path.facts(b.direction, b.entry, b.stop, b.target, b.entry_utc, b.exit_utc, o.expire)
            rows.append({"strategy": name, "tag": b.tag, "entry_utc": b.entry_utc, "exit_utc": b.exit_utc,
                         "side": int(b.direction), "entry": b.entry, "stop": b.stop, "target": b.target,
                         "reason": b.reason, "r": b.r, "risk_usd": risk, "cost_r": COST_USD / risk if risk else None,
                         "target_r": abs(b.target - b.entry) / risk if b.target is not None and risk else None,
                         "r_stress": st_r.get(b.tag, 0.0),
                         **{f"r_{v}": var[v].get(b.tag, 0.0) for v in VARIANTS},
                         **{f"rs_{v}": vst[v].get(b.tag, 0.0) for v in VARIANTS},
                         "r_INVALIDATION": path.invalidation_r(b.direction, b.entry, b.stop, b.entry_utc, b.exit_utc,
                                                               b.r, c["slippage_entry"]),
                         **pf})
        log(f"{name} {y}: {len(base)} trades")
T = pd.DataFrame(rows)
T["entry_utc"] = pd.to_datetime(T.entry_utc, utc=True)
T["exit_utc"] = pd.to_datetime(T.exit_utc, utc=True)
T["period"] = T.entry_utc.map(period)

# parity vs the stored lab trades (2014-26) and never-seen trades (2004-13)
lab = pd.read_csv(ROOT / "reports/next_improvement_phase/strategy_validation/lab_trades_with_asof_regime.csv")
lab["entry_utc"] = pd.to_datetime(lab.entry_utc, utc=True, format="mixed")
old = []
for n in E6:
    x = pd.read_parquet(ROOT / f"data/processed/never_seen_2004_2013/trades_{n.replace(' ', '_')}.parquet")
    x["strategy"] = n
    old.append(x)
old = pd.concat(old)
old["entry_utc"] = pd.to_datetime(old.entry_utc, utc=True)
ref = pd.concat([lab[lab.strategy.isin(E6)][["strategy", "entry_utc", "direction", "r"]],
                 old[["strategy", "entry_utc", "direction", "r"]]])
for d in (T, ref):
    d["entry_utc"] = d.entry_utc.astype("datetime64[us, UTC]")
mm = T.merge(ref.rename(columns={"r": "r_ref", "direction": "side"}), on=["strategy", "entry_utc", "side"], how="outer",
             indicator=True)
both = mm[mm._merge == "both"]
parity = {"regenerated": int(len(T)), "stored": int(len(ref)), "matched": int(len(both)),
          "only_regenerated": int((mm._merge == "left_only").sum()), "only_stored": int((mm._merge == "right_only").sum()),
          "r_match_lt_0.01": round(float((both.r - both.r_ref).abs().lt(0.01).mean()), 4) if len(both) else None}
parity["pass"] = bool(parity["r_match_lt_0.01"] is not None and parity["r_match_lt_0.01"] >= 0.99 and
                      parity["matched"] >= 0.99 * max(parity["regenerated"], parity["stored"]))
log(f"trade parity {parity}")
if not parity["pass"] and not QUICK:
    (OUT / "cycle1_result.json").write_text(json.dumps({"parity": parity, "regime_parity": regime_parity,
                                                         "status": "STOPPED: parity failed"}, indent=1))
    raise SystemExit("parity failed - cycle stopped (pre-registered)")

# ---------------------------------------------------------------- as-of features at entry and at exit
T = T.sort_values("entry_utc")
fe = pd.merge_asof(T[["tag", "entry_utc"]], reg.rename(columns={"direction": "regime_dir"}), left_on="entry_utc",
                   right_on="avail")
T = T.merge(fe[["tag", "regime_dir", "vol", "vol_change", "abnormal", "atr"]], on="tag")
fx = pd.merge_asof(T[["tag", "exit_utc"]].sort_values("exit_utc"), reg[["avail", "direction", "atr"]].rename(
    columns={"direction": "regime_dir_exit", "atr": "atr_exit"}), left_on="exit_utc", right_on="avail")
T = T.merge(fx[["tag", "regime_dir_exit", "atr_exit"]], on="tag")
T["vol_ratio_in_trade"] = T.atr_exit / T.atr
cal = pd.read_parquet(ROOT / "data/context/calendar.parquet")
ev = np.sort(pd.to_datetime(cal.time, utc=True).dt.tz_convert(None).to_numpy())
cal_start = pd.to_datetime(cal.time, utc=True).min()
e_np, x_np = T.entry_utc.dt.tz_convert(None).to_numpy(), T.exit_utc.dt.tz_convert(None).to_numpy()
T["news_in_trade"] = [None if e < cal_start.to_datetime64() else bool(np.searchsorted(ev, x) > np.searchsorted(ev, e))
                      for e, x in zip(e_np.astype("datetime64[ns]"), x_np.astype("datetime64[ns]"))]
side = T.side
T["f_AGAINST_REGIME"] = ((side == 1) & T.regime_dir.isin(["strong_down", "weak_down"])) | \
                        ((side == -1) & T.regime_dir.isin(["strong_up", "weak_up"]))
T["f_CHOPPY_OR_RANGE"] = T.regime_dir.isin(["choppy", "range"])
T["f_HIGH_VOL"] = T.vol == "high"
T["f_REGIME_TRANSITION"] = (T.vol_change == "expansion") | (T.abnormal == 1)
T["f_HIGH_COST"] = T.cost_r > 0.05

# ---------------------------------------------------------------- diagnostic validity of ex-ante factors
validity = {f[2:]: diagnostic_validity(T, f) for f in [c_ for c_ in T.columns if c_.startswith("f_")]}
VALID = {k for k, v in validity.items() if v["valid"]}
log(f"valid warning signs: {sorted(VALID) or 'none'}")

# ---------------------------------------------------------------- DIAGNOSE every trade
diag = []
for r in T.itertuples():
    d = diagnose({"strategy": r.strategy, "side": r.side, "entry": r.entry, "stop": r.stop, "target": r.target,
                  "r": r.r, "reason": r.reason, "regime_dir": r.regime_dir, "vol": r.vol, "vol_change": r.vol_change,
                  "abnormal": r.abnormal, "cost_r": r.cost_r, "data_ok": r.bars_missing == 0, "mfe_r": r.mfe_r,
                  "mae_r": r.mae_r, "minutes": r.minutes, "target_r": r.target_r, "stop_then_target": r.stop_then_target,
                  "gap_through_stop": r.gap_through_stop, "regime_dir_exit": r.regime_dir_exit,
                  "vol_ratio_in_trade": r.vol_ratio_in_trade, "news_in_trade": r.news_in_trade}, VALID, r.tag)
    diag.append({"tag": r.tag, "period": r.period, "outcome": d.outcome, "quality": d.decision_quality,
                 "codes": "|".join(f.code for f in d.factors), "normal_variance": d.rca["6_normal_variance"],
                 "avoidable_ex_ante": d.rca["7_avoidable_with_entry_information"]})
D = pd.DataFrame(diag)
T = T.merge(D, on=["tag", "period"])
loss = T[T.outcome == "LOSS"]
codes = loss.codes.str.split("|").explode()
diagnosis_summary = {"trades": int(len(T)), "losses": int(len(loss)),
                     "factor_share_of_losses": (codes.value_counts() / len(loss)).round(3).to_dict(),
                     "factors_per_loss_mean": round(float(loss.codes.str.count(r"\|").add(1).mean()), 2),
                     "decision_quality": T.quality.value_counts().to_dict(),
                     "normal_variance_share_of_losses": round(float(loss.normal_variance.mean()), 3),
                     "avoidable_ex_ante_share_of_losses": round(float(loss.avoidable_ex_ante.mean()), 3),
                     "bars_missing_trades": int((T.bars_missing > 0).sum()),
                     "gap_through_stop_trades": int(T.gap_through_stop.sum())}
log("diagnosis done")

# ---------------------------------------------------------------- COUNTERFACTUALS: losses vs all trades
alts = {"WAIT": 0.0 * T.r, "DELAY_1BAR": T.r_DELAY_1BAR, "BE_1R": T.r_BE_1R, "WIDE_1_5": T.r_WIDE_1_5,
        "HALF_SIZE": 0.5 * T.r, "INVALIDATION_diag": T.r_INVALIDATION}
cf = {}
for k, v in alts.items():
    cf[k] = {"on_losses_mean_delta": round(float((v - T.r)[T.outcome == "LOSS"].mean()), 3),
             "on_winners_mean_delta": round(float((v - T.r)[T.outcome == "WIN"].mean()), 3),
             "on_all_mean_delta": round(float((v - T.r).mean()), 4),
             "total_R_base": round(float(T.r.sum()), 1), "total_R_alt": round(float(v.sum()), 1)}
# another already-available strategy at the same bar (as-of): did a different E6 strategy signal within 4 h?
T = T.sort_values("entry_utc")
other = []
for r in loss.itertuples():
    w = T[(T.strategy != r.strategy) & (T.entry_utc >= r.entry_utc - pd.Timedelta(hours=4)) &
          (T.entry_utc <= r.entry_utc)]
    if len(w):
        other.append({"tag": r.tag, "other_r": float(w.r.iloc[-1]), "same_side": bool(w.side.iloc[-1] == r.side)})
cf["OTHER_STRATEGY_available_on_losses"] = {"losses_with_alternative": len(other), "losses": int(len(loss)),
                                            "alt_mean_r": round(float(np.mean([o["other_r"] for o in other])), 3)
                                            if other else None,
                                            "note": "the other strategy usually signalled the SAME side; not a "
                                                    "separate decision available ex ante"}
log("counterfactuals done")

# ---------------------------------------------------------------- METHOD DISCOVERY: H1-H6 (pre-registered)
H = [Hypothesis("H1", "was +1R then stopped (23 %)", "stop to entry after +1R", "modification", "M1 path"),
     Hypothesis("H2", "stop placement", "stop distance x1.5, same target", "modification", "M1 path"),
     Hypothesis("H3", "against regime (7 %)", "skip trades against as-of H4 direction", "filter", "as-of regime"),
     Hypothesis("H4", "entry timing / false breakout", "enter one H4 bar later", "modification", "M1 path"),
     Hypothesis("H5", "execution cost", "skip when model cost > 0.05R", "filter", "stop distance"),
     Hypothesis("H6", "range / choppy", "skip when as-of H4 regime is choppy or range", "filter", "as-of regime")]
var_r = {"H1": T.r_BE_1R, "H2": T.r_WIDE_1_5, "H4": T.r_DELAY_1BAR,
         "H3": T.r.where(~T.f_AGAINST_REGIME, 0.0), "H5": T.r.where(~T.f_HIGH_COST, 0.0),
         "H6": T.r.where(~T.f_CHOPPY_OR_RANGE, 0.0)}
var_s = {"H1": T.rs_BE_1R, "H2": T.rs_WIDE_1_5, "H4": T.rs_DELAY_1BAR,
         "H3": T.r_stress.where(~T.f_AGAINST_REGIME, 0.0), "H5": T.r_stress.where(~T.f_HIGH_COST, 0.0),
         "H6": T.r_stress.where(~T.f_CHOPPY_OR_RANGE, 0.0)}
skip = {"H3": T.f_AGAINST_REGIME, "H5": T.f_HIGH_COST, "H6": T.f_CHOPPY_OR_RANGE}
vo = T.period.isin(["validation", "oos"])
pv = {h.hid: paired_bootstrap_p((var_r[h.hid] - T.r)[vo]) for h in H}
hp = holm(pv)


def one_pos_dd(rcol):
    x = T[T.period.isin(["train", "validation", "oos", "forward"])].sort_values("entry_utc")
    busy, seq = None, []
    for r in x.itertuples():
        if busy is not None and r.entry_utc < busy:
            continue
        seq.append(rcol.loc[r.Index]); busy = r.exit_utc
    return max_dd(np.array(seq) * 5.0, 500.0) / 500.0 * 100   # $5 per R on $500 = the studies' 1 % convention


dd_base = one_pos_dd(T.r)
verdicts = {}
for h in H:
    df = pd.DataFrame({"period": T.period, "base_r": T.r, "var_r": var_r[h.hid]})
    rp = random_skip_pct(T.r[vo].to_numpy(), skip[h.hid][vo].to_numpy()) if h.hid in skip else None
    smean = float((var_s[h.hid] - T.r_stress)[vo].mean())
    v = evaluate(h, df, hp[h.hid], round(smean, 4), dd_base, one_pos_dd(var_r[h.hid]), rand_pct=rp)
    v.stats["raw_p"] = round(pv[h.hid], 4)
    v.stats["skip_share"] = round(float(skip[h.hid].mean()), 3) if h.hid in skip else None
    verdicts[h.hid] = {"hypothesis": h.__dict__, **v.to_dict()}
log("hypotheses evaluated: " + ", ".join(f"{k}={v['status']}" for k, v in verdicts.items()))

# ---------------------------------------------------------------- confidence calibration check (strategy level)
calib = {}
for n, g in T.groupby("strategy"):
    tr = g[g.period.isin(["train", "validation"])]
    te = g[g.period.isin(["oos", "forward"])]
    from xr.decision_policy import wilson
    w = wilson(int((tr.r > 0).sum()), len(tr))
    obs = float((te.r > 0).mean()) if len(te) else None
    calib[n] = {"pred": w, "observed_oos_fwd": round(obs, 3) if obs is not None else None, "n_oos_fwd": int(len(te)),
                "inside_ci": bool(obs is not None and w.get("ci95") and w["ci95"][0] <= obs <= w["ci95"][1])}

# ---------------------------------------------------------------- LEDGER + PLAYBOOK (never ACTIVE)
if not QUICK:
    led = LearningLedger(OUT / "learning_ledger.jsonl")
    if not led.state():
        for h in H:
            v = verdicts[h.hid]
            item = f"cycle1_{h.hid}"
            led.advance(item, "OBSERVE", h.failure_pattern, {"post_mortem": "decision_brain/postmortem_result.json"})
            led.advance(item, "DIAGNOSE", "failure_intel on every E6 trade", {"diagnosis": diagnosis_summary["factor_share_of_losses"]})
            led.advance(item, "HYPOTHESIS", h.rule, {"preregistration_sha256": (OUT / "PREREGISTRATION.sha256").read_text().split()[0]})
            led.advance(item, "RESEARCH", "counterfactual on the same M1 path", {"counterfactual": "cycle1_result.json"})
            led.advance(item, "BACKTEST", "train 2014-21", {"train": v["stats"]["by_period"]["train"]})
            led.advance(item, "WALK_FORWARD", "validation 2022-23 + never-seen 2004-13",
                        {"validation": v["stats"]["by_period"]["validation"], "never_seen": v["stats"]["by_period"]["never_seen"]})
            led.advance(item, "OUT_OF_SAMPLE", "OOS 2024-25", {"oos": v["stats"]["by_period"]["oos"], "verdict": v["status"],
                                                                 "failed": v["failed"]})
            if v["status"] == "REJECTED":
                led.advance(item, "REJECTED", "pre-registered criteria failed: " + ", ".join(v["failed"]),
                            {"verdict": v["checks"]})
    sits = []
    for h in H:
        v = verdicts[h.hid]
        st = "CANDIDATE_FORWARD" if v["status"] == "CANDIDATE_FORWARD" else "REJECTED"
        cond = {"H3": {"against_regime": [True]}, "H5": {"high_cost": [True]}, "H6": {"regime_dir": ["choppy", "range"]}}
        sits.append(Situation(sid=f"cycle1_{h.hid}", conditions=cond.get(h.hid, {}), warning_signs=[h.failure_pattern],
                              suitable_strategies=E6 if st != "REJECTED" else [], wait_conditions=h.rule if h.kind == "filter" else "",
                              exit_rules=h.rule if h.kind == "modification" else "validated max-hold expiry; broker SL/TP",
                              action="WAIT" if h.kind == "filter" else "INFO",
                              confidence={"by_period": v["stats"]["by_period"], "holm_p": v["stats"]["holm_p"]},
                              evidence="self_learning/cycle1_result.json", limitations=", ".join(v["failed"]) or
                              "needs PAPER forward + operator approval", status=st))
    for k in sorted(VALID):
        sits.append(Situation(sid=f"warning_{k}", conditions={}, warning_signs=[k], status="CANDIDATE_FORWARD",
                              confidence=validity[k], evidence="self_learning/cycle1_result.json",
                              limitations="valid warning sign; no tested action yet"))
    pb = SituationPlaybook(ROOT / "knowledge" / "situation_playbook")
    pbv = pb.save(sits, "cycle 1 (pre-registered H1-H6 + diagnostic validity)", "self_learning/cycle1_result.json")
else:
    pbv = None

res = {"preregistration_sha256": (OUT / "PREREGISTRATION.sha256").read_text().split()[0], "quick": QUICK,
       "regime_parity": regime_parity, "trade_parity": parity, "validity": validity, "valid_warning_signs": sorted(VALID),
       "diagnosis": diagnosis_summary, "counterfactuals": cf, "hypotheses": verdicts, "calibration": calib,
       "portfolio_dd_base_pct": round(dd_base, 2), "playbook_version": pbv, "seconds": round(time.time() - t0)}
(OUT / ("cycle1_quick.json" if QUICK else "cycle1_result.json")).write_text(json.dumps(res, indent=1, default=str))
T.to_csv(OUT / ("cycle1_trades_quick.csv" if QUICK else "cycle1_trades.csv"), index=False)
log("written")
