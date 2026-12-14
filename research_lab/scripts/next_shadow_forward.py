"""SHADOW FORWARD RUN (research only, pre-registered 2026-12-09 in FINAL_RECOMMENDATION.md). NO orders, NO broker
access: it only READS the production bar store (XAUUSD_AI_RESEARCH/data/historical, kept fresh by the production MT5
feed) and records what the E6 strategies would have done from SHADOW_START onwards, with the same fixed parameters,
lab engine and costs as every other study.

Tests (decided before any forward data exists):
  E6_3  ema_stack_pullback H4 + ema_pullback H4 + atr_breakout H4  (ONE position, 0.01, $500)
  PAIR  ema_stack_pullback H4 + atr_breakout H4                    (chosen after seeing 2004-13 -> forward-only test)
  ROBUST4 (2026-12-09, ROBUST4_FORWARD_PREREGISTRATION.md): ema_stack_pullback + simple_momentum + bos_choch +
        ichimoku H4, $10,000 at 1 % with the production risk rules (xr/portfolio_account.py). Journal only.
Review after 3 months (2027-03-10). Pass = both positive expectancy and no worse than -25 % DD; nothing is claimed
before that date. Each run recomputes the window from SHADOW_START (idempotent), so a missed day or a restart loses
nothing. A trade still open at the data end is reported as OPEN (no P/L counted).
Usage: python scripts/next_shadow_forward.py            (real shadow run)
       python scripts/next_shadow_forward.py --selftest START OUT_DIR   (code check on past data only)"""

import json
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "reports" / "next_improvement_phase" / "training" / "multi_position"))
from agents.backtest_agent import BacktestAgent   # noqa: E402
from xr import config                             # noqa: E402
from xr.data.store import Store                   # noqa: E402
from xr.db import DB                              # noqa: E402
from agents.statistical_health import SPRT, baseline, streak_rule   # noqa: E402
from xr.capital_scenario import SCENARIOS, simulate_account, summarize   # noqa: E402

LAB = ROOT / "reports" / "next_improvement_phase" / "strategy_validation" / "lab_trades_with_asof_regime.csv"


def health_monitors(closed):
    """JOURNAL ONLY (operator decision 2026-12-09): SPRT alpha=1 % vs the 8-loss streak rule as a control. Baseline =
    each strategy's lab R on train+validation (entries before 2024). Nothing here blocks or changes a trade."""
    lab = pd.read_csv(LAB)
    lab = lab[pd.to_datetime(lab.entry_utc, utc=True) < pd.Timestamp("2024-01-01", tz="UTC")]
    out = {}
    for name in ALL_STRATEGIES:
        b = baseline(lab[lab.strategy == name].r)
        rs = list(closed[closed.strategy == name].sort_values("exit_utc").r) if len(closed) else []
        sp = SPRT(b["mu0"], b["sigma"], alpha=0.01)
        st, hit = sp.run(rs)
        sk = streak_rule(rs, 8)
        out[name] = {"baseline_mu0": round(b["mu0"], 3), "n_forward": len(rs), "sprt_verdict": st.verdict,
                     "sprt_llr": round(st.llr, 3), "sprt_trigger_index": hit, "streak8_trigger_index": sk}
    return out

PROD_STORE = Path("<HOME>/XAUUSD_AI_RESEARCH/data/historical")   # NEVER read directly (12-10)
SNAP_BASE = ROOT / "data" / "shadow_snapshots"
DATA = {"store": None}            # 2026-12-10 operator section 4: set to the sealed snapshot of this run
OUT = ROOT / "reports" / "next_improvement_phase" / "shadow_forward"
SHADOW_START = "2026-12-10"
SETS = {"E6_3": ["ema_stack_pullback H4", "ema_pullback H4", "atr_breakout H4"],
        "PAIR": ["ema_stack_pullback H4", "atr_breakout H4"]}
