"""MT5 DEMO execution adapter (Step 11, 2026-12-07) - the ONLY module in the project that may send orders.

OFF by default. It refuses to send anything unless ALL of these hold, re-checked before EVERY request:
  1. settings [safety] LIVE_TRADING = false (research guard)
  2. settings [execution] demo_orders_enabled = true AND demo_login = the account number the operator approved
  3. MT5 account_info().trade_mode == ACCOUNT_TRADE_MODE_DEMO (verified from the terminal, never from the name)
  4. account_info().login == demo_login, through the PINNED terminal ([execution] terminal_path)
  5. symbol is XAUUSD; stops are only tightened; one client id = one order (idempotent: the client id is written
     in the order comment and existing positions / recent deals are checked before sending)
If any check fails the request is refused and the reason returned - fail closed."""

from datetime import datetime, timedelta, timezone

import pandas as pd

from xr.broker import Broker, Position, Result, round_lots
from xr.clock import server_to_utc

SYMBOL = "XAUUSD"
MAX_LOTS_PER_ORDER = 0.10      # 2026-12-07 hardening: independent cap - the adapter refuses (never clips) larger
                               # orders whatever the caller sends; config can only make it SMALLER
MAGIC = 770077
PERSONAL_MAGIC = 770078       # operator 2026-12-13: [PERSONAL SETUP] daily-open +/-10 rule (agents/personal_setup.py)
PERSONAL_SINCE = datetime(2026, 12, 13, tzinfo=timezone.utc)   # no PERSONAL_MAGIC deal exists before this
CLOSED_LOOKBACK_DAYS = 30
SERVER_CLOCK = "EET_EU_DST"    # MetaQuotes-Demo server time (same rule as the bar feed)


def _utc(server_epoch) -> pd.Timestamp:
    """MT5 stamps positions / deals in SERVER time; convert exactly like the bar feed does."""
    return server_to_utc(pd.Series(pd.to_datetime([int(server_epoch)], unit="s")), SERVER_CLOCK).iat[0]


class DemoGuardError(RuntimeError):
    pass


