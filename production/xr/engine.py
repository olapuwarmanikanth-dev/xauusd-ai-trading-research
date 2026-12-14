"""Basic M1 execution engine (Phase 1 core; strategies arrive in Phase 2).

A strategy hands over ORDERS decided from closed bars only; the engine fills and manages them on M1 bid bars:
  * BUY fills at the ask (bid + max(bar spread, spread floor)) + entry slippage; SELL at the bid - slippage.
  * Market orders fill at the OPEN of the first M1 bar at/after `time` (never at a price already in the past).
  * Stop exits pay stop slippage; a gap through the stop fills at the bar open (worse price).
  * Both SL and TP inside one M1 bar -> SL (conservative); the fill minute can only stop out.
  * Trades still open at `expire` close at that minute's close.
  * Optional trade management (all off by default -> identical results): breakeven (`be_r`: stop to entry + be_lock
    once +be_r R was reached), trailing (`trail_r`: stop trails the best price by trail_r x initial risk, only
    tightened), partial exit (`partial_r` / `partial_frac`: close that fraction at +partial_r R). Conservative: a bar
    first tests the stop that was valid at its open; levels reached inside a bar only move the stop from the NEXT
    bar; the fill minute cannot trigger a partial or a stop move. R is always measured on the initial risk.
Results are per-trade in $ for a given lot size and in R (risk = entry-to-stop distance).
"""

from dataclasses import dataclass, field
from typing import Optional

import numpy as np
import pandas as pd


@dataclass
class Order:
    time: pd.Timestamp             # decision time (UTC); must be >= the close of every bar used to decide
    direction: int                 # +1 buy, -1 sell
    stop: float
    target: Optional[float] = None
    expire: Optional[pd.Timestamp] = None
    tag: str = ""
    be_r: Optional[float] = None          # move stop to entry (+ be_lock R) after +be_r R
    be_lock: float = 0.0
    trail_r: Optional[float] = None       # trail the stop trail_r x initial risk behind the best price
    partial_r: Optional[float] = None     # take partial_frac of the position at +partial_r R
    partial_frac: float = 0.5


@dataclass
class Costs:
    spread_floor: float = 0.20
    slippage_entry: float = 0.05
    slippage_stop: float = 0.10
    contract_size: int = 100
    commission_per_lot: float = 0.0
    # Step 3 (2026-12-07) - all defaults reproduce the earlier results exactly
    ambiguity: str = "conservative"      # SL+TP inside one M1 bar: "conservative" = SL, "optimistic" = TP
    delay_bars: int = 0                  # execution latency in whole M1 bars after the decision minute
    swap_long: float = 0.0               # $ per lot per night (broker spec), charged at each 22:00 UTC rollover
    swap_short: float = 0.0
    triple_swap_weekday: int = 2         # Wednesday rollover counts 3 nights (MT5 default for metals)


@dataclass
class Trade:
    order: Order
    entry_time: pd.Timestamp
    entry: float
    exit_time: pd.Timestamp = None
    exit: float = None
    reason: str = None
    extra: dict = field(default_factory=dict)

    @property
    def risk(self) -> float:
        return abs(self.entry - self.order.stop)

    def pnl_points(self) -> float:
        """Points per full position; a partial exit weights its fill by partial_frac."""
        d = self.order.direction
        part = self.extra.get("partial_exit")
        if part is None:
            return (self.exit - self.entry) * d
        f = self.order.partial_frac
        return f * (part - self.entry) * d + (1 - f) * (self.exit - self.entry) * d

    def r(self) -> float:
        return self.pnl_points() / self.risk if self.risk > 0 else float("nan")


def _utc64(ts) -> np.datetime64:
    ts = pd.Timestamp(ts)
    if ts.tzinfo is not None:
        ts = ts.tz_convert("UTC").tz_localize(None)
    return np.datetime64(ts.to_datetime64(), "ns")


