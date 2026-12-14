"""COUNTERFACTUAL / ALTERNATIVE-DECISION ENGINE (research copy, 2026-12-09).

Re-executes the SAME orders on the SAME M1 path with the validated `xr.engine.simulate` (same costs, same SL/TP
ambiguity rule) after one controlled change. It never invents a new fill model: modifications are expressed with the
engine's own Order fields (stop, time, be_r). Results are DIAGNOSTIC research: a better counterfactual on a past path
is not proof that the alternative was knowable or will work (that is method_discovery's job, with pre-registration).

Alternatives
  WAIT          the trade is not taken (0 R)
  DELAY_1BAR    enter one signal bar later (order time + tf), same stop / target / expiry; dropped if the stop is
                then on the wrong side (engine rule)
  BE_1R         stop moved to entry after +1R (tightening only; never away from price)
  WIDE_1_5      stop distance x 1.5 from the base fill, same target price (same $ risk => R on the new stop)
  HALF_SIZE     same trade, half the position: R x 0.5 in account terms (expectancy sign unchanged)
  INVALIDATION  diagnostic only: exit at the next M1 open after an H1 close at <= -0.5R (the paper trader's
                invalidation rule); computed on the M1 path with the engine's cost conventions (approximation)."""

from __future__ import annotations

import dataclasses

import numpy as np
import pandas as pd

from xr.engine import Costs, simulate, to_frame

TF_MIN = {"M15": 15, "H1": 60, "H4": 240, "D1": 1440}


def tag_orders(orders: list, strategy: str) -> list:
    return [dataclasses.replace(o, tag=f"{strategy}|{i}") for i, o in enumerate(orders)]


def base_frame(orders: list, m1: pd.DataFrame, costs: Costs = Costs()) -> pd.DataFrame:
    return to_frame(simulate(orders, m1, costs), 0.01, costs)


def variant_orders(orders: list, base: pd.DataFrame, name: str, tf: str = "H4") -> list:
    """Orders for one alternative. `base` = base_frame(orders) (gives the base fill price for WIDE_1_5)."""
    if name == "BE_1R":
        return [dataclasses.replace(o, be_r=1.0, be_lock=0.0) for o in orders]
    if name == "DELAY_1BAR":
        step = pd.Timedelta(minutes=TF_MIN[tf])
        return [dataclasses.replace(o, time=pd.Timestamp(o.time) + step) for o in orders
                if o.expire is None or pd.Timestamp(o.time) + step < pd.Timestamp(o.expire)]
    if name == "WIDE_1_5":
        fill = dict(zip(base.tag, base.entry))
        out = []
        for o in orders:
            if o.tag not in fill:
                continue
            e = fill[o.tag]
            dist = abs(e - o.stop)
            out.append(dataclasses.replace(o, stop=float(e - o.direction * 1.5 * dist)))
        return out
    raise ValueError(name)


def run_variant(orders: list, m1: pd.DataFrame, base: pd.DataFrame, name: str, tf: str = "H4",
                costs: Costs = Costs()) -> pd.DataFrame:
    """-> frame keyed by tag with column r for the alternative (missing tag = not traded = 0 R)."""
    if name == "WAIT":
        return pd.DataFrame({"tag": base.tag, "r": 0.0})
    if name == "HALF_SIZE":
        return pd.DataFrame({"tag": base.tag, "r": base.r * 0.5})
    f = base_frame(variant_orders(orders, base, name, tf), m1, costs)
    if f.empty:                                    # no order survives the change (e.g. DELAY past expiry)
        return pd.DataFrame({"tag": pd.Series(dtype=str), "r": pd.Series(dtype=float), "reason": pd.Series(dtype=str)})
    return f[["tag", "r", "reason"]]


class Path:
    """Fast M1 path lookups (numpy) for path facts and the invalidation counterfactual."""

    def __init__(self, m1: pd.DataFrame, spread_floor: float = 0.20):
        tt = m1.time.dt.tz_convert("UTC").dt.tz_localize(None)
        self.t = tt.to_numpy().astype("datetime64[m]").astype(np.int64)
        self.o, self.h, self.l, self.c = (m1[k].to_numpy() for k in ("open", "high", "low", "close"))
        self.spr = np.maximum(m1.spread.to_numpy() / 100.0, spread_floor) if "spread" in m1 else \
            np.full(len(m1), spread_floor)

    @staticmethod
    def _m(ts) -> int:
        ts = pd.Timestamp(ts)
        ts = ts.tz_convert("UTC").tz_localize(None) if ts.tzinfo else ts
        return int(np.datetime64(ts, "m").astype(np.int64))

    def facts(self, side, entry, stop, target, entry_utc, exit_utc, expire_utc=None) -> dict:
        a = int(np.searchsorted(self.t, self._m(entry_utc), "left"))
        b = int(np.searchsorted(self.t, self._m(exit_utc), "right"))
        risk = abs(entry - stop)
        if b <= a or risk <= 0:
            return {"mfe_r": 0.0, "mae_r": 0.0, "minutes": 0.0, "stop_then_target": False, "bars_missing": 0,
                    "gap_through_stop": False}
        hi, lo = self.h[a:b].max(), self.l[a:b].min()
        mfe = ((hi - entry) if side > 0 else (entry - lo - self.spr[a:b].max())) / risk
        mae = ((entry - lo) if side > 0 else (hi + self.spr[a:b].max() - entry)) / risk
        mins = float(self.t[b - 1] - self.t[a])
        expected = mins + 1
        missing = 0
        if b - a > 1:
            d = np.diff(self.t[a:b])
            missing = int(((d > 1) & (d < 60)).sum())          # short holes inside a session = missing candles
        stt = False
        if target is not None and expire_utc is not None:
            e = int(np.searchsorted(self.t, self._m(expire_utc), "left"))
            if e > b:
                seg_h, seg_l = self.h[b:e], self.l[b:e] + self.spr[b:e]
                stt = bool((seg_h >= target).any()) if side > 0 else bool((seg_l <= target).any())
        gap = False
        x = b - 1
        if x > a:
            gap = bool(self.o[x] < stop) if side > 0 else bool(self.o[x] + self.spr[x] > stop)
        return {"mfe_r": float(max(mfe, 0.0)), "mae_r": float(max(mae, 0.0)), "minutes": mins,
                "stop_then_target": stt, "bars_missing": missing, "gap_through_stop": gap,
                "expected_minutes": expected}

    def invalidation_r(self, side, entry, stop, entry_utc, exit_utc, base_r, slip=0.05, level=-0.5) -> float:
        """Diagnostic: R if closed at the next M1 open after the first H1 close at <= level R before the base exit."""
        a = int(np.searchsorted(self.t, self._m(entry_utc), "left"))
        b = int(np.searchsorted(self.t, self._m(exit_utc), "left"))
        risk = abs(entry - stop)
        if b <= a + 1 or risk <= 0:
            return float(base_r)
        idx = np.arange(a, b)
        hour_close = idx[(self.t[idx] % 60) == 59]                # the M1 bar that closes each hour
        for j in hour_close:
            px = self.c[j] if side > 0 else self.c[j] + self.spr[j]
            if (px - entry) * side / risk <= level and j + 1 < len(self.o):
                k = j + 1
                ex = self.o[k] - slip if side > 0 else self.o[k] + self.spr[k] + slip
                return float((ex - entry) * side / risk)
        return float(base_r)