class DemoBroker(Broker):
    def __init__(self, settings, spec: dict, mt5=None, magic: int = MAGIC):
        self.s, self.spec = settings, spec
        self.magic = int(magic)                                        # 2026-12-13: one adapter per strategy book
        ex = settings.raw.get("execution") or {}
        self.enabled = bool(ex.get("demo_orders_enabled", False))
        self.login = int(ex.get("demo_login") or 0)
        self.deviation_points = int(ex.get("deviation_points", 30))
        self.terminal = ex.get("terminal_path") or ""          # REQUIRED: pin the AI agent's own MT5 terminal
        self.max_lots = min(MAX_LOTS_PER_ORDER, float(ex.get("max_lots_per_order", MAX_LOTS_PER_ORDER)))
        if mt5 is None:
            import MetaTrader5 as mt5                                  # noqa: N813 - imported only when used
        self.mt5 = mt5
        self.connected = False

    # ------------------------------------------------------------ guard
    def verify(self) -> dict:
        if self.s.raw.get("safety", {}).get("LIVE_TRADING") is not False:
            raise DemoGuardError("LIVE_TRADING is not false")
        if not self.enabled:
            raise DemoGuardError("demo order submission disabled ([execution] demo_orders_enabled = false)")
        if not self.login:
            raise DemoGuardError("no approved demo_login configured")
        if not self.terminal:
            raise DemoGuardError("no [execution] terminal_path - refusing to attach to an unknown terminal")
        if not self.connected:
            kw = {"portable": True} if "mt5_lab" in self.terminal.replace("\\", "/").lower() else {}
            self.connected = bool(self.mt5.initialize(path=self.terminal, **kw))
            if not self.connected:
                raise DemoGuardError(f"MT5 not connected: {self.mt5.last_error()}")
        ai = self.mt5.account_info()
        if ai is None:
            self.connected = False
            raise DemoGuardError("account_info unavailable")
        if ai.trade_mode != self.mt5.ACCOUNT_TRADE_MODE_DEMO:
            raise DemoGuardError(f"account trade_mode {ai.trade_mode} is NOT demo - orders disabled")
        if int(ai.login) != self.login:
            raise DemoGuardError(f"logged-in account {ai.login} is not the approved demo account")
        ti = self.mt5.terminal_info() if hasattr(self.mt5, "terminal_info") else None
        if ti is not None and not getattr(ti, "trade_allowed", True):     # 2026-12-10: say WHY, never send blind
            raise DemoGuardError("MT5_Lab 'Algo Trading' is OFF - the operator must switch it on in the terminal")
        return {"login": ai.login, "server": ai.server, "balance": ai.balance, "equity": ai.equity}

    def reconnect(self) -> dict:
        """The read-only bar feed calls mt5.shutdown() after every update: attach again and re-run EVERY guard."""
        self.connected = False
        return self.verify()

    def quote(self) -> dict:
        t = self.mt5.symbol_info_tick(SYMBOL)
        if t is None:
            raise ConnectionError(f"no {SYMBOL} tick: {self.mt5.last_error()}")
        return {"bid": float(t.bid), "ask": float(t.ask)}

    def _guarded(self, client_id=""):
        try:
            self.verify()
            return None
        except DemoGuardError as e:
            return Result(False, "refused", client_id, reason=str(e))

    # ------------------------------------------------------------ state
    def positions(self) -> list:
        ps = self.mt5.positions_get(symbol=SYMBOL)
        if ps is None:
            raise ConnectionError(f"positions unavailable: {self.mt5.last_error()}")
        out = []
        for p in ps:
            if int(getattr(p, "magic", self.magic)) != self.magic:      # 2026-12-10: a manual / other-EA position on the same
                continue                                     # demo account is not ours (never managed, never closed)
            side = 1 if p.type == self.mt5.POSITION_TYPE_BUY else -1
            out.append(Position(str(p.ticket), p.comment, side, p.volume, p.price_open, p.sl or None, p.tp or None,
                                _utc(p.time), swap=p.swap))
        return out

    @property
    def closed(self) -> list:
        """2026-12-10: close records of OUR positions (entry deal magic == MAGIC) from the MT5 deal history, in the
        SimBroker.closed format the trader journals from (client_id, side, lots, entry, exit, pnl = profit + swap +
        commission + fee, pnl_price = profit, costs, reason SL / TP / stop_out / EXPIRE / ..., time UTC).
        Read-only. Raises when the history is unavailable, so a close is never journaled from a guess."""
        now = datetime.now(timezone.utc)
        deals = self.mt5.history_deals_get(now - timedelta(days=CLOSED_LOOKBACK_DAYS), now + timedelta(days=2))
        if deals is None:
            raise ConnectionError(f"deal history unavailable: {self.mt5.last_error()}")
        m = self.mt5
        e_in, e_outs = getattr(m, "DEAL_ENTRY_IN", 0), (getattr(m, "DEAL_ENTRY_OUT", 1), getattr(m, "DEAL_ENTRY_OUT_BY", 3))
        why = {getattr(m, "DEAL_REASON_SL", 4): "SL", getattr(m, "DEAL_REASON_TP", 5): "TP",
               getattr(m, "DEAL_REASON_SO", 6): "stop_out"}
        ins, outs = {}, {}
        for d in deals:
            if getattr(d, "symbol", SYMBOL) != SYMBOL:
                continue
            pid = int(getattr(d, "position_id", 0) or 0)
            if d.entry == e_in and int(getattr(d, "magic", 0)) == self.magic:
                ins[pid] = d
            elif d.entry in e_outs:
                outs.setdefault(pid, []).append(d)
        rec = []
        for pid, di in ins.items():
            entry_costs = float(getattr(di, "commission", 0.0)) + float(getattr(di, "fee", 0.0))
            for i, d in enumerate(sorted(outs.get(pid, []), key=lambda x: (getattr(x, "time_msc", 0), x.time))):
                costs = float(d.swap) + float(d.commission) + float(getattr(d, "fee", 0.0)) + (entry_costs if i == 0 else 0.0)
                c = str(getattr(d, "comment", "") or "")
                reason = why.get(getattr(d, "reason", None)) or (c[6:] if c.startswith("close ") else (c or "closed"))
                rec.append({"ticket": str(pid), "client_id": di.comment, "side": 1 if di.type == getattr(m, "DEAL_TYPE_BUY", 0)
                            else -1, "lots": float(d.volume), "entry": float(di.price), "exit": float(d.price),
                            "pnl": round(float(d.profit) + costs, 2), "pnl_price": round(float(d.profit), 2),
                            "costs": round(costs, 2), "reason": reason, "time": _utc(d.time), "source": "mt5_history"})
        return rec

    def personal_pnl(self) -> tuple:
        """2026-12-13: (realized, floating) USD of the [PERSONAL SETUP] book (PERSONAL_MAGIC) on this account.
        Raises when MT5 cannot report it (the caller fails closed)."""
        now = datetime.now(timezone.utc)
        deals = self.mt5.history_deals_get(PERSONAL_SINCE, now + timedelta(days=2))
        ps = self.mt5.positions_get(symbol=SYMBOL)
        if deals is None or ps is None:
            raise ConnectionError(f"personal book unavailable: {self.mt5.last_error()}")
        realized = sum(float(d.profit) + float(d.swap) + float(d.commission) + float(getattr(d, "fee", 0.0))
                       for d in deals if int(getattr(d, "magic", 0)) == PERSONAL_MAGIC)
        floating = sum(float(p.profit) + float(getattr(p, "swap", 0.0)) for p in ps
                       if int(getattr(p, "magic", 0)) == PERSONAL_MAGIC)
        return round(realized, 2), round(floating, 2)

    def account(self) -> dict:
        ai = self.mt5.account_info()
        if ai is None:
            return {"balance": 0.0, "equity": 0.0, "connected": False, "mode": "demo"}
        fm = 100.0 * ai.margin_free / ai.equity if ai.equity else 0.0
        bal, eq, extra = ai.balance, ai.equity, {}
        if self.magic == MAGIC:
            # 2026-12-13: the [PERSONAL SETUP] book trades the same DEMO account. Its P/L must never move the ESP
            # virtual account (lot size, day / week limits, 15 % latch) - removed here. Unknown -> fail closed.
            try:
                r, f = self.personal_pnl()
            except Exception as e:                                     # noqa: BLE001
                return {"balance": 0.0, "equity": 0.0, "connected": False, "mode": "demo",
                        "error": f"personal book: {str(e)[:100]}"}
            bal, eq, extra = bal - r, eq - r - f, {"personal_excluded_usd": round(r + f, 2)}
        return {"balance": bal, "equity": eq, "free_margin_pct": round(fm, 1), "connected": True,
                "mode": "demo" if ai.trade_mode == self.mt5.ACCOUNT_TRADE_MODE_DEMO else "NOT_DEMO", **extra}

    def _already_sent(self, client_id: str) -> bool:
        if any(p.client_id == client_id for p in self.positions()):
            return True
        # deals are stamped in SERVER time (ahead of UTC): look one day past "now" so a fresh deal is never missed
        now = datetime.now(timezone.utc)
        deals = self.mt5.history_deals_get(now - timedelta(days=7), now + timedelta(days=1))
        return any(getattr(d, "comment", "") == client_id for d in (deals or ()))

    # ------------------------------------------------------------ requests
    def submit(self, req) -> Result:
        bad = self._guarded(req.client_id)
        if bad:
            return bad
        if req.kind != "market":
            return Result(False, "refused", req.client_id, reason="only market orders are supported")
        if req.stop is None:
            return Result(False, "refused", req.client_id, reason="every order needs a stop")
        if self._already_sent(req.client_id):
            return Result(False, "refused", req.client_id, reason="duplicate client id (already at the broker)")
        lots = round_lots(req.lots, self.spec)
        if lots <= 0:
            return Result(False, "refused", req.client_id, reason="volume below min lot")
        if lots > self.max_lots + 1e-9:
            return Result(False, "refused", req.client_id, reason=f"volume {lots} above the adapter cap {self.max_lots}")
        tick = self.mt5.symbol_info_tick(SYMBOL)
        price = tick.ask if req.side == 1 else tick.bid
        r = self.mt5.order_send({
            "action": self.mt5.TRADE_ACTION_DEAL, "symbol": SYMBOL, "volume": lots,
            "type": self.mt5.ORDER_TYPE_BUY if req.side == 1 else self.mt5.ORDER_TYPE_SELL, "price": price,
            "sl": float(req.stop), "tp": float(req.target or 0.0), "deviation": self.deviation_points,
            "magic": self.magic, "comment": req.client_id[:31], "type_time": self.mt5.ORDER_TIME_GTC,
            "type_filling": self.mt5.ORDER_FILLING_IOC})
        if r is None or r.retcode != self.mt5.TRADE_RETCODE_DONE:
            return Result(False, "rejected", req.client_id,
                          reason=f"retcode {getattr(r, 'retcode', None)} {getattr(r, 'comment', self.mt5.last_error())}")
        return Result(True, "filled" if r.volume >= lots else "partial", req.client_id, filled_lots=r.volume,
                      price=r.price, ticket=str(r.order))

    def modify(self, ticket: str, stop: float = None, target: float = None) -> Result:
        bad = self._guarded()
        if bad:
            return bad
        p = next((x for x in self.positions() if x.ticket == str(ticket)), None)
        if p is None:
            return Result(False, "refused", "", reason="unknown ticket")
        if stop is not None and p.stop is not None and (stop - p.stop) * p.side < 0:
            return Result(False, "refused", p.client_id, reason="widening a stop is forbidden")
        r = self.mt5.order_send({"action": self.mt5.TRADE_ACTION_SLTP, "symbol": SYMBOL, "position": int(ticket),
                                 "sl": float(stop if stop is not None else p.stop or 0.0),
                                 "tp": float(target if target is not None else p.target or 0.0), "magic": self.magic})
        ok = r is not None and r.retcode == self.mt5.TRADE_RETCODE_DONE
        return Result(ok, "modified" if ok else "rejected", p.client_id, ticket=str(ticket),
                      reason="" if ok else f"retcode {getattr(r, 'retcode', None)}")

    def close(self, ticket: str, lots: float = None, reason: str = "manual") -> Result:
        bad = self._guarded()
        if bad:
            return bad
        p = next((x for x in self.positions() if x.ticket == str(ticket)), None)
        if p is None:
            return Result(False, "refused", "", reason="unknown ticket")
        vol = p.lots if lots is None else min(round_lots(lots, self.spec), p.lots)
        tick = self.mt5.symbol_info_tick(SYMBOL)
        r = self.mt5.order_send({
            "action": self.mt5.TRADE_ACTION_DEAL, "symbol": SYMBOL, "volume": vol, "position": int(ticket),
            "type": self.mt5.ORDER_TYPE_SELL if p.side == 1 else self.mt5.ORDER_TYPE_BUY,
            "price": tick.bid if p.side == 1 else tick.ask, "deviation": self.deviation_points, "magic": self.magic,
            "comment": f"close {reason}"[:31], "type_filling": self.mt5.ORDER_FILLING_IOC})
        ok = r is not None and r.retcode == self.mt5.TRADE_RETCODE_DONE
        return Result(ok, "closed" if ok else "rejected", p.client_id, filled_lots=vol if ok else 0.0,
                      price=getattr(r, "price", None), ticket=str(ticket),
                      reason="" if ok else f"retcode {getattr(r, 'retcode', None)}")
