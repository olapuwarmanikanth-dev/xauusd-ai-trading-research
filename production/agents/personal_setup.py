"""[PERSONAL SETUP] - the operator's own daily-open breakout rule on the MT5 DEMO account (operator 2026-12-13).

Rule (operator, verbatim idea): the first candle of the broker day opens at L (e.g. 3950.00).
  * price reaches L + 10 (3960.00) -> BUY 0.01 lot, SL = L
  * price reaches L - 10 (3940.00) -> SELL 0.01 lot, SL = L
  * only ONE trade at a time; when price comes back into the band the same rule applies again
  * exit: SL at the broker, otherwise closed at the end of the broker day (operator choice "Day end close")
UNPROVEN: the 2004-2026 M1 backtest (NEXT reports/personal_setup) shows no edge (day-end variant +$600 over 22 years,
13/23 losing years). DEMO account only, fixed 0.01 lot, every order through execution/demo_broker (all DEMO guards),
own magic PERSONAL_MAGIC so the ESP trader never sees / manages these positions and its risk book excludes their P/L.

Safety on top of the rule (never adds risk): no entry if the price already ran > max_entry_slip past the trigger
(re-armed only inside the band), no entry in the last minutes of the broker day, SL is never moved,
no averaging / no second position. control/PERSONAL_STOP stops the loop; control/EMERGENCY_STOP flattens and blocks.
"""

import json
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

from xr.broker import OrderRequest

SYMBOL = "XAUUSD"
DEFAULTS = {"enabled": False, "lots": 0.01, "distance": 10.0, "max_entry_slip": 20.0,
            "no_entry_after": "22:50", "day_end": "22:55", "poll_s": 5}