ROBUST4 = ["ema_stack_pullback H4", "simple_momentum H4", "bos_choch H4", "ichimoku H4"]
ALL_STRATEGIES = list(dict.fromkeys(SETS["E6_3"] + ROBUST4))
R4_PREREG = OUT / "ROBUST4_FORWARD_PREREGISTRATION.md"
R4_PREREG_SHA = "489ba40d9f66c2640850b0ec2e2b11618f560f7cb4c8faf75db17a0186b6ec0d"
R4_ACCOUNT_SHA = "c502df422a168c70a1469317b8ead790993a554f20162cf2718a9ad2d259331c"
R4_FINAL_N, R4_FINAL_DATE = 300, "2029-12-10"


def _sha(f):
    import hashlib
    return hashlib.sha256(Path(f).read_bytes()).hexdigest()


def robust4_forward(t, s):
    """ROBUST4 forward (pre-registered 2026-12-09). Journal only: no orders, production untouched.
    t: all shadow signals (status OPEN / CLOSED). -> status dict; writes shadow_R4_*.csv."""
    import math
    from xr.portfolio_account import simulate
    out = {"prereg_sha_ok": _sha(R4_PREREG) == R4_PREREG_SHA,
           "account_code_sha_ok": _sha(ROOT / "xr" / "portfolio_account.py") == R4_ACCOUNT_SHA}
    r4 = t[t.strategy.isin(ROBUST4)].copy() if len(t) else t
    lim = dict(s["risk"])
    for name, var, q in (("R4_ONE", "ONE", "NONE"), ("R4_ONE_STREAK8", "ONE", "STREAK8"), ("R4_SPLIT3", "SPLIT3", "NONE")):
        if not len(r4):
            out[name] = {"signals": 0}
            continue
        sig, summ, cl = simulate(r4, 10000.0, lim, var, q, priority=ROBUST4)
        sig.to_csv(OUT / f"shadow_{name}_signals.csv", index=False)
        cl.to_csv(OUT / f"shadow_{name}_closed.csv", index=False)
        out[name] = summ
    # 2026-12-09 (audit must-have 6): SUPPLEMENTARY journal with the broker swap (production costs_realistic,
    # engine.rollovers). Added after registration; the pre-registered primary R4_ONE above is unchanged.
    if len(r4) and {"entry_utc", "exit_utc", "direction"} <= set(r4.columns):
        from xr.engine import rollovers
        cr = s.raw.get("costs_realistic", {}) if hasattr(s, "raw") else s.get("costs_realistic", {})
        sl, ss = float(cr.get("swap_long_usd_per_lot", -12.6)), float(cr.get("swap_short_usd_per_lot", -4.6))
        tw = int(cr.get("triple_swap_weekday", 2))
        def _sw(r):
            if pd.isna(r.exit_utc):
                return 0.0
            return (sl if r.direction > 0 else ss) / 100 * rollovers(pd.Timestamp(r.entry_utc), pd.Timestamp(r.exit_utc), tw)
        r4s = r4.assign(swap_001=[_sw(r) for r in r4.itertuples()])
        sig, summ, cl = simulate(r4s, 10000.0, lim, "ONE", "NONE", priority=ROBUST4)
        cl.to_csv(OUT / "shadow_R4_ONE_SWAP_closed.csv", index=False)
        out["R4_ONE_SWAP"] = {**summ, "note": "supplementary (swap included); not the pre-registered primary"}
    out["R4_SPLIT3"] = {**out.get("R4_SPLIT3", {}), "note": "research only: breaks max_open_positions = 1"}
    c = r4[r4.status == "CLOSED"] if len(r4) else r4
    n = int(len(c))
    ev = {"closed_signals": n, "target_n": R4_FINAL_N, "final_date": R4_FINAL_DATE}
    if n >= 2:
        m, sd = float(c.r.mean()), float(c.r.std(ddof=1))
        tt = m / (sd / math.sqrt(n)) if sd > 0 else 0.0
        try:
            from scipy import stats
            p = float(stats.t.sf(tt, n - 1))
        except Exception:                           # noqa: BLE001
            p = 0.5 * math.erfc(tt / math.sqrt(2))  # normal approximation
        ev.update({"mean_r": round(m, 4), "t": round(tt, 3), "p_one_sided": round(p, 4)})
    out["evidence_account_free"] = ev
    latched = bool(out.get("R4_ONE", {}).get("dd_latch_utc"))
    final = n >= R4_FINAL_N or pd.Timestamp.now(tz="UTC") >= pd.Timestamp(R4_FINAL_DATE, tz="UTC")
    out["decision_state"] = ("EARLY_FAIL_LATCH" if latched else "FINAL_DUE" if final else "COLLECTING")
    out["note"] = "nothing is claimed before FINAL; a PASS only allows an operator decision"
    return out


