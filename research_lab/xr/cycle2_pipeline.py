"""CYCLE-2 CONTINUOUS INVESTIGATION PIPELINE (research copy, 2026-12-09). JOURNAL ONLY - no orders, no production
writes (the production bar store is read-only input).

One call = one as-of run at `now`:
  1 safety checks           -> BLOCK / RESUME new entries, alert, journal (never resets a hard DD latch)
  2 trades                  -> every E6 order since `start` regenerated with library.generate on CLOSED bars only and
                               executed by the validated engine; base, cost-stress and alternative replays
  3 capital scenarios       -> A $2,500 and B $10,000 (1 %), production sizing/halts/latch, realistic swap,
                               safety-block windows; independent of each other
  4 decisions               -> DecisionEngine (E6, paper) + decision_policy for every H4 close not yet journalled
  5 investigations          -> one dossier per closed trade (written once, atomically; never duplicated)
  6 patterns                -> repeated-failure detection with exact tests + Holm
  7 prevention research     -> SIGNIFICANT patterns are pre-registered in the ledger and evaluated (never ACTIVE)
  8 daily reports           -> one per UTC day; A and B side by side
Every stage is wrapped: a failure is recorded in the status and the next run retries (state is rebuilt from the
inputs each time; dossiers/reports/ledger/journals are append-only or write-once)."""

from __future__ import annotations

import json
import tempfile
import time
import traceback
from pathlib import Path

import numpy as np
import pandas as pd

from xr.capital_scenario import SCENARIOS, simulate_account, summarize
from xr.counterfactual import Path as MPath, base_frame, run_variant, tag_orders
from xr.decision_gates import DecisionJournal
from xr.engine import Costs
from xr.investigation import build_dossier, swap_usd
from xr.learning import LearningLedger
from xr.prevention import EX_ANTE, detect_patterns, research_pattern
from xr.safety_monitor import SafetyState, check

E6 = ["ema_stack_pullback H4", "ema_pullback H4", "atr_breakout H4"]
TFM = {"H4": 240, "H1": 60}


def _atomic_json(path: Path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=1, default=str), encoding="utf-8")
    tmp.replace(path)


def closed_bars(store, tf, lo, now):
    b = store.read(tf, lo, now + pd.Timedelta(minutes=1))
    return b[b.time + pd.Timedelta(minutes=TFM[tf]) <= now].reset_index(drop=True)


