"""Build the result files of the historical agent replay (read-only on the replay DB and the price store).

Usage: python scripts/historical_agent_replay_report.py RUN_DIR OUT_DIR [random_seeds]
Writes the CSV / JSON files, SVG charts and returns the summary used by HISTORICAL_AGENT_REPLAY_REPORT.md."""

import json
import sqlite3
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from xr import config                                    # noqa: E402
from xr.data.store import Store                          # noqa: E402
from xr.engine import Costs, Order, simulate             # noqa: E402

START_BAL = 500.0
LEVERAGE = 100.0          # account_info of the MetaQuotes-Demo accounts (1:100), read in the 2026-12-07 readiness check
STOP_OUT = 0.50           # ASSUMPTION for the post-hoc flag only (MT5 demo default margin level 50 %)


def session(h):
    return "Asia 00-07" if h < 7 else ("London 07-13" if h < 13 else ("New York 13-21" if h < 21 else "Late 21-24"))


def split_of(t, s):
    sp = {k: (pd.Timestamp(a, tz="UTC"), pd.Timestamp(b, tz="UTC")) for k, (a, b) in s.splits.items()}
    for k in ("train", "validation", "oos", "forward"):
        if sp[k][0] <= t < sp[k][1]:
            return k
    return "pre-train"


def stats(df):
    p = df.pnl_usd.to_numpy(dtype=float)
    if not len(p):
        return {"trades": 0}
    w, l = p[p > 0], p[p < 0]
    eq = np.r_[0.0, np.cumsum(p)]
    return {"trades": int(len(p)), "wins": int(len(w)), "losses": int(len(l)), "win_rate": round(len(w) / len(p), 4),
            "net_usd": round(float(p.sum()), 2), "gross_profit": round(float(w.sum()), 2),
            "gross_loss": round(float(l.sum()), 2),
            "profit_factor": round(float(w.sum() / -l.sum()), 3) if len(l) and l.sum() < 0 else None,
            "avg_win": round(float(w.mean()), 2) if len(w) else None, "avg_loss": round(float(l.mean()), 2) if len(l) else None,
            "exp_usd": round(float(p.mean()), 3), "exp_r": round(float(df.r.mean()), 4),
            "max_dd_usd_closed": round(float((np.maximum.accumulate(eq) - eq).max()), 2)}


def svg_line(series, path, title, color="#2563eb", zero=None):
    x = np.arange(len(series))
    y = series.to_numpy(dtype=float)
    W, H, P = 1000, 320, 40
    lo, hi = float(np.nanmin(y)), float(np.nanmax(y))
    if zero is not None:
        lo, hi = min(lo, zero), max(hi, zero)
    hi = hi if hi > lo else lo + 1
    X = P + x / max(len(x) - 1, 1) * (W - 2 * P)
    Y = H - P - (y - lo) / (hi - lo) * (H - 2 * P)
    step = max(1, len(x) // 4000)
    pts = " ".join(f"{a:.1f},{b:.1f}" for a, b in zip(X[::step], Y[::step]))
    t = series.index
    labels = "".join(f'<text x="{P + k / 4 * (W - 2 * P):.0f}" y="{H - 12}" font-size="11" text-anchor="middle">'
                     f'{str(t[min(int(k / 4 * (len(t) - 1)), len(t) - 1)])[:10]}</text>' for k in range(5))
    zl = ""
    if zero is not None:
        zy = H - P - (zero - lo) / (hi - lo) * (H - 2 * P)
        zl = f'<line x1="{P}" x2="{W - P}" y1="{zy:.1f}" y2="{zy:.1f}" stroke="#999" stroke-dasharray="4"/>'
    Path(path).write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="sans-serif">'
        f'<rect width="{W}" height="{H}" fill="white"/><text x="{P}" y="20" font-size="14">{title}</text>'
        f'<text x="4" y="{P}" font-size="11">{hi:,.0f}</text><text x="4" y="{H - P}" font-size="11">{lo:,.0f}</text>'
        f'{zl}<polyline fill="none" stroke="{color}" stroke-width="1.2" points="{pts}"/>{labels}</svg>', encoding="utf-8")