def simulate(orders: list, m1: pd.DataFrame, costs: Costs = Costs()) -> list:
    """m1: UTC M1 bars (time, open, high, low, close, spread in points). Orders are processed independently."""
    tt = m1.time.dt.tz_convert("UTC").dt.tz_localize(None) if m1.time.dt.tz is not None else m1.time
    t = tt.to_numpy()
    tns = t.astype("datetime64[ns]")                 # search copy in _utc64's unit: no per-order cast of the array
    o, h, l, c = (m1[k].to_numpy() for k in ("open", "high", "low", "close"))
    spr = np.maximum(m1.spread.to_numpy() / 100.0, costs.spread_floor)
    out = []
    for od in orders:
        i = int(np.searchsorted(tns, _utc64(od.time), side="left")) + max(int(costs.delay_bars), 0)
        if i >= len(t):
            continue
        d = od.direction
        entry = o[i] + spr[i] + costs.slippage_entry if d == 1 else o[i] - costs.slippage_entry
        if (od.stop - entry) * d >= 0:                       # stop on the wrong side of the fill: no trade
            continue
        tr = Trade(od, pd.Timestamp(t[i], tz="UTC"), float(entry))
        end = _utc64(od.expire) if od.expire is not None else t[-1] + np.timedelta64(1, "m")
        risk = abs(entry - od.stop)
        stop = od.stop
        managed = od.be_r is not None or od.trail_r is not None or od.partial_r is not None
        best = entry
        j = i
        while j < len(t) and t[j] < end:
            ask_h, ask_l = h[j] + spr[j], l[j] + spr[j]
            hit_sl = (l[j] <= stop) if d == 1 else (ask_h >= stop)
            hit_tp = od.target is not None and j > i and ((h[j] >= od.target) if d == 1 else (ask_l <= od.target))
            if hit_sl and hit_tp:
                tr.extra["ambiguous"] = True                 # OHLC cannot tell which came first
            gap_sl = hit_sl and j > i and ((o[j] < stop) if d == 1 else (o[j] + spr[j] > stop))
            if hit_sl and hit_tp and costs.ambiguity == "optimistic" and not gap_sl:
                tr.exit, tr.reason = float(od.target), "TP"
                break
            if hit_sl:
                gap = j > i and ((o[j] < stop) if d == 1 else (o[j] + spr[j] > stop))
                base = (o[j] if d == 1 else o[j] + spr[j]) if gap else stop
                moved = stop != od.stop
                tr.exit = float(base - d * costs.slippage_stop)
                tr.reason = ("TRAIL" if od.trail_r is not None else "BE") if moved else "SL"
                break
            if managed and j > i:
                fav = h[j] if d == 1 else ask_l
                if od.partial_r is not None and "partial_exit" not in tr.extra:
                    lvl = entry + d * od.partial_r * risk
                    if (fav - lvl) * d >= 0 and (od.target is None or (od.target - lvl) * d > 0):
                        tr.extra["partial_exit"], tr.extra["partial_time"] = float(lvl), pd.Timestamp(t[j], tz="UTC")
            if hit_tp:
                tr.exit, tr.reason = float(od.target), "TP"
                break
            if managed and j > i:                      # stop moves apply from the next bar
                best = max(best, h[j]) if d == 1 else min(best, ask_l)
                gain = (best - entry) * d
                new = stop
                if od.be_r is not None and gain >= od.be_r * risk:
                    lock = entry + d * od.be_lock * risk
                    new = max(new, lock) if d == 1 else min(new, lock)
                if od.trail_r is not None:
                    tl = best - d * od.trail_r * risk
                    new = max(new, tl) if d == 1 else min(new, tl)
                stop = new
            j += 1
        if tr.exit is None:
            j = min(j, len(t) - 1)
            tr.exit = float(c[j] - costs.slippage_entry if d == 1 else c[j] + spr[j] + costs.slippage_entry)
            tr.reason = "EXPIRE"
        tr.exit_time = pd.Timestamp(t[j], tz="UTC")
        out.append(tr)
    return out


def rollovers(entry: pd.Timestamp, exit_: pd.Timestamp, triple_weekday: int = 2) -> int:
    """Nights charged between entry and exit: each 22:00 UTC crossing (Mon-Fri), triple on `triple_weekday`."""
    if exit_ is None or exit_ <= entry:
        return 0
    n, day = 0, entry.normalize() + pd.Timedelta(hours=22)
    if day <= entry:
        day += pd.Timedelta(days=1)
    while day <= exit_:
        if day.weekday() < 5:
            n += 3 if day.weekday() == triple_weekday else 1
        day += pd.Timedelta(days=1)
    return n


def to_frame(trades: list, lots: float = 0.01, costs: Costs = Costs()) -> pd.DataFrame:
    def swap(tr):
        rate = costs.swap_long if tr.order.direction == 1 else costs.swap_short
        return rate * lots * rollovers(tr.entry_time, tr.exit_time, costs.triple_swap_weekday) if rate else 0.0
    rows = [{"entry_utc": tr.entry_time, "exit_utc": tr.exit_time, "direction": tr.order.direction,
             "entry": tr.entry, "exit": tr.exit, "stop": tr.order.stop, "target": tr.order.target,
             "reason": tr.reason, "r": tr.r(), "tag": tr.order.tag,
             "partial_exit": tr.extra.get("partial_exit"),
             "ambiguous": bool(tr.extra.get("ambiguous", False)), "swap_usd": swap(tr),
             "r_net": (tr.r() + (swap(tr) - costs.commission_per_lot * lots) / (tr.risk * costs.contract_size * lots))
             if tr.risk > 0 else float("nan"),
             "pnl_usd": tr.pnl_points() * costs.contract_size * lots - costs.commission_per_lot * lots + swap(tr)}
            for tr in trades]
    return pd.DataFrame(rows)
