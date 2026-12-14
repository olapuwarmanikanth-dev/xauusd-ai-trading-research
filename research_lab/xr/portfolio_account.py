"""PORTFOLIO ACCOUNT under the PRODUCTION risk rules (research copy, 2026-12-09; EDGE POWER / ROBUST4 forward).

Pure function of its inputs (recomputed from the start each run -> a restart reproduces the same state, incl. a latch).
Rules (none can be loosened by a caller: the limits come from settings [risk]; the variant only SPLITS the 1 %):
  ONE     one open position, risk_per_trade_pct of equity
  SPLIT3  up to 3 open positions, each risk_per_trade_pct / 3  -> total open risk never above max_total_risk_pct
  lots floored to the lot step; below the minimum lot -> skip (never rounded up)
  total open risk <= max_total_risk_pct of equity; daily / weekly loss halts; N losses -> pause; max drawdown ->
  HARD LATCH (no new trade ever again in this scenario, never reset)
  quarantine NONE | STREAK8 (a strategy stops after 8 losses in a row; journal comparison only)
An OPEN trade (status != CLOSED) blocks its slot and its risk but adds no P/L. No orders, no broker access."""

from __future__ import annotations

import math

import pandas as pd

LOT_STEP, LOT_MIN, CONTRACT = 0.01, 0.01, 100.0


def simulate(trades: pd.DataFrame, capital: float, limits: dict, variant: str = "ONE", quarantine: str = "NONE",
             priority: list | None = None) -> tuple:
    """trades: entry_utc, exit_utc, entry, stop, pnl_usd (per 0.01 lot, costs included), strategy, [status],
    [swap_001]. -> (per-signal frame, summary dict, closed-trade equity frame)."""
    if variant not in ("ONE", "SPLIT3") or quarantine not in ("NONE", "STREAK8"):
        raise ValueError("variant ONE|SPLIT3, quarantine NONE|STREAK8")
    n_max = 1 if variant == "ONE" else 3
    rp = float(limits["risk_per_trade_pct"]) / n_max
    total_cap = float(limits["max_total_risk_pct"])
    prio = {n: i for i, n in enumerate(priority or [])}
    t = trades.copy()
    t["entry_utc"] = pd.to_datetime(t.entry_utc, utc=True)
    t["exit_utc"] = pd.to_datetime(t.exit_utc, utc=True)
    if "status" not in t:
        t["status"] = "CLOSED"
    t = t.assign(_p=t.strategy.map(prio).fillna(99)).sort_values(["entry_utc", "_p", "strategy"], kind="mergesort")
    eq = peak = float(capital)
    day = wk = None
    day_eq = wk_eq = eq
    streak, pause_until, latched = 0, None, None
    qrun, quarantined = {}, {}
    open_, rows, closed_rows = [], [], []
    max_dd = 0.0

    def close_until(ts):
        nonlocal eq, peak, streak, pause_until, latched, max_dd
        open_.sort(key=lambda p: p["exit"])
        while open_ and not open_[0]["is_open"] and open_[0]["exit"] <= ts:
            p = open_.pop(0)
            eq += p["pnl"]
            peak = max(peak, eq)
            max_dd = max(max_dd, (peak - eq) / peak * 100)
            streak = streak + 1 if p["pnl"] < 0 else 0
            if streak >= limits["max_consecutive_losses"]:
                pause_until, streak = p["exit"] + pd.Timedelta(hours=limits["pause_hours_after_streak"]), 0
            s = p["strategy"]
            qrun[s] = qrun.get(s, 0) + 1 if p["pnl"] < 0 else 0
            if quarantine == "STREAK8" and qrun[s] >= 8 and s not in quarantined:
                quarantined[s] = p["exit"]
            if latched is None and (peak - eq) / peak * 100 >= limits["max_drawdown_pct"]:
                latched = p["exit"]
            closed_rows.append({"exit_utc": p["exit"], "strategy": s, "pnl": p["pnl"], "equity": eq})

    for r in t.itertuples():
        ts = r.entry_utc
        close_until(ts)
        d, w = ts.normalize(), ts.tz_convert(None).to_period("W")
        if d != day:
            day, day_eq = d, eq
        if w != wk:
            wk, wk_eq = w, eq
        why = None
        if latched is not None:
            why = "dd_latch"
        elif r.strategy in quarantined:
            why = "quarantined_streak8"
        elif len(open_) >= n_max:
            why = "slots_full"
        elif (day_eq - eq) / day_eq * 100 >= limits["daily_loss_pct"]:
            why = "daily_loss"
        elif (wk_eq - eq) / wk_eq * 100 >= limits["weekly_loss_pct"]:
            why = "weekly_loss"
        elif pause_until is not None and ts < pause_until:
            why = "streak_pause"
        lots = risk = 0.0
        if why is None:
            dist = abs(float(r.entry) - float(r.stop))
            lots = math.floor(eq * rp / 100 / (dist * CONTRACT) / LOT_STEP + 1e-9) * LOT_STEP if dist > 0 else 0.0
            lots = round(lots, 8)
            if lots < LOT_MIN:
                why, lots = "below_min_lot", 0.0
            else:
                risk = lots * dist * CONTRACT
                if (sum(p["risk"] for p in open_) + risk) / eq * 100 > total_cap + 1e-9:
                    why, lots, risk = "max_total_risk", 0.0, 0.0
        is_open = r.status != "CLOSED"
        if why is None:
            pnl = (float(r.pnl_usd) + float(getattr(r, "swap_001", 0.0) or 0.0)) * lots / 0.01
            open_.append({"exit": r.exit_utc, "pnl": 0.0 if is_open else pnl, "risk": risk, "strategy": r.strategy,
                          "is_open": is_open})
        rows.append({"entry_utc": ts, "strategy": r.strategy, "status": r.status, "taken": why is None,
                     "why": why or "", "lots": lots, "risk_usd": round(risk, 2)})
    close_until(pd.Timestamp.max.tz_localize("UTC"))
    out = pd.DataFrame(rows)
    cl = pd.DataFrame(closed_rows, columns=["exit_utc", "strategy", "pnl", "equity"])
    summary = {"start": float(capital), "balance": round(eq, 2), "net": round(eq - capital, 2),
               "signals": int(len(out)), "taken": int(out.taken.sum()) if len(out) else 0,
               "closed": int(len(cl)), "open": int(sum(p["is_open"] for p in open_)),
               "win_pct": round(float((cl.pnl > 0).mean() * 100), 1) if len(cl) else None,
               "max_dd_pct": round(max_dd, 2), "dd_latch_utc": str(latched) if latched is not None else None,
               "trading_allowed": latched is None,
               "quarantined": {k: str(v) for k, v in quarantined.items()},
               "skipped": out[~out.taken].why.value_counts().to_dict() if len(out) else {},
               "variant": variant, "quarantine": quarantine}
    return out, summary, cl