ESP = "ema_stack_pullback H4"
ESP_PREREG = OUT / "ESP_FORWARD_PREREGISTRATION.md"
ESP_PREREG_SHA = "a9aef3d6c0b74f7050a4671eeb41544179fa18719465fc97a4bc73d0f51396c0"
ESP_START = "2026-12-11"


def esp_forward(t, s):
    """ema_stack_pullback H4 single-strategy forward test (pre-registered 2026-12-10, ESP_FORWARD_PREREGISTRATION.md).
    Journal only: no orders, production untouched. Decision rules are read from the registration, never tuned."""
    import math
    from agents.statistical_health import SPRT, baseline
    from xr.engine import rollovers
    from xr.portfolio_account import simulate
    out = {"prereg_sha_ok": _sha(ESP_PREREG) == ESP_PREREG_SHA, "start": ESP_START}
    e = t[(t.strategy == ESP) & (pd.to_datetime(t.entry_utc, utc=True) >= pd.Timestamp(ESP_START, tz="UTC"))].copy() \
        if len(t) else t
    cr = s.raw.get("costs_realistic", {})
    sl, ss = float(cr.get("swap_long_usd_per_lot", -12.6)), float(cr.get("swap_short_usd_per_lot", -4.6))
    tw = int(cr.get("triple_swap_weekday", 2))
    if len(e):
        e["swap_001"] = [0.0 if pd.isna(r.exit_utc) else (sl if r.direction > 0 else ss) / 100 *
                         rollovers(pd.Timestamp(r.entry_utc), pd.Timestamp(r.exit_utc), tw) for r in e.itertuples()]
        risk_001 = (e.entry - e.stop).abs()                           # USD per 0.01 lot = price distance
        e["r_net_swap"] = e.r_net + e.swap_001 / risk_001.where(risk_001 > 0)
        e.to_csv(OUT / "shadow_ESP_signals.csv", index=False)
    c = e[e.status == "CLOSED"] if len(e) else e
    r = list(c.sort_values("exit_utc").r_net_swap) if len(c) else []
    n = len(r)
    ev = {"closed": n, "open": int((e.status == "OPEN").sum()) if len(e) else 0, "decision_n": 90, "extension_n": 180}
    streak = mx = 0
    for x in r:
        streak = streak + 1 if x <= 0 else 0
        mx = max(mx, streak)
    ev["max_losing_streak"] = mx
    if n >= 2:
        m, sd = sum(r) / n, pd.Series(r).std(ddof=1)
        wins, losses = sum(x for x in r if x > 0), -sum(x for x in r if x <= 0)
        ev.update({"mean_r_net": round(m, 4), "t": round(m / (sd / math.sqrt(n)), 3) if sd > 0 else 0.0,
                   "pf": round(wins / losses, 3) if losses > 0 else None})
    lab = pd.read_csv(LAB)
    lab = lab[(lab.strategy == ESP) & (pd.to_datetime(lab.entry_utc, utc=True) < pd.Timestamp("2024-01-01", tz="UTC"))]
    b = baseline(lab.r)
    sp_state, _ = SPRT(b["mu0"], b["sigma"], alpha=0.01).run(r)
    ev["sprt"] = sp_state.verdict
    acct = {}
    for name, cap in (("B_10000", 10000.0), ("A_2500", 2500.0), ("P_500", 500.0)):
        if len(e):
            _, summ, _ = simulate(e, cap, dict(s["risk"]), "ONE", "NONE", priority=[ESP])
            acct[name] = {k: summ.get(k) for k in ("balance", "net", "taken", "closed", "max_dd_pct", "dd_latch_utc",
                                                   "skipped")}
    out["accounts"] = acct
    latched = bool((acct.get("B_10000") or {}).get("dd_latch_utc"))
    fail = (latched or mx >= 23 or ev["sprt"] == "DECAY" or (n >= 30 and ev.get("mean_r_net", 0) <= -0.10))
    ok = (ev.get("mean_r_net", -9) >= 0.20 and ev.get("t", 0) >= 2.0 and (ev.get("pf") or 0) >= 1.3 and not latched)
    state = ("FAIL" if fail else "PASS" if n >= 90 and ok else "FAIL" if n >= 180 else
             "INCONCLUSIVE_EXTENDED_TO_180" if n >= 90 else "COLLECTING")
    out.update({"evidence": ev, "state": state,
                "note": "PASS only allows asking the operator; nothing automatic; production stays WAIT"})
    return out