def rejected_file(rej, t, out):
    """RiskEngine pre-trade rejections (C10) + fills closed at once by the post-fill slippage guard."""
    a = rej.assign(type="risk_engine_pre_trade", client_id=None, side=None, planned_entry=None, fill=None, pnl_usd=0.0)
    g = t[t.reason == "slippage_guard"]
    b = pd.DataFrame({"ts_utc": g.entry_utc.astype(str), "action": g.side, "strategy": g.strategy, "type": "slippage_guard_post_fill",
                      "client_id": g.client_id, "side": g.side, "planned_entry": g.planned_entry, "fill": g.entry,
                      "wait": "check_fill: fill - planned > max_slippage_usd 0.50 (planned BUY entry is the bid, so the spread counts)",
                      "pnl_usd": g.pnl_usd})
    pd.concat([a, b], ignore_index=True).to_csv(out / "rejected_trades.csv", index=False)


def empty_summary(run, out, db, st, snap):
    dec = pd.read_sql_query("SELECT id, ts_utc, action, strategy, json_extract(evidence_json,'$.11_acceptable.wait_reasons')"
                            " AS wait FROM decisions ORDER BY id", db)
    dec.to_csv(out / "replay_decisions.csv", index=False)
    summ = {"start_balance": START_BAL, "final_balance": round(float(snap["balance"]), 2), "trades": 0,
            "decisions": {"decide_calls": int(len(dec)), "WAIT_position_open_no_call": int(st.get("replay_skip_open", 0)),
                          "WAIT_account_halted_no_call": int(st.get("replay_skip_halted", 0)),
                          "cycles_with_possible_signal": int(st.get("replay_cycles_total", 0))},
            "risk_halts": [dict(r) for r in db.execute("SELECT rule, severity, COUNT(*) n FROM risk_events GROUP BY rule, severity")],
            "all": {"trades": 0}}
    (out / "replay_summary.json").write_text(json.dumps(summ, indent=1, default=str), encoding="utf-8")
    return summ