TAG = "[PERSONAL SETUP]"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _hm(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


class PersonalSetup:
    def __init__(self, settings, broker, notify=None, state_file: Path = None):
        self.s, self.b = settings, broker
        self.cfg = {**DEFAULTS, **(settings.raw.get("personal_setup") or {})}
        self.root = Path(settings.root)
        self.state_file = Path(state_file or self.root / "logs" / "personal_setup_state.json")
        self.notify = notify or self._notify
        self.st = self._load()

    # ------------------------------------------------------------ state / notifications
    def _load(self) -> dict:
        try:
            return json.loads(self.state_file.read_text(encoding="utf-8"))
        except Exception:                                             # noqa: BLE001 - first start
            return {}

    def save(self, **kw):
        self.st.update(kw)
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.st, default=str), encoding="utf-8")
        tmp.replace(self.state_file)

    def _notify(self, kind: str, payload: dict, severity: str = "INFO"):
        """Same channel as the trader (logs/notifications.jsonl -> Telegram bot + ALERTS.md). Never raises."""
        try:
            import threading
            from xr import alerts
            alerts.append_line(self.root / "logs" / "notifications.jsonl",
                               {"ts_utc": _now_iso(), "mode": "demo", "kind": kind, "severity": severity, **payload})
            threading.Thread(target=alerts.deliver, args=(self.root,), daemon=True).start()
        except Exception:                                             # noqa: BLE001
            pass

    # ------------------------------------------------------------ market facts from the terminal
    def market(self) -> dict:
        """Server-day open L (D1 bar open of the current broker day), bid / ask and server wall time."""
        mt5 = self.b.mt5
        t = mt5.symbol_info_tick(SYMBOL)
        d1 = mt5.copy_rates_from_pos(SYMBOL, mt5.TIMEFRAME_D1, 0, 1)
        if t is None or d1 is None or len(d1) == 0:
            raise ConnectionError(f"no tick / D1 bar: {mt5.last_error()}")
        server = datetime.fromtimestamp(int(t.time), tz=timezone.utc).replace(tzinfo=None)   # server wall clock
        day_open = datetime.fromtimestamp(int(d1[0]["time"]), tz=timezone.utc).replace(tzinfo=None)
        return {"bid": float(t.bid), "ask": float(t.ask), "server": server, "day": str(day_open.date()),
                "level": round(float(d1[0]["open"]), 2), "fresh": day_open.date() == server.date()}

    # ------------------------------------------------------------ one step (called every poll_s seconds)
    def step(self, emergency: bool = False) -> dict:
        m = self.market()
        L, d = m["level"], float(self.cfg["distance"])
        up, dn = round(L + d, 2), round(L - d, 2)
        mins = m["server"].hour * 60 + m["server"].minute
        mine = self.b.positions()                                   # only PERSONAL_MAGIC positions
        out = {"day": m["day"], "level": L, "bid": m["bid"], "positions": len(mine), "action": "none"}

        # 1. a position we had is gone -> closed at the broker (SL) or by us: report it once
        known = self.st.get("open_ticket")
        if known and not any(p.ticket == known for p in mine):
            # audit 2026-12-13: never open the next trade before the previous close is reported (else the SL
            # message and its P/L were lost when open_ticket was overwritten). History lag -> wait; after
            # 12 polls (~1 min) report without P/L.
            tries = int(self.st.get("close_wait", 0)) + 1
            self._report_close(known, "SL/closed at broker" if tries >= 12 else None)
            if self.st.get("open_ticket"):
                self.save(close_wait=tries)
                return {**out, "action": "awaiting_close_record"}
        if emergency:
            for p in mine:
                self._close(p, "EMERGENCY_STOP")
            return {**out, "action": "emergency_flat"}

        # 2. day end: close what is open (operator: "Day end close")
        if mine and mins >= _hm(self.cfg["day_end"]):
            for p in mine:
                self._close(p, "day_end")
            return {**out, "action": "day_end_close"}
        if mine:
            return {**out, "action": "holding"}

        # 3. flat: arm / trigger
        if self.st.get("day") != m["day"]:
            self.save(day=m["day"], level=L, armed=dn < m["bid"] < up, trades_today=0)
        if not m["fresh"] or mins >= _hm(self.cfg["no_entry_after"]):
            return {**out, "action": "no_entry_window"}
        if not self.st.get("armed"):
            if dn < m["bid"] < up:
                self.save(armed=True)
                return {**out, "action": "armed"}
            return {**out, "action": "wait_back_in_band"}
        side = 1 if m["bid"] >= up else (-1 if m["bid"] <= dn else 0)
        if not side:
            return {**out, "action": "watching"}
        trig = up if side == 1 else dn
        if (m["bid"] - trig) * side > float(self.cfg["max_entry_slip"]):
            self.save(armed=False)                               # ran too far past the trigger: wait for the band
            return {**out, "action": "skipped_late"}
        return {**out, **self._open(side, L, trig, m)}

    def _open(self, side: int, L: float, trig: float, m: dict) -> dict:
        n = int(self.st.get("trades_today", 0)) + 1
        cid = f"PS-{m['day'].replace('-', '')}-{n}"
        r = self.b.submit(OrderRequest(client_id=cid, side=side, lots=float(self.cfg["lots"]), stop=L, target=None))
        self.save(armed=False, trades_today=n)
        if not r.ok:
            self.notify("personal_error", {"text": f"{TAG} order refused: {r.reason}"[:300]}, "ERROR")
            return {"action": "refused", "reason": r.reason}
        pos = next((p for p in self.b.positions() if p.client_id == cid), None)
        self.save(open_ticket=pos.ticket if pos else str(r.ticket), open_cid=cid, open_side=side,
                  open_fill=r.price, open_level=L)
        self.notify("personal_opened", {"side": side, "fill": r.price, "stop": L, "trigger": trig, "level": L,
                                        "lots": r.filled_lots, "client_id": cid}, "INFO")
        return {"action": "opened", "side": side, "fill": r.price, "client_id": cid}

    def _close(self, p, why: str):
        r = self.b.close(p.ticket, reason=why)
        if not r.ok:
            self.notify("personal_error", {"text": f"{TAG} close failed ({why}): {r.reason}"[:300]}, "CRITICAL")
            return
        self._report_close(p.ticket, why, r.price)

    def _report_close(self, ticket: str, why: str = None, price: float = None):
        rec = None
        try:
            rec = next((c for c in reversed(self.b.closed) if c["ticket"] == str(ticket)), None)
        except Exception:                                             # noqa: BLE001 - history unavailable: try later
            return
        if rec is None and why is None:
            return                                                    # SL fill not in the history yet: next poll
        self.notify("personal_closed", {"side": self.st.get("open_side"), "entry": self.st.get("open_fill"),
                                        "exit": rec["exit"] if rec else price, "reason": (rec or {}).get("reason") or why,
                                        "pnl_usd": rec["pnl"] if rec else None, "client_id": self.st.get("open_cid")},
                    "INFO")
        # audit 2026-12-13: an SL hit means price touched the day open -> armed again at once (operator: "malli aa
        # level lo ki vaste same rule"); requiring a later price inside the band missed fast moves (e.g. 2026-12-10).
        self.save(open_ticket=None, open_cid=None, open_side=None, open_fill=None, close_wait=0, armed=True)