def one_position(t):
    prio = {n: i for i, n in enumerate(SETS["E6_3"])}       # deterministic tie-break (2026-12-09 fix)
    t = t.assign(_p=t.strategy.map(prio).fillna(99)).sort_values(["entry_utc", "_p"], kind="mergesort").drop(columns="_p")
    busy, rows = None, []
    for r in t.itertuples():
        if busy is not None and r.entry_utc < busy:
            continue
        rows.append(r)
        busy = r.exit_utc if r.status == "CLOSED" else pd.Timestamp.max.tz_localize("UTC")
    return pd.DataFrame(rows)


def capital_scenarios(closed, s):
    """Operator decision 2026-12-09: virtual PAPER $10,000 at 1 % (B) with $2,500 at 1 % (A) in parallel; production
    RiskEngine sizing + halts + 15 % DD hard latch. JOURNAL ONLY - no orders, production capital untouched."""
    import tempfile
    from xr.broker import load_spec
    from xr.risk import RiskEngine
    eng = RiskEngine(s, load_spec(ROOT / "data/context/broker_spec.json"), DB(Path(tempfile.mkdtemp()) / "c.sqlite3"),
                     mode="paper", control_dir=Path(tempfile.mkdtemp()))
    out = {}
    for name, cap in SCENARIOS.items():
        o, lat = simulate_account(closed, cap, eng, s["risk"])
        o.to_csv(OUT / f"shadow_capital_{name}.csv", index=False)
        out[name] = summarize(o, cap, lat)
    out["note"] = "separate scenarios; B does not show suitability for a $2,500 account"
    return out


