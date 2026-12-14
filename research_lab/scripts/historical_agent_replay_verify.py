"""Independent final verification of the historical agent replay (read-only everywhere).

Usage: python scripts/historical_agent_replay_verify.py RUN_DIR OUT_DIR REPLAY_START_UTC
Writes OUT_DIR/verification.json. Every check is computed from the replay DB, the CSV outputs, the M1 store and the
production files; nothing is written anywhere else."""

import hashlib
import json
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROD = Path("<HOME>/XAUUSD_AI_RESEARCH")      # production project (read-only checks)
sys.path.insert(0, str(ROOT))
from xr import config                      # noqa: E402
from xr.data.store import Store            # noqa: E402

PROD_FILES = ["xr/risk.py", "xr/broker.py", "xr/engine.py", "agents/decision_engine.py", "agents/trader_agent.py",
              "agents/health_agent.py", "config/settings.toml", "execution/demo_broker.py", "xr/data/context.py", "main.py"]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main(run, out, replay_start):
    s = config.load()
    res, problems = {}, []
    db = sqlite3.connect(f"file:{run / 'replay.sqlite'}?mode=ro", uri=True)
    st = json.loads(db.execute("SELECT state_json FROM trader_state WHERE mode='paper'").fetchone()[0])
    snap = json.loads(db.execute("SELECT snapshot_json FROM paper_broker WHERE mode='paper'").fetchone()[0])
    t = pd.read_csv(out / "replay_trades.csv")

    # 1. trades: orders <-> journal <-> CSV <-> balance
    orders = pd.read_sql_query("SELECT client_id, status, side, lots, entry, stop, target FROM orders", db)
    jo = pd.read_sql_query("SELECT ref, outcome_json FROM trade_journal WHERE kind='opened'", db)
    jc = pd.read_sql_query("SELECT ref, outcome_json FROM trade_journal WHERE kind='closed'", db)
    jc_out = {r.ref: json.loads(r.outcome_json) for r in jc.itertuples()}
    open_ids = {p.get("client_id") or p.get("comment") for p in snap.get("positions", [])}
    mism = []
    for r in t.itertuples():
        o, od = jc_out.get(r.client_id), orders[orders.client_id == r.client_id]
        if o is None or len(od) != 1:
            mism.append((r.client_id, "missing in journal/orders"))
            continue
        od = od.iloc[0]
        if abs(o["pnl_usd"] - r.pnl_usd) > 0.005 or abs(od.stop - r.stop) > 1e-6 or abs(od.target - r.target) > 1e-6:
            mism.append((r.client_id, "values differ"))
    res["1_trades"] = {"orders": int(len(orders)), "orders_by_status": orders.status.value_counts().to_dict(),
                       "journal_opened": int(len(jo)), "journal_closed": int(len(jc)), "csv_trades": int(len(t)),
                       "open_at_end": int(len(snap.get("positions", []))), "row_mismatches": mism,
                       "orders_lots": orders.lots.value_counts().to_dict(),
                       "duplicate_client_ids": int(orders.client_id.duplicated().sum()),
                       "balance_snapshot": snap["balance"],
                       "balance_rebuilt_500_plus_closed_pnl": round(500 + t.pnl_usd.sum(), 2)}
    if not (len(orders) == len(jo) == len(jc) + len(snap.get("positions", [])) and len(jc) == len(t)) or mism:
        problems.append("trade counts or rows do not reconcile")
    if abs(snap["balance"] - (500 + t.pnl_usd.sum())) > 0.02:
        problems.append("balance != 500 + sum(closed pnl)")
    # duplicate signal guard (same strategy + same signal close traded twice)
    det = pd.read_sql_query("SELECT client_id, json_extract(detail_json,'$.plan.strategy') st, "
                            "json_extract(detail_json,'$.plan.signal_close') sc FROM orders", db)
    res["1_trades"]["duplicate_strategy_signal"] = int(det.duplicated(["st", "sc"]).sum())

    # 2. discrepancy reconciliation (engine with the agent's exact levels)
    if not len(t) or not (out / "reconciliation_engine_vs_agent.csv").exists():
        res["2_engine_reconciliation"] = {"trades": int(len(t)), "note": "no trades / no reconciliation file"}
        rc = None
    else:
        rc = pd.read_csv(out / "reconciliation_engine_vs_agent.csv")
    if rc is not None:
        rc["entry_diff"] = rc.agent_entry - rc.engine_entry
        res["2_engine_reconciliation"] = {
            "trades": int(len(rc)), "exit_reason_and_price_match": int(rc.exit_match.sum()),
            "agent_price_pnl": round(rc.agent_price_pnl.sum(), 2), "engine_exact_levels_pnl": round(rc.engine_price_pnl.sum(), 2),
            "anchored_benchmark_pnl": round(rc.anchored_benchmark_pnl.sum(), 2),
            "entry_diff_mean": round(rc.entry_diff.mean(), 4), "entry_diff_abs_p95": round(rc.entry_diff.abs().quantile(.95), 3),
            "non_matching": rc[~rc.exit_match].client_id.tolist()[:50]}

    # 3. cycles
    dec = pd.read_sql_query("SELECT ts_utc, action FROM decisions", db)
    total, calls, skip = st.get("replay_cycles_total"), st.get("replay_decide_calls"), st.get("replay_skip_open")
    halted = int(st.get("replay_skip_halted", 0))
    lp = run.parent / "run_stdout.log"
    log = lp.read_text(encoding="utf-8", errors="replace") if lp.exists() else ""
    prog = (run / "replay_progress.log").read_text(encoding="utf-8", errors="replace")
    res["3_cycles"] = {"cycles_total": total, "decide_calls": calls, "skipped_position_open": skip,
                       "skipped_account_halted": halted,
                       "calls_plus_skips": (calls or 0) + (skip or 0) + halted, "decision_rows": int(len(dec)),
                       "duplicate_decision_times": int(dec.ts_utc.duplicated().sum()),
                       "errors_in_stdout": log.count("Traceback") + log.count("Error"),
                       "restarts_in_progress_log": prog.count(" start cycles="),
                       "finished": st.get("replay_finished_utc"), "end_bar": st.get("replay_end_bar"),
                       "last_cycle_index_done": st.get("replay_i")}
    if total is None or calls + skip + halted != total or len(dec) != calls:
        problems.append("cycle counts do not reconcile")

    # 4 + 6. equity, open positions, start balance; intrabar worst equity from M1 (MAE)
    eq = pd.read_csv(run / "equity_raw.csv")
    store = Store(s.path("historical"))
    t["entry_utc"] = pd.to_datetime(t.entry_utc, utc=True, format="mixed")
    t["exit_utc"] = pd.to_datetime(t.exit_utc, utc=True, format="mixed")
    m1 = store.read("M1", t.entry_utc.min() - pd.Timedelta(minutes=2), pd.Timestamp("2026-12-08", tz="UTC"))
    mt = pd.to_datetime(m1.time, utc=True).dt.tz_localize(None).to_numpy(dtype="datetime64[ns]")
    lo, hi, sp = m1.low.to_numpy(float), m1.high.to_numpy(float), np.maximum(m1.spread.to_numpy(float) * 0.01, 0.20)
    bal, worst, worst_t = 500.0, 500.0, None
    for r in t.sort_values("exit_utc").itertuples():
        a = np.searchsorted(mt, np.datetime64(r.entry_utc.tz_localize(None)))
        b = np.searchsorted(mt, np.datetime64(r.exit_utc.tz_localize(None)))
        if b > a:
            adverse = (lo[a:b] - r.entry) if r.side == "BUY" else (r.entry - hi[a:b] - sp[a:b])
            k = int(np.argmin(adverse))
            e = bal + float(adverse[k]) * 100 * float(getattr(r, "lots", 0.01))
            if e < worst:
                worst, worst_t = e, str(m1.time.iat[a + k])
        bal += r.pnl_usd
    last = eq.iloc[-1]
    unreal = None
    if snap.get("positions"):
        p = snap["positions"][0]
        px = float(m1.close.iat[-1])
        d = 1 if p.get("side") in (1, "BUY", "buy") else -1
        unreal = round((px - p["entry"]) * d * 100 * p.get("lots", 0.01) - (0 if d == 1 else sp[-1] * 100 * p.get("lots", .01)), 2)
    res["4_6_account"] = {"first_equity_row": eq.iloc[0].to_dict(), "capital_baseline": st.get("capital_baseline"),
                          "risk_mode_baseline_500": st.get("capital_baseline") == 500.0,
                          "last_equity_row": last.to_dict(), "open_positions_snapshot": snap.get("positions", []),
                          "unrealized_recomputed_at_last_m1_close": unreal,
                          "final_equity_minus_balance": round(float(last.equity - last.balance), 2),
                          "intrabar_worst_equity_from_m1": round(worst, 2), "intrabar_worst_time": worst_t,
                          "sampled_min_equity": round(float(eq.equity.min()), 2)}
    if abs(float(last.balance) - snap["balance"]) > 0.02:
        problems.append("last equity row balance != broker snapshot balance")

    # 7. production untouched
    prod_db = sqlite3.connect(f"file:{PROD / s['paths']['database']}?mode=ro", uri=True)
    counts = {k: prod_db.execute(f"SELECT COUNT(*) FROM {k}").fetchone()[0]
              for k in ("backtest_runs", "trades", "validations", "edge_proofs", "walkforward_runs", "orders")}
    p7 = prod_db.execute("SELECT client_id, side, lots, entry, stop, target, status FROM orders WHERE client_id='xr-paper-7'").fetchone()
    rs = pd.Timestamp(replay_start)
    mtimes = {f: str(pd.Timestamp((PROD / f).stat().st_mtime, unit="s", tz="UTC")) for f in PROD_FILES}
    changed_after = [f for f, m in mtimes.items() if pd.Timestamp(m) > rs]
    res["7_production"] = {"research_db_counts": counts, "xr_paper_7": p7, "files_modified_after_replay_start": changed_after,
                           "file_mtimes": mtimes, "file_sha256": {f: sha(PROD / f)[:16] for f in PROD_FILES},
                           "parquet_files": len(list((PROD / "data").rglob("*.parquet"))),
                           "settings_live_trading_false": "live_trading = false" in (PROD / "config/settings.toml").read_text(encoding="utf-8").lower().replace('"', "")}
    if changed_after:
        problems.append(f"production files modified after replay start: {changed_after}")
    res["problems"] = problems
    (out / "verification.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    return res


if __name__ == "__main__":
    r = main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
    print(json.dumps(r, indent=1, default=str)[:6000])
