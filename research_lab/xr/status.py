"""One status snapshot for the dashboard, CLI and Telegram-free monitoring (Step 12, 2026-12-07)."""

import json
from pathlib import Path

import pandas as pd


def _j(x):
    try:
        return json.loads(x) if x else {}
    except (TypeError, ValueError):
        return {}


def trader_status(settings, db) -> dict:
    root = Path(settings.root)
    out = {"mode": "PAPER (DEMO orders " + ("ENABLED" if (settings.raw.get("execution") or {}).get(
        "demo_orders_enabled") else "disabled") + ", LIVE_TRADING = false)"}
    st = {}
    for f in sorted((root / "data" / "trader").glob("state_*.json")):
        st[f.stem] = _j(f.read_text(encoding="utf-8"))
    out["account_state"] = st
    d = db.query("SELECT id, ts_utc, mode, action, strategy, plan_json, evidence_json FROM decisions ORDER BY id DESC LIMIT 1")
    if d:
        ev = _j(d[0]["evidence_json"])
        out["last_decision"] = {"ts_utc": d[0]["ts_utc"], "action": d[0]["action"], "strategy": d[0]["strategy"],
                                "plan": _j(d[0]["plan_json"]), "regime": (ev.get("1_market_condition") or {}).get("label"),
                                "bias": ev.get("2_higher_timeframe"),
                                "why": ev.get("13_why")}
    out["open_orders"] = [dict(r) for r in db.query(
        "SELECT client_id, mode, side, lots, entry, stop, target, created_utc FROM orders WHERE status='open'")]
    closed = [_j(r["outcome_json"]) for r in db.query("SELECT outcome_json FROM trade_journal WHERE kind='closed'")]
    if closed:
        r = pd.Series([c.get("r", 0.0) for c in closed])
        pnl = pd.Series([c.get("pnl_usd", 0.0) for c in closed])
        eq = pnl.cumsum()
        out["journal"] = {"closed": len(closed), "win_rate": round(float((pnl > 0).mean()), 3),
                          "exp_r": round(float(r.mean()), 3), "pnl_usd": round(float(pnl.sum()), 2),
                          "max_dd_usd": round(float((eq.cummax().clip(lower=0) - eq).max()), 2)}
    else:
        out["journal"] = {"closed": 0}
    out["missed_signals"] = db.query("SELECT COUNT(*) n FROM trade_journal WHERE kind='missed'")[0]["n"]
    out["risk_events_24h"] = [dict(r) for r in db.query(
        "SELECT ts_utc, rule, severity FROM risk_events WHERE added_utc >= datetime('now','-1 day') ORDER BY id DESC LIMIT 10")]
    out["emergency_stop"] = (root / "control" / "EMERGENCY_STOP").exists()
    out["strategy_health"] = {r["strategy"]: r["state"] for r in db.query(
        "SELECT strategy, state FROM strategy_health WHERE id IN (SELECT MAX(id) FROM strategy_health GROUP BY strategy)")}
    out["queue"] = {r["status"]: r["n"] for r in db.query("SELECT status, COUNT(*) n FROM jobs GROUP BY status")}
    out["errors_24h"] = [dict(r) for r in db.query(
        "SELECT ts_utc, agent, message FROM agent_logs WHERE level IN ('ERROR','CRITICAL') AND ts_utc >= "
        "datetime('now','-1 day') ORDER BY id DESC LIMIT 10")]
    return out