def main(run: Path, out: Path, seeds: int = 100):
    s = config.load()
    out.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(f"file:{run / 'replay.sqlite'}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    st = json.loads(db.execute("SELECT state_json FROM trader_state WHERE mode='paper'").fetchone()[0])
    snap = json.loads(db.execute("SELECT snapshot_json FROM paper_broker WHERE mode='paper'").fetchone()[0])

    # ------------------------------------------------------------ trades
    opened = {r["ref"]: json.loads(r["outcome_json"]) for r in db.execute("SELECT ref, outcome_json FROM trade_journal WHERE kind='opened'")}
    orders = {r["client_id"]: dict(r) for r in db.execute("SELECT * FROM orders")}
    rows = []
    for r in db.execute("SELECT ref, strategy, regime, outcome_json FROM trade_journal WHERE kind='closed' ORDER BY id"):
        o, op = json.loads(r["outcome_json"]), opened.get(r["ref"], {})
        plan = json.loads(orders[r["ref"]]["detail_json"] or "{}").get("plan", {})
        rows.append({"client_id": r["ref"], "strategy": r["strategy"], "tf": (r["strategy"] or " ").split()[-1],
                     "side": "BUY" if o["side"] == 1 else "SELL", "entry_utc": o["entry_utc"], "exit_utc": o["exit_utc"],
                     "planned_entry": op.get("planned_entry"), "entry": o["entry"], "stop": o["stop"], "target": o["target"],
                     "expire": plan.get("expire"), "max_hold": plan.get("max_hold"), "exit": o["exit"], "reason": o["reason"],
                     "r": o["r"], "r_net": o.get("r_net"), "pnl_usd": o["pnl_usd"], "swap_commission_usd": o.get("costs_usd"),
                     "entry_spread": op.get("spread"), "entry_slippage": op.get("slippage"), "holding_h": o.get("holding_h"),
                     "gap": o.get("gap"), "ambiguous_bar": o.get("ambiguous_bar"), "regime": r["regime"],
                     "confidence": o.get("confidence"), "lots": float(orders[r["ref"]]["lots"])})
    t = pd.DataFrame(rows)
    if t.empty:                                   # e.g. every signal rejected by the risk sizing
        return empty_summary(run, out, db, st, snap)
    t["entry_utc"] = pd.to_datetime(t.entry_utc, utc=True, format="mixed")
    t["exit_utc"] = pd.to_datetime(t.exit_utc, utc=True, format="mixed")
    t["split"] = [split_of(x, s) for x in t.entry_utc]
    t["session"] = [session(x.hour) for x in t.entry_utc]
    t["year"], t["month"] = t.exit_utc.dt.year, t.exit_utc.dt.strftime("%Y-%m")
    # execution costs per trade (0.01 lot -> $1 per $1 of price)
    lots = t.lots.astype(float)                   # actual lots per trade (0.01 in the evidence profile)
    t["spread_cost_usd"] = t.entry_spread.astype(float) * 100 * lots                    # one spread per round trip
    exit_slip = t.reason.map({"SL": s["costs"]["slippage_stop"], "EXPIRE": s["costs"]["slippage_entry"]}).fillna(0.0)
    # journal "slippage" = fill - planned; for BUY the planned entry is the bid, so it contains the spread -> use the
    # fixed entry slippage of the parity model (verified: BUY fill - planned - spread = 0.05 on every trade)
    t["slippage_cost_usd"] = (s["costs"]["slippage_entry"] + exit_slip) * 100 * lots
    t["commission_usd"] = 0.0
    t["swap_usd"] = t.swap_commission_usd.astype(float)
    t.to_csv(out / "replay_trades.csv", index=False)

    # ------------------------------------------------------------ decisions
    dec = pd.read_sql_query("SELECT id, ts_utc, action, strategy, confidence, json_extract(evidence_json,"
                            "'$.11_acceptable.wait_reasons') AS wait, json_extract(evidence_json, '$.13_why') AS why "
                            "FROM decisions ORDER BY id", db)
    dec.to_csv(out / "replay_decisions.csv", index=False)
    waits = dec[dec.action == "WAIT"].wait.fillna("[]").map(json.loads)
    reason_counts = {}
    for w in waits:
        for x in w:
            k = x.split(":")[0] if x.startswith("C10") else x[:60]
            reason_counts[k] = reason_counts.get(k, 0) + 1
    rej = dec[dec.wait.fillna("").str.contains("C10 risk engine")]
    rejected_file(rej, t, out)
    rej_reasons = {}
    for w in rej.wait.map(json.loads):
        for x in w:
            if x.startswith("C10"):
                for y in x.split(": ", 1)[-1].split(", "):
                    rej_reasons[y] = rej_reasons.get(y, 0) + 1

    # ------------------------------------------------------------ equity / drawdown
    eq = pd.read_csv(run / "equity_raw.csv", parse_dates=["time"])
    eq["time"] = pd.to_datetime(eq.time, utc=True, format="mixed")
    eq = pd.concat([pd.DataFrame({"time": [pd.Timestamp("2014-01-01", tz="UTC")], "balance": [START_BAL],
                                  "equity": [START_BAL], "open_positions": [0]}), eq]).sort_values("time")
    eq = eq.drop_duplicates("time", keep="last").reset_index(drop=True)
    eq["peak_equity"] = eq.equity.cummax()
    eq["drawdown_usd"] = eq.peak_equity - eq.equity
    eq["drawdown_pct"] = eq.drawdown_usd / eq.peak_equity * 100
    eq[["time", "balance", "equity", "open_positions"]].to_csv(out / "equity_curve.csv", index=False)
    eq[["time", "equity", "peak_equity", "drawdown_usd", "drawdown_pct"]].to_csv(out / "drawdown_curve.csv", index=False)
    ser = eq.set_index("time")
    svg_line(ser.equity, out / "equity_curve.svg", "Equity (USD), start $500, 0.01 lot", zero=START_BAL)
    svg_line(-ser.drawdown_pct, out / "drawdown_curve.svg", "Drawdown from peak equity (%)", color="#dc2626", zero=0)

    # drawdown periods (peak -> new peak)
    periods, in_dd, pk_t, pk = [], False, None, None
    for r in eq.itertuples():
        if r.drawdown_usd <= 1e-9:
            if in_dd:
                periods[-1]["recovered"] = str(r.time)
            in_dd, pk_t, pk = False, r.time, r.equity
        else:
            if not in_dd:
                periods.append({"peak_time": str(pk_t), "peak_equity": pk, "trough_time": None, "max_dd_usd": 0.0,
                                "max_dd_pct": 0.0, "recovered": None})
                in_dd = True
            if r.drawdown_usd > periods[-1]["max_dd_usd"]:
                periods[-1].update(trough_time=str(r.time), max_dd_usd=round(r.drawdown_usd, 2),
                                   max_dd_pct=round(r.drawdown_pct, 2))
    top_dd = sorted(periods, key=lambda d: -d["max_dd_usd"])[:5]

    # ------------------------------------------------------------ account survival (post-hoc flags, no effect on the sim)
    first_neg = eq[eq.equity <= 0].time.min()
    t["margin_needed"] = t.entry.astype(float) * 100 * lots / LEVERAGE
    bal_at = np.interp(t.entry_utc.astype("int64"), eq.time.astype("int64"), eq.balance)
    margin_rej = t[bal_at < t.margin_needed]
    eq_pos = eq[eq.open_positions > 0]
    px_now = np.interp(eq_pos.time.astype("int64"), t.entry_utc.astype("int64"), t.entry.astype(float)) if len(t) else []
    lot_now = np.interp(eq_pos.time.astype("int64"), t.entry_utc.astype("int64"), lots) if len(t) else []
    stop_out = eq_pos[eq_pos.equity < STOP_OUT * (np.asarray(px_now) * 100 * np.asarray(lot_now) / LEVERAGE)] if len(eq_pos) else eq_pos

    # ------------------------------------------------------------ tables
    def grp(col):
        return pd.DataFrame([{col: k, **stats(g)} for k, g in t.groupby(col)])
    yearly = grp("year")
    yb = []
    bal = START_BAL
    for r in yearly.itertuples():
        yb.append({"start_balance": round(bal, 2), "end_balance": round(bal + r.net_usd, 2),
                   "return_pct": round(r.net_usd / bal * 100, 2) if bal > 0 else None})
        bal += r.net_usd
    yearly = pd.concat([yearly, pd.DataFrame(yb)], axis=1)
    yearly.to_csv(out / "yearly_performance.csv", index=False)
    grp("month").to_csv(out / "monthly_performance.csv", index=False)
    strat = grp("strategy").sort_values("net_usd")
    strat.to_csv(out / "strategy_performance.csv", index=False)
    side, tf, sess, split = grp("side"), grp("tf"), grp("session"), grp("split")
    reason = grp("reason")
    costs = pd.DataFrame([{"component": "spread (one per round trip, 0.01 lot)", "usd": round(t.spread_cost_usd.sum(), 2)},
                          {"component": "slippage (entry fixed 0.05; SL 0.10; EXPIRE 0.05)", "usd": round(t.slippage_cost_usd.sum(), 2)},
                          {"component": "swap (broker rates, per rollover)", "usd": round(-t.swap_usd.sum(), 2)},
                          {"component": "commission (MetaQuotes-Demo: none)", "usd": 0.0}])
    costs.loc[len(costs)] = {"component": "TOTAL", "usd": round(costs.usd.sum(), 2)}
    costs.to_csv(out / "execution_costs.csv", index=False)

    # streaks
    lose = (t.pnl_usd < 0).to_numpy()
    mx = cur = 0
    for x in lose:
        cur = cur + 1 if x else 0
        mx = max(mx, cur)
    # ------------------------------------------------------------ random-entry benchmark (same times, risk, exits)
    store = Store(s.path("historical"))
    m1 = store.read("M1", t.entry_utc.min() - pd.Timedelta(minutes=5), t.exit_utc.max() + pd.Timedelta(days=20))
    rng = np.random.default_rng(2026)
    mt = pd.to_datetime(m1.time, utc=True).dt.tz_localize(None).to_numpy(dtype="datetime64[ns]")
    et = t.entry_utc.dt.floor("min").dt.tz_localize(None).to_numpy(dtype="datetime64[ns]")
    ref_i = np.searchsorted(mt, et - np.timedelta64(1, "m"))
    base = []
    for k, r in enumerate(t.itertuples()):
        i = min(int(ref_i[k]), len(m1) - 1)
        ref = float(m1.close.iat[i])
        base.append((m1.time.iat[i] + pd.Timedelta(minutes=1), ref, abs(r.entry - r.stop), abs(r.target - r.entry),
                     pd.Timestamp(r.expire) if isinstance(r.expire, str) else None))
    c = Costs()

    def sim(dirs, full=False):
        ords = [Order(tm, int(d), ref - d * sd, ref + d * td, ex, tag=str(k))
                for k, ((tm, ref, sd, td, ex), d) in enumerate(zip(base, dirs))]
        tr = simulate(ords, m1, c)
        p = np.array([(x.exit - x.entry) * x.order.direction * 100 * LOTS[int(x.order.tag)] for x in tr])
        return (p, tr) if full else p
    LOTS = lots.to_numpy()
    t0 = time.time()
    own = sim(np.where(t.side == "BUY", 1, -1))
    # exact-level reconciliation: the agent's own stop / target / expiry through the backtest engine
    recon = []
    for k, r in enumerate(t.itertuples()):
        tm = base[k][0]
        d = 1 if r.side == "BUY" else -1
        b = simulate([Order(tm, d, float(r.stop), float(r.target), base[k][4])], m1, c)
        bb = b[0] if b else None
        recon.append({"client_id": r.client_id, "agent_reason": r.reason, "engine_reason": bb.reason if bb else None,
                      "agent_entry": r.entry, "engine_entry": round(bb.entry, 2) if bb else None,
                      "agent_exit": r.exit, "engine_exit": round(bb.exit, 2) if bb else None,
                      "agent_price_pnl": round((r.exit - r.entry) * d * 100 * r.lots, 2),
                      "engine_price_pnl": round((bb.exit - bb.entry) * d * 100 * r.lots, 2) if bb else None,
                      "anchored_benchmark_pnl": round(float(own[k]), 2) if k < len(own) else None})
    recon = pd.DataFrame(recon)
    recon["exit_match"] = (recon.agent_reason == recon.engine_reason) & ((recon.agent_exit - recon.engine_exit).abs() <= 0.011)
    recon.to_csv(out / "reconciliation_engine_vs_agent.csv", index=False)
    rand, overlaps = [], []
    for _ in range(seeds):
        p, tr = sim(rng.choice([-1, 1], len(t)), full=True)
        rand.append(float(p.sum()))
        ex = np.array([pd.Timestamp(x.exit_time).value for x in tr])
        en = np.array([pd.Timestamp(x.order.time).value for x in tr])
        overlaps.append(int((en[1:] < ex[:-1]).sum()))
    bench = {"agent_price_pnl_resimulated_usd": round(float(own.sum()), 2),
             "agent_journal_price_pnl_usd": round(float((t.r * (t.entry - t.stop).abs() * 100 * lots).sum()), 2),
             "random_runs": seeds, "random_mean_usd": round(float(np.mean(rand)), 2) if rand else None,
             "random_p5_usd": round(float(np.percentile(rand, 5)), 2) if rand else None,
             "random_p95_usd": round(float(np.percentile(rand, 95)), 2) if rand else None,
             "p_value_random_ge_agent": round(float((np.array(rand) >= own.sum()).mean()), 4) if rand else None,
             "random_trades_per_run": int(len(t)),
             "random_overlapping_trades_mean": round(float(np.mean(overlaps)), 2) if overlaps else None,
             "exact_level_reconciliation": {"trades": int(len(recon)), "exit_match": int(recon.exit_match.sum()),
                                            "engine_price_pnl_usd": round(float(recon.engine_price_pnl.sum()), 2)},
             "note": "same entry times, same stop / target distances and expiry as the agent, random direction; "
                     "price P/L only (no swap) with backtest base costs", "seconds": round(time.time() - t0)}

    acct = snap.get("positions", [])
    final_bal = float(snap["balance"])
    final_eq = float(eq.equity.iat[-1])
    summ = {"start_balance": START_BAL, "final_balance": round(final_bal, 2), "final_equity": round(final_eq, 2),
            "open_positions_at_end": acct, "net_closed_pnl_usd": round(final_bal - START_BAL, 2),
            "return_pct_balance": round((final_bal / START_BAL - 1) * 100, 2),
            "return_pct_equity": round((final_eq / START_BAL - 1) * 100, 2),
            "all": stats(t), "buy": stats(t[t.side == "BUY"]), "sell": stats(t[t.side == "SELL"]),
            "max_consecutive_losses": int(mx),
            "largest_win": t.loc[t.pnl_usd.idxmax()][["client_id", "strategy", "side", "entry_utc", "pnl_usd", "r"]].astype(str).to_dict(),
            "largest_loss": t.loc[t.pnl_usd.idxmin()][["client_id", "strategy", "side", "entry_utc", "pnl_usd", "r"]].astype(str).to_dict(),
            "max_dd_usd": round(float(eq.drawdown_usd.max()), 2), "max_dd_pct": round(float(eq.drawdown_pct.max()), 2),
            "max_dd_time": str(eq.loc[eq.drawdown_usd.idxmax(), "time"]), "top_drawdowns": top_dd,
            "exits": reason.set_index("reason").trades.to_dict(),
            "decisions": {"decide_calls": int(len(dec)), "BUY": int((dec.action == "BUY").sum()),
                          "SELL": int((dec.action == "SELL").sum()), "WAIT_evaluated": int((dec.action == "WAIT").sum()),
                          "WAIT_position_open_no_call": int(st.get("replay_skip_open", 0)),
                          "WAIT_account_halted_no_call": int(st.get("replay_skip_halted", 0)),
                          "cycles_with_possible_signal": int(st.get("replay_cycles_total", 0))},
            "wait_reasons": dict(sorted(reason_counts.items(), key=lambda kv: -kv[1])),
            "risk_rejections": rej_reasons, "costs": costs.set_index("component").usd.to_dict(),
            "risk_halts": [dict(r) for r in db.execute("SELECT rule, severity, COUNT(*) n FROM risk_events GROUP BY rule, severity")],
            "health": [dict(r) for r in db.execute("SELECT strategy, state, reason, added_utc FROM strategy_health WHERE state != 'ACTIVE' ORDER BY id")],
            "survival": {"equity_ever_le_zero": None if pd.isna(first_neg) else str(first_neg),
                         "min_equity": round(float(eq.equity.min()), 2), "min_equity_time": str(eq.loc[eq.equity.idxmin(), "time"]),
                         "would_be_margin_rejections": int(len(margin_rej)), "stop_out_flags": int(len(stop_out)),
                         "leverage_assumed": LEVERAGE, "stop_out_level_assumed": STOP_OUT},
            "by_split": split.to_dict("records"), "by_side": side.to_dict("records"), "by_tf": tf.to_dict("records"),
            "by_session": sess.to_dict("records"), "benchmark": bench,
            "replay_state": {k: v for k, v in st.items() if k.startswith("replay")}}
    (out / "replay_summary.json").write_text(json.dumps(summ, indent=1, default=str), encoding="utf-8")
    return summ


if __name__ == "__main__":
    r = main(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 100)
    print(json.dumps({k: r.get(k) for k in ("final_balance", "final_equity", "return_pct_balance", "max_dd_usd", "max_dd_pct")}))
    print(json.dumps(r.get("all")))
    print(json.dumps(r.get("benchmark")))