# =====================================================================================================================
def run_personal(settings, cycles: int = None, mt5=None) -> dict:
    """Windows logon task XAU_AI_PersonalSetup: `python main.py personaltrade`. Own lock, own state, own magic."""
    import logging
    import msvcrt

    from execution.demo_broker import PERSONAL_MAGIC, DemoBroker, DemoGuardError
    from xr.broker import load_spec

    ps_cfg = {**DEFAULTS, **(settings.raw.get("personal_setup") or {})}
    if not ps_cfg["enabled"]:
        return {"error": "[personal_setup] enabled = false"}
    logs = settings.path("logs")
    logs.mkdir(parents=True, exist_ok=True)
    log = logging.getLogger("personal_setup")
    if not log.handlers:
        h = logging.FileHandler(logs / "personal_setup.log", encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        log.addHandler(h)
        log.setLevel(logging.INFO)
    lock = open(logs / "personal_setup.lock", "a+")
    try:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        lock.close()
        return {"error": "another personal setup loop is running"}
    spec = load_spec(settings.root / "data" / "context" / "broker_spec.json")
    broker = DemoBroker(settings, spec, mt5=mt5, magic=PERSONAL_MAGIC)
    ps = PersonalSetup(settings, broker)
    ctl = settings.root / "control"
    n, errs, guard_bad, last, fails = 0, 0, False, None, 0
    log.info("start")
    try:
        while cycles is None or n < cycles:
            n += 1
            if (ctl / "PERSONAL_STOP").exists():
                log.info("PERSONAL_STOP - exiting")
                break
            try:
                broker.verify()
                if guard_bad:
                    ps.notify("personal_error", {"text": f"{TAG} DEMO connection OK again"}, "INFO")
                    guard_bad = False
                res = ps.step(emergency=(ctl / "EMERGENCY_STOP").exists())
                if res["action"] != last or res["action"] in ("opened", "refused", "day_end_close"):
                    log.info(json.dumps(res, default=str))
                    last = res["action"]
                ps.save(heartbeat_utc=_now_iso(), last_action=res["action"])
                errs = 0
            except DemoGuardError as e:
                broker.connected = False
                ps.save(heartbeat_utc=_now_iso(), last_action="guard_refused: " + str(e)[:120])
                if not guard_bad:
                    log.error(f"guard refused: {e}")
                    ps.notify("personal_error", {"text": f"{TAG} DEMO guard refused - no trading: {str(e)[:150]}"},
                              "CRITICAL")
                    guard_bad = True
            except Exception as e:                                   # noqa: BLE001 - log, continue
                errs += 1
                broker.connected = False
                log.error(f"error {type(e).__name__}: {e}\n{traceback.format_exc()}")
                if errs == 20:
                    ps.notify("personal_error", {"text": f"{TAG} 20 errors in a row: {type(e).__name__}: {str(e)[:120]}"},
                              "ERROR")
            if cycles is None or n < cycles:
                fails = fails + 1 if (guard_bad or errs) else 0
                # healthy: every poll_s; MT5 link trouble: 1, 2, 4, 8 min (no terminal relaunch storm, as the ESP loop)
                time.sleep(float(ps_cfg["poll_s"]) if not fails else 60 * min(2 ** (fails - 1), 8))
    finally:
        log.info("stopped")
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        finally:
            lock.close()
    return {"cycles": n}
