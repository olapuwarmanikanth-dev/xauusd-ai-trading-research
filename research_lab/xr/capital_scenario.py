"""VIRTUAL PAPER CAPITAL SCENARIOS (research copy, operator decision 2026-12-09).

Scenario B = $10,000 virtual PAPER capital at 1 % risk (operator's choice); scenario A = $2,500 at 1 % runs in
parallel. Both use the PRODUCTION sizing function (RiskEngine.lots_for: 1 % of equity, rounded DOWN to the lot step,
below the broker minimum -> SKIP, never rounded up) and the production halts (daily 3 %, weekly 6 %, 4 losses ->
24 h pause, max drawdown 15 % -> HARD LATCH: no new trade ever again in that scenario; it is never reset).
The scenarios are kept separate: B's results say nothing about a $2,500 account. Nothing here touches production
capital, risk settings or broker configuration, and nothing sends an order.

simulate_account(trades, capital, eng, limits) is a pure function of its inputs (recomputed from the start each run,
so a restart reproduces the same state, including a latch)."""

from __future__ import annotations

import pandas as pd

SCENARIOS = {"A_2500": 2500.0, "B_10000": 10000.0}


def simulate_account(trades: pd.DataFrame, capital: float, eng, limits: dict, blocked=None) -> tuple:
    """trades: one-position, CLOSED trades sorted by entry (entry_utc, exit_utc, entry, stop, pnl_usd at 0.01 lot, r).
    Optional column swap_001 = realistic swap in USD per 0.01 lot (negative = cost), scaled with the lots.
    blocked(ts) -> True while the safety monitor blocks new entries (skip reason "safety_block").
    -> (per-trade frame, latch time or None)."""
    eq, peak, streak, pause_until, latched = capital, capital, 0, None, None
    day = wk = None
    day_eq = wk_eq = capital
    out = []
    for r in trades.sort_values("entry_utc").itertuples():
        ts = pd.Timestamp(r.entry_utc)
        d, w = ts.normalize(), ts.tz_convert(None).to_period("W") if ts.tzinfo else ts.to_period("W")
        if d != day:
            day, day_eq = d, eq
        if w != wk:
            wk, wk_eq = w, eq
        why = None
        if latched is not None:
            why = "dd_latch"
        elif (day_eq - eq) / day_eq * 100 >= limits["daily_loss_pct"]:
            why = "daily_loss"
        elif (wk_eq - eq) / wk_eq * 100 >= limits["weekly_loss_pct"]:
            why = "weekly_loss"
        elif pause_until is not None and ts < pause_until:
            why = "streak_pause"
        elif blocked is not None and blocked(ts):
            why = "safety_block"
        lots = 0.0
        if why is None:
            lots, _ = eng.lots_for(r.entry, r.stop, eq)
            if lots <= 0:
                why = "below_min_lot"
        if why:
            out.append({"entry_utc": ts, "taken": False, "why": why, "r": r.r, "lots": 0.0, "pnl": 0.0, "equity": eq})
            continue
        pnl = (r.pnl_usd + float(getattr(r, "swap_001", 0.0) or 0.0)) * lots / 0.01
        eq += pnl
        peak = max(peak, eq)
        streak = streak + 1 if pnl < 0 else 0
        if streak >= limits["max_consecutive_losses"]:
            pause_until, streak = pd.Timestamp(r.exit_utc) + pd.Timedelta(hours=limits["pause_hours_after_streak"]), 0
        if (peak - eq) / peak * 100 >= limits["max_drawdown_pct"] and latched is None:
            latched = pd.Timestamp(r.exit_utc)
        out.append({"entry_utc": ts, "taken": True, "why": "", "r": r.r, "lots": lots, "pnl": pnl, "equity": eq})
    return pd.DataFrame(out, columns=["entry_utc", "taken", "why", "r", "lots", "pnl", "equity"]), latched


def summarize(o: pd.DataFrame, capital: float, latched) -> dict:
    tk = o[o.taken] if len(o) else o
    eq = pd.concat([pd.Series([capital]), tk.equity], ignore_index=True) if len(tk) else pd.Series([capital])
    pk = eq.cummax()
    return {"start": capital, "balance": round(float(eq.iloc[-1]), 2), "net": round(float(eq.iloc[-1] - capital), 2),
            "signals": int(len(o)), "taken": int(len(tk)),
            "skipped": o[~o.taken].why.value_counts().to_dict() if len(o) else {},
            "win_pct": round(float((tk.pnl > 0).mean() * 100), 1) if len(tk) else None,
            "max_dd_pct": round(float(((pk - eq) / pk).max() * 100), 1),
            "dd_latch_utc": str(latched) if latched is not None else None,
            "trading_allowed": latched is None}
