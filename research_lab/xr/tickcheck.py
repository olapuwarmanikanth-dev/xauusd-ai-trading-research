"""Tick-level resolution of ambiguous M1 bars (Step 3, 2026-12-07).

When SL and TP are both inside one M1 bar, OHLC cannot tell which came first. For bars inside the broker's tick
window (about 12 months on MetaQuotes-Demo, see data/context/tick_availability.json) the real tick sequence decides:
BUY exits on the BID (SL when bid <= stop, TP when bid >= target); SELL exits on the ASK. Outside the window the
conservative rule (SL first) stays and the trade is reported as unresolved. Ticks are never invented."""

import pandas as pd


def first_hit(ticks: pd.DataFrame, direction: int, stop: float, target: float) -> str:
    if ticks is None or ticks.empty:
        return "unresolved"
    px = ticks.bid if direction == 1 else ticks.ask
    sl = (px <= stop) if direction == 1 else (px >= stop)
    tp = (px >= target) if direction == 1 else (px <= target)
    i_sl = sl.idxmax() if sl.any() else None
    i_tp = tp.idxmax() if tp.any() else None
    if i_sl is None and i_tp is None:
        return "unresolved"
    if i_tp is None or (i_sl is not None and ticks.time[i_sl] <= ticks.time[i_tp]):
        return "SL"
    return "TP"


def resolve(trades: pd.DataFrame, fetch=None) -> dict:
    """trades: engine frame with `ambiguous`, exit_utc, direction, stop, target. fetch(start, end) -> ticks."""
    if fetch is None:
        from xr.data.mt5_feed import ticks_range as fetch
    amb = trades[trades.get("ambiguous", False) == True]  # noqa: E712
    out = {"ambiguous": int(len(amb)), "SL": 0, "TP": 0, "unresolved": 0}
    for r in amb.itertuples():
        minute = pd.Timestamp(r.exit_utc).floor("min")
        res = first_hit(fetch(minute, minute + pd.Timedelta(minutes=1)), int(r.direction), float(r.stop),
                        float(r.target))
        out[res] += 1
    return out
