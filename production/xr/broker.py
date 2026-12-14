"""Broker interface + realistic MT5 execution SIMULATOR (Step 5, 2026-12-07). No real orders here.

`Broker` is the one interface the autonomous trader talks to; `SimBroker` (paper) and, later, the guarded DEMO
adapter (execution/demo_broker.py) implement it. The simulator uses the VERIFIED broker specification
(data/context/broker_spec.json, read with symbol_info); if the spec is missing it refuses to start - contract sizes
or rules are never invented.

Modelled: market / limit / stop orders; bid / ask (ask = bid + spread); spread expansion factor (e.g. news);
slippage (seeded random, adverse only, capped by `deviation`); latency in quotes; rejects (probability) and requotes
(price moved beyond deviation during latency); partial fills (fraction of the remaining volume, rest cancelled for
IOC or filled on the next quote); min lot / lot step; stop-level and freeze-level; margin (only when leverage is
verified); commission and swap; duplicate client ids refused; connection loss -> every request fails; positions can
be reconciled with the broker state. Stops may only be tightened, never widened."""

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np


class BrokerError(RuntimeError):
    pass


@dataclass
class OrderRequest:
    client_id: str
    side: int                       # +1 buy, -1 sell
    lots: float
    kind: str = "market"            # market | limit | stop
    price: float = None             # limit / stop trigger price
    stop: float = None
    target: float = None
    deviation: float = 0.30         # max acceptable price change ($) between request and fill
    filling: str = "IOC"            # IOC: unfilled rest cancelled | RETURN: rest stays working


@dataclass
class Result:
    ok: bool
    status: str                     # filled | partial | placed | rejected | requote | refused | disconnected
    client_id: str
    filled_lots: float = 0.0
    price: float = None
    ticket: str = None
    reason: str = ""


@dataclass
class Position:
    ticket: str
    client_id: str
    side: int
    lots: float
    entry: float
    stop: float
    target: float
    open_time: object = None
    swap: float = 0.0
    commission: float = 0.0
    extra: dict = field(default_factory=dict)


class Broker:
    """Interface shared by the simulator and the DEMO adapter."""
    def submit(self, req: OrderRequest) -> Result: raise NotImplementedError
    def positions(self) -> list: raise NotImplementedError
    def modify(self, ticket: str, stop: float = None, target: float = None) -> Result: raise NotImplementedError
    def close(self, ticket: str, lots: float = None) -> Result: raise NotImplementedError
    def account(self) -> dict: raise NotImplementedError


def load_spec(path: Path) -> dict:
    p = Path(path)
    if not p.exists():
        raise BrokerError(f"broker spec missing ({p}) - read it from MT5 first; values are never invented")
    spec = json.loads(p.read_text(encoding="utf-8"))
    need = ("trade_contract_size", "volume_min", "volume_step", "volume_max", "trade_stops_level",
            "trade_freeze_level", "point")
    miss = [k for k in need if spec.get(k) is None]
    if miss:
        raise BrokerError(f"broker spec incomplete: {miss}")
    return spec


def round_lots(lots: float, spec: dict) -> float:
    step, lo, hi = spec["volume_step"], spec["volume_min"], spec["volume_max"]
    v = math.floor(lots / step + 1e-9) * step
    return round(min(v, hi), 8) if v >= lo else 0.0