def diagnose_closed(closed, end):
    """Failure intelligence on every closed shadow trade (journal only): as-of regime at entry/exit from the
    production bars (read-only), M1 path facts. Labels never change any rule."""
    from xr.counterfactual import Path as MPath
    from xr.failure_intel import diagnose
    from xr.regime import classify
    st = Store(DATA["store"])
    start = pd.Timestamp(SHADOW_START, tz="UTC")
    reg = classify(st.read("H4", start - pd.Timedelta(days=400), end), st.read("H1", start - pd.Timedelta(days=400), end))
    reg = reg[["avail", "direction", "vol", "vol_change", "abnormal"]].sort_values("avail")
    reg["avail"] = pd.to_datetime(reg.avail, utc=True).astype("datetime64[us, UTC]")
    m1 = st.read("M1", start - pd.Timedelta(days=1), end)
    path = MPath(m1)
    rows = []
    for r in closed.itertuples():
        e = pd.Timestamp(r.entry_utc).as_unit("us")
        x = pd.Timestamp(r.exit_utc).as_unit("us")
        a = reg[reg.avail <= e].tail(1)
        b = reg[reg.avail <= x].tail(1)
        pf = path.facts(r.direction, r.entry, r.stop, r.target, r.entry_utc, r.exit_utc)
        risk = abs(r.entry - r.stop)
        d = diagnose({"strategy": r.strategy, "side": int(r.direction), "entry": r.entry, "stop": r.stop,
                      "target": r.target, "r": r.r, "reason": getattr(r, "reason", None),
                      "regime_dir": a.direction.iat[0] if len(a) else None, "vol": a.vol.iat[0] if len(a) else None,
                      "vol_change": a.vol_change.iat[0] if len(a) else None,
                      "regime_dir_exit": b.direction.iat[0] if len(b) else None,
                      "cost_r": 0.35 / risk if risk else None,
                      "target_r": abs(r.target - r.entry) / risk if r.target == r.target and risk else None,
                      **{k: pf[k] for k in ("mfe_r", "mae_r", "minutes", "gap_through_stop")}}, frozenset(),
                     f"{r.strategy}|{r.entry_utc}")
        rows.append({"trade": d.trade_id, "outcome": d.outcome, "r": round(d.r, 3), "quality": d.decision_quality,
                     "factors": "|".join(f.code for f in d.factors), "normal_variance": d.rca["6_normal_variance"],
                     "avoidable_ex_ante": d.rca["7_avoidable_with_entry_information"]})
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "shadow_diagnoses.csv", index=False)
    loss = df[df.outcome == "LOSS"] if len(df) else df
    return {"diagnosed": int(len(df)), "losses": int(len(loss)),
            "normal_variance_share": round(float(loss.normal_variance.mean()), 3) if len(loss) else None,
            "avoidable_share": round(float(loss.avoidable_ex_ante.mean()), 3) if len(loss) else None}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    s = config.load()
    assert (s.raw.get("safety") or {}).get("LIVE_TRADING") is False
    # 2026-12-10 (operator section 4): isolated, immutable, timestamped snapshot; production is never opened for
    # writing or locked. Stale / incomplete snapshot -> WAIT with the reason, nothing is computed.
    from xr.data.snapshot import make_snapshot
    years_from = (pd.Timestamp(SHADOW_START, tz="UTC") - pd.Timedelta(days=470)).year
    snap = make_snapshot(PROD_STORE, SNAP_BASE, years_from)
    snap_info = {k: snap[k] for k in ("snapshot", "path", "created_utc", "source_root", "verdict", "reasons",
                                      "freshness", "seconds")}
    snap_info["files"] = len(snap["files"])
    # retention = keep all (operator 2026-12-10); report real disk use (hard-linked files counted once)
    seen, used, n_snaps = set(), 0, 0
    for p in SNAP_BASE.rglob("*"):
        if p.is_file():
            st_ = p.stat()
            if (st_.st_dev, st_.st_ino) not in seen:
                seen.add((st_.st_dev, st_.st_ino))
                used += st_.st_size
    n_snaps = sum(1 for d in SNAP_BASE.iterdir() if d.is_dir())
    snap_info["retention"] = {"policy": "keep all", "snapshots": n_snaps, "disk_mb": round(used / 1e6, 1),
                              "disk_free_gb": round(__import__("shutil").disk_usage(SNAP_BASE).free / 1e9, 1)}
    if snap["verdict"] != "OK":
        status = {"run_utc": str(pd.Timestamp.now(tz="UTC")), "shadow_start": SHADOW_START, "action": "WAIT",
                  "reason": "data snapshot not usable: " + "; ".join(snap["reasons"])[:600], "snapshot": snap_info,
                  "orders_sent": 0}
        (OUT / "shadow_status.json").write_text(json.dumps(status, indent=1, default=str), encoding="utf-8")
        with open(OUT / "shadow_log.txt", "a", encoding="utf-8") as f:
            f.write(json.dumps(status, default=str) + "\n")
        print(json.dumps(status, indent=1, default=str))
        return status
    DATA["store"] = Path(snap["path"])
    bt = BacktestAgent(s, DB(ROOT / "database" / "research.sqlite3"), Store(DATA["store"]))
    cands = {f"{c['family']} {c['tf']}": c for c in json.loads((ROOT / "reports/next_improvement_phase/experiments/"
             "E2_corrected_execution/run/candidates_snapshot.json").read_text())}
    end = pd.Timestamp.now(tz="UTC").ceil("D")
    m1_last = None
    frames = []
    for name in ALL_STRATEGIES:
        c = cands[name]
        tr = bt.trades(c["family"], c["params"], c["tf"], SHADOW_START, str(end.date()))   # immutable snapshot
        tr["strategy"] = name
        frames.append(tr)
    m1 = Store(DATA["store"]).read("M1", end - pd.Timedelta(days=7), end)
    m1_last = m1.time.max() if len(m1) else None
    t = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    status = {"run_utc": str(pd.Timestamp.now(tz="UTC")), "shadow_start": SHADOW_START, "data_last_m1": str(m1_last),
              "review_date": "2027-03-10", "orders_sent": 0, "action": "RECORDED", "snapshot": snap_info}
    if len(t):
        t["entry_utc"] = pd.to_datetime(t.entry_utc, utc=True)
        t["exit_utc"] = pd.to_datetime(t.exit_utc, utc=True)
        # a trade whose exit is at/after the last available bar has not really finished -> OPEN
        t["status"] = ["OPEN" if m1_last is not None and x >= m1_last - pd.Timedelta(minutes=1) else "CLOSED"
                       for x in t.exit_utc]
        t.sort_values("entry_utc").to_csv(OUT / "shadow_signals_all.csv", index=False)
        for k, names in SETS.items():
            p = one_position(t[t.strategy.isin(names)])
            cl = p[p.status == "CLOSED"] if len(p) else p
            eq = 500 + cl.pnl_usd.cumsum() if len(cl) else pd.Series([500.0])
            pk = eq.cummax().clip(lower=500)
            status[k] = {"signals": int(t.strategy.isin(names).sum()), "taken_one_position": int(len(p)),
                         "closed": int(len(cl)), "open": int((p.status == "OPEN").sum()) if len(p) else 0,
                         "net_usd": round(float(cl.pnl_usd.sum()), 2) if len(cl) else 0.0,
                         "balance": round(float(eq.iloc[-1]), 2), "max_dd_pct": round(float(((pk - eq) / pk).max() * 100), 1),
                         "exp_r": round(float(cl.r.mean()), 3) if len(cl) else None,
                         "wins": int((cl.pnl_usd > 0).sum()) if len(cl) else 0}
            p.to_csv(OUT / f"shadow_{k}_one_position.csv", index=False)
        allc = t[t.status == "CLOSED"]
        status["health_monitors_journal_only"] = health_monitors(allc)
    try:                                             # ROBUST4 forward (journal only; must never stop the E6 record)
        status["ROBUST4"] = robust4_forward(t, s)
    except Exception as e:                           # noqa: BLE001
        status["ROBUST4"] = {"error": f"{type(e).__name__}: {e}"[:300]}
    try:                                             # ESP single-strategy forward (pre-registered 2026-12-10)
        status["ESP_FORWARD"] = esp_forward(t, s)
    except Exception as e:                           # noqa: BLE001
        status["ESP_FORWARD"] = {"error": f"{type(e).__name__}: {e}"[:300]}
    else:
        status["note"] = "no signals yet"
    # CYCLE 2 (2026-12-09): continuous investigation - safety, A/B capital scenarios, engine+policy decisions,
    # one dossier per closed trade, repeated-pattern detection, prevention research, daily reports. Journal only.
    try:
        from xr import cycle2_pipeline
        c2 = cycle2_pipeline.run(settings=s, store=Store(DATA["store"]), store_root=DATA["store"], out_dir=OUT / "cycle2",
                                 start=pd.Timestamp(SHADOW_START, tz="UTC"), now=pd.Timestamp.now(tz="UTC"),
                                 hist_dir=ROOT / "reports" / "next_improvement_phase" / "self_learning")
        status["cycle2"] = {k: c2.get(k) for k in ("safety", "trades", "scenarios", "decisions", "investigations",
                                                    "patterns", "errors", "seconds")}
    except Exception as e:                           # noqa: BLE001  (the shadow record must still be written)
        import traceback
        status["cycle2"] = {"error": f"{type(e).__name__}: {e}"[:300]}
        (OUT / "cycle2_error.txt").parent.mkdir(parents=True, exist_ok=True)
        (OUT / "cycle2_error.txt").write_text(traceback.format_exc(), encoding="utf-8")
    (OUT / "shadow_status.json").write_text(json.dumps(status, indent=1, default=str), encoding="utf-8")
    with open(OUT / "shadow_log.txt", "a", encoding="utf-8") as f:
        f.write(json.dumps(status, default=str) + "\n")
    print(json.dumps(status, indent=1, default=str))
    return status


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--selftest":
        SHADOW_START, OUT = sys.argv[2], Path(sys.argv[3])
    main()