def _cache_key(snap, costs_base, costs_stress, start) -> str:
    import hashlib
    blob = json.dumps({"v": 1, "snap": {n: snap[n] for n in E6}, "base": costs_base.__dict__,
                       "stress": costs_stress.__dict__, "start": str(start)}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def regenerate(store, snap, start, now, costs_base, costs_stress, spread_floor, slip_entry, cache_dir=None):
    """All E6 trades with entry in [start, now) using only bars closed at `now`; status OPEN if not finished.
    cache_dir: CLOSED trades are final (their M1 path is complete), so their rows are cached and only new / still-open
    orders are simulated again (2026-12-09: the replay spent most of its time re-simulating closed trades).
    The cache is keyed by parameters + costs + start; a CLOSED row is reused only if its exit is before the data end."""
    from agents.backtest_agent import WARMUP_BARS
    from strategies import library
    m1 = store.read("M1", start - pd.Timedelta(days=2), now)
    m1 = m1[m1.time + pd.Timedelta(minutes=1) <= now].reset_index(drop=True)
    if m1.empty:
        return pd.DataFrame(), {}, m1
    m1_last = m1.time.max()
    path = MPath(m1, spread_floor)
    rows, orders_all = [], {}
    cache, cf = {}, None
    if cache_dir is not None:
        cf = Path(cache_dir) / f"trade_cache_{_cache_key(snap, costs_base, costs_stress, start)}.pkl"
        if cf.exists():
            try:
                cdf = pd.read_pickle(cf)
                cache = {r["tag"]: r for r in cdf.to_dict("records") if pd.Timestamp(r["exit_utc"]) < m1_last}
            except Exception:  # noqa: BLE001 - a damaged cache is simply rebuilt
                cache = {}
    for name in E6:
        c = snap[name]
        fam, tf = c["family"], c["tf"]
        p = {**library.DEFAULTS.get(fam.split(":")[-1].split("+")[0], library.COMMON), **c["params"]}
        bars = closed_bars(store, tf, start - pd.Timedelta(days=400), now)
        df = pd.concat([bars[bars.time < start].tail(WARMUP_BARS), bars[bars.time >= start]], ignore_index=True)
        orders = tag_orders([o for o in library.generate(df, fam, p, tf) if start <= o.time < now],
                            f"{name}|{start.date()}")
        orders = [o for o in orders if pd.Timestamp(o.time) <= m1_last]
        for o in orders:
            orders_all[o.tag] = o
        rows += [dict(cache[o.tag]) for o in orders if o.tag in cache]
        orders = [o for o in orders if o.tag not in cache]
        if not orders:
            continue
        base = base_frame(orders, m1, costs_base)
        if base.empty:
            continue
        stress = base_frame(orders, m1, costs_stress)
        var = {v: run_variant(orders, m1, base, v, tf, costs_base).set_index("tag").r for v in
               ("BE_1R", "WIDE_1_5", "DELAY_1BAR")}
        vst = {v: run_variant(orders, m1, stress, v, tf, costs_stress).set_index("tag").r for v in
               ("BE_1R", "WIDE_1_5", "DELAY_1BAR")}
        st_r = stress.set_index("tag").r
        om = {o.tag: o for o in orders}
        sp = m1.set_index("time").spread / 100.0 if "spread" in m1 else None
        for b in base.itertuples():
            o = om[b.tag]
            orders_all[b.tag] = o
            risk = abs(b.entry - b.stop)
            pf = path.facts(b.direction, b.entry, b.stop, b.target, b.entry_utc, b.exit_utc, o.expire)
            open_ = b.exit_utc >= m1_last - pd.Timedelta(minutes=1) and b.reason == "EXPIRE" or \
                b.exit_utc >= m1_last - pd.Timedelta(minutes=1)
            rows.append({"strategy": name, "tag": b.tag, "tf": tf, "signal_utc": o.time, "entry_utc": b.entry_utc,
                         "exit_utc": b.exit_utc, "side": int(b.direction), "entry": b.entry, "stop": b.stop,
                         "target": b.target, "reason": b.reason, "r": b.r, "pnl_usd": b.pnl_usd, "risk_usd": risk,
                         "status": "OPEN" if open_ else "CLOSED",
                         "spread_entry": max(float(sp.asof(b.entry_utc)) if sp is not None else 0.0, spread_floor),
                         "cost_r": (spread_floor + slip_entry + 0.10) / risk if risk else None,
                         "r_stress": st_r.get(b.tag, 0.0),
                         **{f"r_{v}": var[v].get(b.tag, 0.0) for v in var},
                         **{f"rs_{v}": vst[v].get(b.tag, 0.0) for v in vst},
                         "r_INVALIDATION": path.invalidation_r(b.direction, b.entry, b.stop, b.entry_utc, b.exit_utc,
                                                               b.r, slip_entry), **pf})
    T = pd.DataFrame(rows)
    if cf is not None and len(T):
        tmp = cf.with_suffix(".tmp")
        T[T.status == "CLOSED"].to_pickle(tmp)
        tmp.replace(cf)
    return T, orders_all, m1


def one_position(t):
    """ONE position. Ties (same entry minute) are broken deterministically: E6 order, then tag (stable sort) -
    an unstable sort made the chosen trade flip between runs (found in the 2026 replay, 2026-12-09)."""
    t = t.assign(_prio=t.strategy.map({n: i for i, n in enumerate(E6)}).fillna(99))         .sort_values(["entry_utc", "_prio", "tag"], kind="mergesort").drop(columns="_prio")
    busy, keep = None, []
    for r in t.itertuples():
        if busy is not None and r.entry_utc < busy:
            continue
        keep.append(r.Index)
        busy = r.exit_utc if r.status == "CLOSED" else pd.Timestamp.max.tz_localize("UTC")
    return t.loc[keep]


def add_regimes(T, store, start, now):
    from xr.regime import classify
    h4 = closed_bars(store, "H4", start - pd.Timedelta(days=500), now)
    h1 = closed_bars(store, "H1", start - pd.Timedelta(days=500), now)
    reg = classify(h4, h1)[["avail", "direction", "vol", "vol_pct", "vol_change", "abnormal", "atr", "adx", "er",
                            "ext_atr"]].dropna(subset=["vol_pct"])
    reg["avail"] = pd.to_datetime(reg.avail, utc=True).astype("datetime64[us, UTC]")
    reg = reg.sort_values("avail")
    if T.empty:
        return T, reg
    T = T.copy()
    for c in ("entry_utc", "exit_utc", "signal_utc"):
        T[c] = pd.to_datetime(T[c], utc=True).astype("datetime64[us, UTC]")
    a = pd.merge_asof(T[["tag", "signal_utc"]].sort_values("signal_utc"), reg, left_on="signal_utc", right_on="avail")
    T = T.merge(a.drop(columns=["signal_utc"]).add_prefix("in_").rename(columns={"in_tag": "tag"}), on="tag")
    b = pd.merge_asof(T[["tag", "exit_utc"]].sort_values("exit_utc"), reg[["avail", "direction", "atr"]],
                      left_on="exit_utc", right_on="avail")
    T = T.merge(b[["tag", "direction", "atr"]].rename(columns={"direction": "out_direction", "atr": "out_atr"}), on="tag")
    s = T.side
    T["f_AGAINST_REGIME"] = ((s == 1) & T.in_direction.isin(["strong_down", "weak_down"])) | \
                            ((s == -1) & T.in_direction.isin(["strong_up", "weak_up"]))
    T["f_CHOPPY_OR_RANGE"] = T.in_direction.isin(["choppy", "range"])
    T["f_HIGH_VOL"] = T.in_vol == "high"
    T["f_REGIME_TRANSITION"] = (T.in_vol_change == "expansion") | (T.in_abnormal == 1)
    T["f_HIGH_COST"] = T.cost_r > 0.05
    return T, reg


def run(*, settings, store, store_root: Path, out_dir: Path, start, now, hist_dir: Path, decisions: bool = True,
        proven: tuple = ()) -> dict:
    t0 = time.time()
    out = Path(out_dir)
    for d in ("investigations", "daily_reports"):
        (out / d).mkdir(parents=True, exist_ok=True)
    start, now = pd.Timestamp(start), pd.Timestamp(now)
    status = {"run_utc": str(now), "start": str(start), "orders_sent": 0, "errors": {}}
    prev = {}
    if (out / "cycle2_status.json").exists():
        try:
            prev = json.loads((out / "cycle2_status.json").read_text(encoding="utf-8"))
        except ValueError:
            prev = {}
    c = settings["costs"]
    cr = settings["costs_realistic"]
    BASE = Costs(c["spread_floor"], c["slippage_entry"], c["slippage_stop"], c["contract_size"], c["commission_per_lot"])
    STRESS = Costs(c["spread_floor"] * 2, c["slippage_entry"] * 2, c["slippage_stop"] * 2, c["contract_size"],
                   c["commission_per_lot"])
    swaps = {"long": cr["swap_long_usd_per_lot"], "short": cr["swap_short_usd_per_lot"],
             "triple": int(cr.get("triple_swap_weekday", 2))}
    # 1 safety ---------------------------------------------------------------------------------------------------
    safe = SafetyState(out)
    res = check(store, store_root, now, settings["risk"], prev.get("scenarios"), safe.load(),
                settings["risk"]["max_spread_usd"])
    sstate = safe.update(res)
    status["safety"] = {"ok": res["ok"], "blocked_new_entries": sstate["blocked"], "reasons": res["reasons"],
                        "windows": len(sstate["windows"]), "latches": sstate.get("latches", {})}
    # 2 trades ---------------------------------------------------------------------------------------------------
    snap = {f"{x['family']} {x['tf']}": x for x in json.loads((settings.root / "reports/next_improvement_phase/"
            "experiments/E2_corrected_execution/run/candidates_snapshot.json").read_text())}
    T, orders, m1 = regenerate(store, snap, start, now, BASE, STRESS, c["spread_floor"], c["slippage_entry"],
                               cache_dir=out)
    status["data_last_m1"] = str(m1.time.max()) if len(m1) else None
    if T.empty:
        status.update({"note": "no E6 signals since start", "seconds": round(time.time() - t0, 1)})
        _daily_reports(out, start, now, pd.DataFrame(), pd.DataFrame(), {}, status)
        _atomic_json(out / "cycle2_status.json", status)
        return status
    T, reg = add_regimes(T, store, start, now)
    T["swap_001"] = [swap_usd(r.side, r.entry_utc, r.exit_utc, 0.01, swaps["long"], swaps["short"], swaps["triple"])
                     for r in T.itertuples()]
    T["period"] = "forward"
    T.to_csv(out / "forward_trades_all_signals.csv", index=False)
    P = one_position(T)
    Pc = P[P.status == "CLOSED"]
    status["trades"] = {"signals": int(len(T)), "one_position": int(len(P)), "closed": int(len(Pc)),
                        "open": int((P.status == "OPEN").sum())}
    # 3 capital scenarios (independent) ------------------------------------------------------------------------------
    from xr.broker import load_spec
    from xr.db import DB
    from xr.risk import RiskEngine
    eng = RiskEngine(settings, load_spec(settings.root / "data/context/broker_spec.json"),
                     DB(Path(tempfile.mkdtemp()) / "c.sqlite3"), mode="paper", control_dir=Path(tempfile.mkdtemp()))
    sc_rows, scen = {}, {}
    for name, cap in SCENARIOS.items():
        o, lat = simulate_account(Pc, cap, eng, settings["risk"], blocked=lambda ts: SafetyState.blocked_at(sstate, ts))
        o["tag"] = Pc.sort_values("entry_utc").tag.to_numpy()
        o.to_csv(out / f"scenario_{name}.csv", index=False)
        sc_rows[name] = o.set_index("tag")
        scen[name] = summarize(o, cap, lat)
        if sstate.get("latches", {}).get(name) and not scen[name]["dd_latch_utc"]:
            scen[name]["dd_latch_utc"], scen[name]["trading_allowed"] = sstate["latches"][name], False
    status["scenarios"] = scen
    # 4 decisions ------------------------------------------------------------------------------------------------
    if decisions:
        try:
            status["decisions"] = _decisions(settings, store, out, start, now, sstate, T)
        except Exception as e:  # noqa: BLE001
            status["errors"]["decisions"] = f"{type(e).__name__}: {e}"[:300]
    # 5 investigations -------------------------------------------------------------------------------------------
    hist = json.loads((hist_dir / "cycle1_result.json").read_text())
    avoid = set(hist["diagnosis"].get("avoidance_grade_signs", []))
    caution = set(hist["diagnosis"].get("caution_signs", []))
    alt_status = {"BE_1R": "REJECTED (cycle1 H1)", "WIDE_1_5": "REJECTED (cycle1 H2)",
                  "DELAY_1BAR": "REJECTED (cycle1 H4)", "INVALIDATION_diag": "NOT_PREREGISTERED (diagnostic)"}
    alt_hist = {k: v.get("on_all_mean_delta") for k, v in hist["counterfactuals"].items() if "on_all_mean_delta" in v}
    fw_alt = {"WAIT": float((-Pc.r).sum()), **{k: float((Pc[f"r_{k}"] - Pc.r).sum()) for k in
              ("DELAY_1BAR", "BE_1R", "WIDE_1_5", "INVALIDATION")}} if len(Pc) else {}
    jmap = {}
    jf = out / "decision_journal.jsonl"
    if jf.exists():
        for x in open(jf, encoding="utf-8"):
            if x.strip():
                rr = json.loads(x)["record"]
                jmap[rr["ts"]] = rr
    new = 0
    for r in Pc.itertuples():
        f = out / "investigations" / (r.tag.replace("|", "_").replace(":", "").replace(" ", "_") + ".json")
        if f.exists():
            continue                                           # write-once: no duplicates, restart-safe
        other = T[(T.strategy != r.strategy) & (T.signal_utc <= r.signal_utc) &
                  (T.signal_utc >= r.signal_utc - pd.Timedelta(hours=4))]
        d = build_dossier(
            {"strategy": r.strategy, "tag": r.tag, "tf": r.tf, "signal_utc": r.signal_utc, "entry_utc": r.entry_utc,
             "exit_utc": r.exit_utc, "side": r.side, "entry": r.entry, "stop": r.stop, "target": r.target,
             "reason": r.reason, "r": r.r, "pnl_usd": r.pnl_usd, "spread_entry": r.spread_entry},
            regime_in={k[3:]: getattr(r, k) for k in r._fields if k.startswith("in_")},
            regime_out={"direction": r.out_direction, "atr": r.out_atr},
            path={k: getattr(r, k) for k in ("mfe_r", "mae_r", "minutes", "stop_then_target", "gap_through_stop")},
            costs={"spread_floor": c["spread_floor"], "slippage_entry": c["slippage_entry"],
                   "slippage_stop": c["slippage_stop"]}, swaps=swaps,
            scenario_rows={k: v.loc[r.tag].to_dict() for k, v in sc_rows.items()},
            alternatives={"WAIT": 0.0, "DELAY_1BAR": r.r_DELAY_1BAR, "BE_1R": r.r_BE_1R, "WIDE_1_5": r.r_WIDE_1_5,
                          "INVALIDATION_diag": r.r_INVALIDATION, "HALF_SIZE": 0.5 * r.r},
            other_signal=({"strategy": other.strategy.iat[-1], "same_side": bool(other.side.iat[-1] == r.side),
                           "r": round(float(other.r.iat[-1]), 3)} if len(other) else None),
            decision=(lambda jr: None if jr is None else {"engine": jr["engine"], "policy": jr["policy"],
                      "why": "; ".join(jr.get("why") or []), "evidence_summary": jr.get("evidence_summary")})(
                jmap.get(str(pd.Timestamp(r.signal_utc) + pd.Timedelta(minutes=1)))),
            avoidance_signs=avoid, caution_signs=caution, alt_status=alt_status, alt_history=alt_hist,
            proven=proven)
        if d["preventability"]:
            d["preventability"]["G_cost_on_other_trades"]["forward_so_far"] = {
                k: {"net_delta_R_all_forward_trades": round(v, 2),
                    "helps_overall": v > 0} for k, v in fw_alt.items()}
        d["investigated_at"] = str(now)
        _atomic_json(f, d)
        new += 1
    alld = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((out / "investigations").glob("*.json"))]
    keep = set(Pc.tag)
    dossiers = [d for d in alld if d["id"] in keep]
    status["investigations"] = {"total": len(dossiers), "new_this_run": new,
                                "orphan_dossiers": [d["id"] for d in alld if d["id"] not in keep]}
    # 6 patterns -----------------------------------------------------------------------------------------------------
    fwd = pd.DataFrame([{"id": d["id"], "outcome": d["diagnosis"]["outcome"], "verdict": d["verdict"],
                         "cause_unknown": d.get("cause") == "UNKNOWN",
                         "quality": d["diagnosis"]["decision_quality"],
                         "codes": [x["code"] for x in d["diagnosis"]["factors"]]} for d in dossiers])
    hd = pd.read_csv(hist_dir / "cycle1_diagnoses.csv")
    hl = hd[hd.outcome == "LOSS"]
    hist_share = (hl.codes.fillna("").str.split("|").explode().value_counts() / len(hl)).to_dict()
    sprt = _sprt(settings, Pc)
    patterns = detect_patterns(fwd, hist_share, sprt=sprt) if len(fwd) else []
    status["patterns"] = {p["code"]: p["status"] for p in patterns}
    _atomic_json(out / "patterns.json", patterns)
    # 7 prevention research ------------------------------------------------------------------------------------------
    led = LearningLedger(out / "learning_ledger_cycle2.jsonl")
    research = []
    sig = [p for p in patterns if p["status"] == "SIGNIFICANT" and not p["code"].startswith("STRATEGY_DECAY")]
    if sig:
        H = pd.read_csv(hist_dir / "cycle1_trades.csv")
        H = H[H.period != "forward"]                      # the live forward replaces cycle 1's 2026 rows
        H["entry_utc"] = pd.to_datetime(H.entry_utc, utc=True)
        H["outcome"] = np.where(H.r > 0.05, "WIN", np.where(H.r < -0.05, "LOSS", "FLAT"))
        F = Pc.assign(outcome=np.where(Pc.r > 0.05, "WIN", np.where(Pc.r < -0.05, "LOSS", "FLAT")))
        cols = ["period", "entry_utc", "r", "r_stress", "outcome", "r_BE_1R", "r_WIDE_1_5", "r_DELAY_1BAR",
                "rs_BE_1R", "rs_WIDE_1_5", "rs_DELAY_1BAR"] + [f"f_{x}" for x in EX_ANTE]
        TT = pd.concat([H[cols], F[cols]], ignore_index=True)
        for x in EX_ANTE:
            TT[f"f_{x}"] = TT[f"f_{x}"].astype(bool)
        tests = 6 + sum(1 for k in led.state() if k.startswith("cycle2_"))
        for p in sig:
            research.append(research_pattern(p, TT, led, tests, str(now), int(len(Pc) // 30)))
            tests = 6 + sum(1 for k in led.state() if k.startswith("cycle2_"))
    if research:
        with open(out / "prevention_research.jsonl", "a", encoding="utf-8") as fh:
            for r in research:
                fh.write(json.dumps(r, default=str) + "\n")
    status["prevention_research_this_run"] = research
    status["ledger"] = {k: v["stage"] for k, v in led.state().items()}
    # 8 daily reports ------------------------------------------------------------------------------------------------
    _daily_reports(out, start, now, Pc, fwd, sc_rows, status, patterns, research, sstate)
    status["seconds"] = round(time.time() - t0, 1)
    _atomic_json(out / "cycle2_status.json", status)
    return status


def _sprt(settings, Pc):
    from agents.statistical_health import SPRT, baseline
    lab = pd.read_csv(settings.root / "reports/next_improvement_phase/strategy_validation/lab_trades_with_asof_regime.csv")
    lab = lab[pd.to_datetime(lab.entry_utc, utc=True) < pd.Timestamp("2024-01-01", tz="UTC")]
    out = {}
    for n in E6:
        b = baseline(lab[lab.strategy == n].r)
        st, hit = SPRT(b["mu0"], b["sigma"], alpha=0.01).run(list(Pc[Pc.strategy == n].sort_values("exit_utc").r))
        out[n] = {"sprt_verdict": st.verdict, "llr": round(st.llr, 3), "n": int((Pc.strategy == n).sum())}
    return out


def _decisions(settings, store, out, start, now, sstate, T) -> dict:
    """Engine + policy decision for each H4 close in [start, now) not yet journalled (append-only, hash chain)."""
    from agents.decision_engine import AsOfStore, DecisionEngine
    from xr.broker import load_spec
    from xr.db import DB
    from xr.decision_policy import decide
    from xr.risk import RiskEngine, RiskState
    j = DecisionJournal(out / "decision_journal.jsonl")
    done = set()
    if j.path.exists():
        ok, _ = j.verify()
        if not ok:
            raise RuntimeError("decision journal hash chain broken - not appending (fail closed)")
        done = {json.loads(x)["record"]["ts"] for x in open(j.path, encoding="utf-8") if x.strip()}
    h4 = closed_bars(store, "H4", start - pd.Timedelta(hours=4), now)
    stamps = [t + pd.Timedelta(hours=4, minutes=1) for t in h4.time if t + pd.Timedelta(hours=4) >= start]
    stamps = [s for s in stamps if s <= now and str(s) not in done]
    if not stamps:
        return {"new": 0, "total": len(done)}
    db = DB(Path(tempfile.mkdtemp()) / "d.sqlite3")
    eng = RiskEngine(settings, load_spec(settings.root / "data/context/broker_spec.json"), db, mode="paper",
                     control_dir=Path(tempfile.mkdtemp()))
    de = DecisionEngine(settings, db, store, eng, None)
    snap = json.loads((settings.root / "reports/next_improvement_phase/experiments/E2_corrected_execution/run/"
                       "candidates_snapshot.json").read_text())
    cands = [{**c, "name": f"{c['family']} {c['tf']}", "status": "UNPROVEN"} for c in snap
             if f"{c['family']} {c['tf']}" in E6]
    de.eligible = lambda mode: [dict(x) for x in cands]
    n = 0
    for s in stamps:
        rs = RiskState(balance=10000, equity=10000, peak_equity=10000, day_start_equity=10000,
                       week_start_equity=10000, reconciled=True)
        rec = de.decide(now=s, mode="paper", risk_state=rs, record=False)
        reg = rec["evidence"].get("1_market_condition") or {}
        pol = decide(rec, mode="paper", data_ok=not SafetyState.blocked_at(sstate, s),
                     data_reasons=["safety block"], snapshot={"regime_dir": reg.get("direction"),
                                                              "vol": reg.get("volatility")}, now=s)
        sig = T[(T.signal_utc >= s - pd.Timedelta(minutes=1)) & (T.signal_utc <= s)]
        ev = rec.get("evidence") or {}
        evs = {"regime": reg.get("label") or f"{reg.get('direction')}/{reg.get('volatility')}",
               "higher_tf": ev.get("2_higher_timeframe"), "liquidity_h1": (ev.get("3_liquidity") or {}).get("h1"),
               "levels": ev.get("4_levels"), "events_next_24h": (ev.get("5_events") or {}).get("next_24h"),
               "supports_buy": ev.get("7_supports_buy"), "supports_sell": ev.get("8_supports_sell"),
               "matching": ev.get("6_matching_strategies"), "engine_why": ev.get("13_why")}
        j.append({"ts": str(s), "engine": rec["action"], "policy": pol["action"], "why": pol["why"][:3],
                  "evidence_summary": json.loads(json.dumps(evs, default=str)),
                  "strategy": pol["strategy"], "signal_present": bool(len(sig)),
                  "signal_r": [round(float(x), 3) for x in sig.r] if len(sig) else [],
                  "signal_status": list(sig.status) if len(sig) else []})
        n += 1
    return {"new": n, "total": len(done) + n}


def _decision_quality(out, fwd, day=None):
    q = {"correct_decision_loss": 0, "incorrect_decision_profit": 0, "should_have_been_wait": 0,
         "correctly_avoided": 0, "missed_winner_by_wait": 0, "unavoidable_losses": 0, "potentially_preventable": 0,
         "unknown_cause": 0}
    if len(fwd):
        q["correct_decision_loss"] = int((fwd.quality == "GOOD_DECISION_BAD_OUTCOME").sum())
        q["incorrect_decision_profit"] = int((fwd.quality == "BAD_DECISION_GOOD_OUTCOME").sum())
        q["should_have_been_wait"] = int(fwd.quality.str.startswith("BAD_DECISION").sum())
        q["unavoidable_losses"] = int(fwd.verdict.isin(["UNAVOIDABLE_NORMAL_VARIANCE", "EXECUTION_OR_GAP_IMPACT"]).sum())
        q["potentially_preventable"] = int((fwd.verdict == "POTENTIALLY_AVOIDABLE").sum())
        q["unknown_cause"] = int(fwd.cause_unknown.sum()) if "cause_unknown" in fwd else 0
    jf = out / "decision_journal.jsonl"
    if jf.exists():
        for x in open(jf, encoding="utf-8"):
            if not x.strip():
                continue
            r = json.loads(x)["record"]
            if day is not None and not r["ts"].startswith(day):
                continue
            if r["policy"] not in ("BUY", "SELL") and r["signal_present"]:
                closed = [v for v, s in zip(r["signal_r"], r["signal_status"]) if s == "CLOSED"]
                if closed and np.mean(closed) < 0:
                    q["correctly_avoided"] += 1
                elif closed and np.mean(closed) > 0:
                    q["missed_winner_by_wait"] += 1
    return q


def _daily_reports(out, start, now, Pc, fwd, sc_rows, status, patterns=(), research=(), sstate=None):
    rep_dir = out / "daily_reports"
    days = pd.date_range(start.normalize(), now.normalize(), freq="D", tz="UTC")
    jrows = []
    jf = out / "decision_journal.jsonl"
    if jf.exists():
        jrows = [json.loads(x)["record"] for x in open(jf, encoding="utf-8") if x.strip()]
    J = pd.DataFrame(jrows)
    dmap = {}
    for p in sorted((out / "investigations").glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        dmap.setdefault(str(pd.Timestamp(d["exit_utc"]).date()), []).append(d)
    for day in days:
        ds = str(day.date())
        f = rep_dir / f"{ds}.md"
        final = day + pd.Timedelta(days=1) <= now
        if f.exists() and final and "(partial)" not in f.read_text(encoding="utf-8")[:200]:
            continue                                            # completed days are written once
        dj = J[J.ts.str.startswith(ds)] if len(J) else J
        ddos = dmap.get(ds, [])
        L = [f"# Daily autonomous report {ds}{'' if final else ' (partial)'}",
             f"generated {now} - research copy, journal only, 0 orders", ""]
        L.append(f"**Decisions:** {len(dj)} (policy BUY {int((dj.policy == 'BUY').sum()) if len(dj) else 0} / "
                 f"SELL {int((dj.policy == 'SELL').sum()) if len(dj) else 0} / WAIT "
                 f"{int((~dj.policy.isin(['BUY', 'SELL'])).sum()) if len(dj) else 0}); engine-only actions are in "
                 "decision_journal.jsonl")
        L.append("")
        L.append("| Scenario | Closed today | Winners | Losses | Net $ today | Net R today | Equity | Max DD % | Latch | Skips today |")
        L.append("|---|---|---|---|---|---|---|---|---|---|")
        for name, o in sc_rows.items():
            oo = o.reset_index()
            ids = [d["id"] for d in ddos]
            od = oo[oo.tag.isin(ids)]
            tk = od[od.taken.astype(bool)]
            eq_before = oo[pd.to_datetime(oo.entry_utc, utc=True) < day + pd.Timedelta(days=1)]
            eqv = float(eq_before.equity.iloc[-1]) if len(eq_before) else SCENARIOS[name]
            sc = status.get("scenarios", {}).get(name, {})
            L.append(f"| {name} | {len(tk)} | {int((tk.pnl > 0).sum())} | {int((tk.pnl < 0).sum())} | "
                     f"{tk.pnl.sum():+,.2f} | {tk.r.sum():+.2f} | {eqv:,.2f} | {sc.get('max_dd_pct')} | "
                     f"{sc.get('dd_latch_utc') or 'no'} | {od[~od.taken.astype(bool)].why.value_counts().to_dict()} |")
        L.append("")
        if ddos:
            L.append("| Trade | Strategy | Outcome | R | Verdict | Decision quality | Factors |")
            L.append("|---|---|---|---|---|---|---|")
            for d in ddos:
                L.append(f"| {d['entry_utc'][:16]} | {d['strategy']} | {d['diagnosis']['outcome']} | "
                         f"{d['actual']['exit']['r']} | {d['verdict']} | {d['diagnosis']['decision_quality']} | "
                         f"{', '.join(x['code'] for x in d['diagnosis']['factors'])} |")
            cf = {}
            for d in ddos:
                if d["diagnosis"]["outcome"] == "LOSS":
                    for k, v in d["counterfactual"]["alternatives"].items():
                        if v["delta_r"] is not None and v["delta_r"] > 0:
                            cf[k] = cf.get(k, 0) + 1
            L.append("")
            L.append(f"**Counterfactual opportunities on today's losses** (diagnostic, not knowable at entry): {cf or 'none'}")
        else:
            L.append("No trade closed today.")
        q = _decision_quality(out, fwd, ds)
        L += ["", f"**Decision quality (cumulative trades / today's decisions):** {q}",
              f"**Strategy-wise (cumulative closed):** " + (", ".join(
                  f"{s}: {len(g)} trades, {g.r.sum():+.2f}R" for s, g in Pc.groupby('strategy')) if len(Pc) else "none"),
              f"**Repeated-failure patterns:** " + (", ".join(f"{p['code']}={p['status']}" for p in patterns
                                                               if p['status'] != 'INSUFFICIENT') or "none beyond INSUFFICIENT"),
              f"**Research hypotheses created this run:** {sum(len(r.get('solutions', {})) for r in research)}",
              f"**Safety:** {'BLOCKED: ' + '; '.join(status.get('safety', {}).get('reasons', [])) if (sstate or {}).get('blocked') else 'all checks pass'}; "
              f"execution: NO_EVIDENCE (no fills); data last M1 {status.get('data_last_m1')}",
              f"**Errors this run:** {status.get('errors') or 'none'}"]
        tmp = f.with_suffix(".tmp")
        tmp.write_text("\n".join(L) + "\n", encoding="utf-8")
        tmp.replace(f)