class SimBroker(Broker):
    def __init__(self, spec: dict, balance: float = 500.0, leverage: float = None, commission_per_lot: float = 0.0,
                 swap_long: float = 0.0, swap_short: float = 0.0, reject_prob: float = 0.0,
                 partial_prob: float = 0.0, partial_frac: float = 0.5, slip_max: float = 0.10, latency_quotes: int = 0,
                 seed: int = 7, slip_fixed: float = None, slippage_stop: float = 0.0, ambiguity: str = "conservative",
                 triple_swap_weekday: int = 2):
        self.spec, self.balance, self.leverage = spec, float(balance), leverage
        self.commission_per_lot, self.swap_long, self.swap_short = commission_per_lot, swap_long, swap_short
        self.reject_prob, self.partial_prob, self.partial_frac = reject_prob, partial_prob, partial_frac
        self.slip_max, self.latency = slip_max, int(latency_quotes)
        # Final parity 2026-12-07: the validated backtest (xr/engine.simulate, base Costs) uses a FIXED entry
        # slippage, stop slippage on SL fills, target fills at the level and "conservative" SL-first ambiguity.
        self.slip_fixed = slip_fixed
        self.slippage_stop = float(slippage_stop)
        if ambiguity not in ("conservative", "optimistic"):
            raise BrokerError("ambiguity must be conservative or optimistic")
        self.ambiguity, self.triple_swap_weekday = ambiguity, int(triple_swap_weekday)
        self.rng = np.random.default_rng(seed)
        self.connected = True
        self.bid = self.ask = None
        self.time = None
        self.spread_mult = 1.0
        self._pos, self._pending, self._seen, self._queue = {}, {}, set(), []
        self._n = 0
        self.closed = []
        self.events = []

    # ---------------------------------------------------------------- market feed
    def quote(self, time, bid: float, spread: float):
        """Feed one quote; latency-delayed requests and pending orders are processed against it."""
        self.time, self.bid = time, float(bid)
        self.ask = self.bid + float(spread) * self.spread_mult
        due, self._queue = [q for q in self._queue if q[0] <= 0], [(n - 1, r, p) for n, r, p in self._queue if n > 0]
        for _, req, ref in due:
            self.events.append(self._fill_market(req, ref))
        for cid, req in list(self._pending.items()):
            trig = (self.ask <= req.price if req.side == 1 else self.bid >= req.price) if req.kind == "limit" else \
                   (self.ask >= req.price if req.side == 1 else self.bid <= req.price)
            if trig:
                del self._pending[cid]
                self.events.append(self._fill_market(req, req.price))
        self._check_exits()

    # ---------------------------------------------------------------- requests
    def _ticket(self) -> str:
        self._n += 1
        return f"SIM{self._n:07d}"

    def _refuse(self, req, status, reason) -> Result:
        return Result(False, status, req.client_id, reason=reason)

    def submit(self, req: OrderRequest) -> Result:
        if not self.connected:
            return self._refuse(req, "disconnected", "no connection to the broker")
        if req.client_id in self._seen:
            return self._refuse(req, "refused", "duplicate client id")
        lots = round_lots(req.lots, self.spec)
        if lots <= 0:
            return self._refuse(req, "refused", f"volume {req.lots} below min lot {self.spec['volume_min']}")
        if self.bid is None:
            return self._refuse(req, "refused", "no quote yet")
        req.lots = lots
        ref = self.ask if req.side == 1 else self.bid
        lvl = self.spec["trade_stops_level"] * self.spec["point"]
        for name, v in (("stop", req.stop), ("target", req.target)):
            if v is not None and abs(v - (req.price or ref)) < lvl:
                return self._refuse(req, "refused", f"{name} inside stops level {lvl}")
        if req.stop is not None and (req.stop - (req.price or ref)) * req.side >= 0:
            return self._refuse(req, "refused", "stop on the wrong side")
        if self.leverage:
            need = (req.price or ref) * self.spec["trade_contract_size"] * lots / self.leverage
            used = sum(p.entry * self.spec["trade_contract_size"] * p.lots / self.leverage for p in self._pos.values())
            if need + used > self.equity():
                return self._refuse(req, "refused", f"insufficient margin (need {need:.2f})")
        self._seen.add(req.client_id)
        if req.kind in ("limit", "stop"):
            if req.price is None:
                return self._refuse(req, "refused", "pending order without price")
            self._pending[req.client_id] = req
            return Result(True, "placed", req.client_id, ticket=req.client_id)
        if self.latency:
            self._queue.append((self.latency - 1, req, ref))
            return Result(True, "placed", req.client_id, reason=f"in flight ({self.latency} quotes)")
        return self._fill_market(req, ref)

    def _fill_market(self, req: OrderRequest, ref: float) -> Result:
        if not self.connected:
            return self._refuse(req, "disconnected", "connection lost before fill")
        if self.rng.random() < self.reject_prob:
            return self._refuse(req, "rejected", "broker rejected the order")
        px = self.ask if req.side == 1 else self.bid
        if abs(px - ref) > req.deviation:
            return self._refuse(req, "requote", f"price moved {px - ref:+.2f} beyond deviation {req.deviation}")
        px += req.side * (float(self.slip_fixed) if self.slip_fixed is not None   # backtest: fixed slippage_entry
                          else float(self.rng.uniform(0, self.slip_max)))          # adverse slippage only
        lots = req.lots
        status = "filled"
        if self.rng.random() < self.partial_prob:
            lots = max(round_lots(req.lots * self.partial_frac, self.spec), self.spec["volume_min"])
            status = "partial" if lots < req.lots else "filled"
        t = self._ticket()
        self._pos[t] = Position(t, req.client_id, req.side, lots, round(px, 2), req.stop, req.target, self.time,
                                commission=-self.commission_per_lot * lots)
        return Result(True, status, req.client_id, filled_lots=lots, price=round(px, 2), ticket=t)

    def modify(self, ticket: str, stop: float = None, target: float = None) -> Result:
        p = self._pos.get(ticket)
        if not self.connected:
            return Result(False, "disconnected", p.client_id if p else "", reason="no connection")
        if p is None:
            return Result(False, "refused", "", reason="unknown ticket")
        frz = self.spec["trade_freeze_level"] * self.spec["point"]
        cur = self.bid if p.side == 1 else self.ask
        if stop is not None:
            if p.stop is not None and (stop - p.stop) * p.side < 0:
                return Result(False, "refused", p.client_id, reason="widening a stop is forbidden")
            if abs(cur - stop) < frz or (stop - cur) * p.side >= 0:
                return Result(False, "refused", p.client_id, reason="stop inside freeze level / beyond price")
            p.stop = stop
        if target is not None:
            p.target = target
        return Result(True, "modified", p.client_id, ticket=ticket)

    def close(self, ticket: str, lots: float = None, reason: str = "manual", slippage: float = 0.0) -> Result:
        """slippage: optional ADVERSE $ amount (R1 2026-12-07: the backtest's EXPIRE exit pays slippage_entry)."""
        p = self._pos.get(ticket)
        if not self.connected or p is None:
            return Result(False, "disconnected" if not self.connected else "refused", p.client_id if p else "",
                          reason="no connection" if not self.connected else "unknown ticket")
        px = (self.bid if p.side == 1 else self.ask) - p.side * abs(float(slippage))
        return self._close_at(ticket, px, reason, lots)

    def _close_at(self, ticket: str, px: float, reason: str, lots: float = None, extra: dict = None) -> Result:
        """Book an exit at an explicit price (commission + swap kept). A closed position leaves `_pos`, so the
        same position can never be closed twice."""
        p = self._pos[ticket]
        lots = p.lots if lots is None else min(round_lots(lots, self.spec), p.lots)
        px = round(float(px), 2)
        pnl = (px - p.entry) * p.side * self.spec["trade_contract_size"] * lots
        share = lots / p.lots
        cost = (p.commission + p.swap) * share - self.commission_per_lot * lots
        self.balance += pnl + cost
        self.closed.append({"ticket": ticket, "client_id": p.client_id, "side": p.side, "lots": lots,
                            "entry": p.entry, "exit": px, "pnl": round(pnl + cost, 2), "pnl_price": round(pnl, 2),
                            "costs": round(cost, 2), "reason": reason, "time": self.time, **(extra or {})})
        p.lots = round(p.lots - lots, 8)
        p.commission -= p.commission * share
        p.swap -= p.swap * share
        if p.lots <= 0:
            del self._pos[ticket]
        return Result(True, "closed", p.client_id, filled_lots=lots, price=px, ticket=ticket)

    def rollover(self, nights: int = 1):
        for p in self._pos.values():
            p.swap += (self.swap_long if p.side == 1 else self.swap_short) * p.lots * nights

    def _check_exits(self):
        """Tick (quote) mode. A stop is a stop-market order: filled at the first price beyond it (this quote) minus
        slippage_stop; a target is a limit: filled AT the target (backtest convention, never better)."""
        for t, p in list(self._pos.items()):
            px = self.bid if p.side == 1 else self.ask
            if p.stop is not None and (px - p.stop) * p.side <= 0:
                self._close_at(t, px - p.side * self.slippage_stop, "SL")
            elif p.target is not None and (px - p.target) * p.side >= 0:
                self._close_at(t, p.target, "TP")

    def bar(self, time, o: float, h: float, l: float, c: float, spread: float, triple_weekday: int = None):
        """Process ONE completed M1 bar (bid OHLC, spread in $) exactly like the validated backtest
        (xr/engine.simulate with base Costs), then leave the quote at the bar close.
          BUY  SL if low <= stop            -> stop - slippage_stop (bar opened below the stop: open - slippage_stop)
          SELL SL if high + spread >= stop  -> stop + slippage_stop (gap: open + spread + slippage_stop)
          BUY  TP if high >= target         -> target  (also on a gap through the target - never better)
          SELL TP if low + spread <= target -> target
          SL and TP inside the same bar: OHLC cannot tell the order -> "conservative" = SL (backtest default).
        Only this bar's own prices are used (no look-ahead). The exit is stamped at the bar close (time + 1 min).
        Swap is charged per position at each 22:00 UTC rollover (Mon-Fri, triple on `triple_swap_weekday`),
        the same convention as xr/engine.rollovers, and remembered in the position (restart-safe)."""
        import pandas as pd
        spr = float(spread) * self.spread_mult
        t_close = pd.Timestamp(time) + pd.Timedelta(minutes=1)
        self.time = t_close
        self._charge_swaps(t_close)
        for t, p in list(self._pos.items()):
            d = p.side
            hit_sl = p.stop is not None and ((l <= p.stop) if d == 1 else (h + spr >= p.stop))
            hit_tp = p.target is not None and ((h >= p.target) if d == 1 else (l + spr <= p.target))
            if hit_sl and hit_tp and self.ambiguity == "optimistic":
                gap = (o < p.stop) if d == 1 else (o + spr > p.stop)
                if not gap:
                    self._close_at(t, p.target, "TP", extra={"ambiguous": True})
                    continue
            if hit_sl:
                gap = (o < p.stop) if d == 1 else (o + spr > p.stop)
                base = (o if d == 1 else o + spr) if gap else p.stop
                self._close_at(t, base - d * self.slippage_stop, "SL",
                               extra={"gap": bool(gap), "ambiguous": bool(hit_tp)})
            elif hit_tp:
                self._close_at(t, p.target, "TP")
        self.quote(t_close, float(c), float(spread))

    def _charge_swaps(self, now):
        if not (self.swap_long or self.swap_short):
            return
        from xr.engine import rollovers
        import pandas as pd
        for p in self._pos.values():
            if p.open_time is None:
                continue
            n = rollovers(pd.Timestamp(p.open_time), pd.Timestamp(now), self.triple_swap_weekday)
            done = int(p.extra.get("swap_nights", 0))
            if n > done:
                p.swap += (self.swap_long if p.side == 1 else self.swap_short) * p.lots * (n - done)
                p.extra["swap_nights"] = n

    # ---------------------------------------------------------------- state
    def positions(self) -> list:
        if not self.connected:
            raise BrokerError("disconnected")
        return list(self._pos.values())

    def equity(self) -> float:
        fl = sum(((self.bid if p.side == 1 else self.ask) - p.entry) * p.side * self.spec["trade_contract_size"] *
                 p.lots + p.swap + p.commission for p in self._pos.values()) if self.bid is not None else 0.0
        return self.balance + fl

    # ---------------------------------------------------------------- persistence (continuous paper, 2026-12-07)
    def snapshot(self) -> dict:
        """Everything needed to continue after a restart. Latency-queued requests are not persisted (paper uses 0)."""
        pos = [{k: (str(v) if k == "open_time" and v is not None else v) for k, v in p.__dict__.items()}
               for p in self._pos.values()]
        pend = [dict(r.__dict__) for r in self._pending.values()]
        return {"balance": self.balance, "positions": pos, "pending": pend, "seen": sorted(self._seen), "n": self._n,
                "closed": [{**c, "time": str(c["time"])} for c in self.closed[-500:]], "time": str(self.time),
                "bid": self.bid, "ask": self.ask}

    def restore(self, snap: dict):
        import pandas as pd
        self.balance, self._n = float(snap["balance"]), int(snap["n"])
        self._seen = set(snap.get("seen", []))
        self._pos = {}
        for d in snap.get("positions", []):
            d = dict(d)
            d["open_time"] = pd.Timestamp(d["open_time"]) if d.get("open_time") not in (None, "None") else None
            self._pos[d["ticket"]] = Position(**d)
        self._pending = {d["client_id"]: OrderRequest(**d) for d in snap.get("pending", [])}
        self.closed = list(snap.get("closed", []))
        if snap.get("bid") is not None:
            self.bid, self.ask = float(snap["bid"]), float(snap["ask"])
        self.time = pd.Timestamp(snap["time"]) if snap.get("time") not in (None, "None") else None

    def account(self) -> dict:
        return {"balance": round(self.balance, 2), "equity": round(self.equity(), 2), "mode": "paper",
                "positions": len(self._pos), "connected": self.connected}


def reconcile(local_open: dict, broker_positions: list) -> dict:
    """Compare what WE think is open (client_id -> lots) with the broker's truth."""
    b = {}
    for p in broker_positions:
        b[p.client_id] = b.get(p.client_id, 0.0) + p.lots
    missing = sorted(k for k in local_open if k not in b)               # we think open, broker says closed
    unknown = sorted(k for k in b if k not in local_open)               # broker has, we never recorded
    size = sorted(k for k in local_open if k in b and abs(local_open[k] - b[k]) > 1e-9)
    return {"ok": not (missing or unknown or size), "missing_at_broker": missing, "unknown_at_broker": unknown,
            "size_mismatch": size}
