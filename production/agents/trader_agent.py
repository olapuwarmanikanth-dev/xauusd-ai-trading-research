"""Agent 18 - the autonomous trader cycle (Step 11, 2026-12-07).

One cycle = observe -> reconcile -> monitor / manage -> decide (agent 16) -> risk (xr.risk, final authority) ->
execute (Broker interface: SimBroker in PAPER, execution.demo_broker only when explicitly enabled) -> journal ->
health (agent 17) -> self-review. Every step is recorded; nothing here can raise a risk limit or widen a stop.

Journal kinds (append-only trade_journal):
  opened   plan + fill (slippage checked by the RiskEngine; a bad fill is closed at once)
  closed   outcome: R, $ P/L, exit reason, holding time, the regime and confidence at entry
  missed   a strategy signal the trader did NOT take, with the wait reasons - reviewed later (was waiting right?)
  review   periodic self-evaluation: win rate vs predicted confidence (Brier score), expectancy, rule violations
Rule changes are never made here: review() only PROPOSES and only after >= min_review_trades closed trades; a
proposal must then pass the normal validation / proof pipeline before any code changes."""

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from xr.broker import OrderRequest, reconcile
from xr.risk import RiskState


EXEC_MODEL = "backtest_parity_v1"      # 2026-12-07: SimBroker.bar fills = xr/engine.simulate conventions


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class TraderAgent:
    name = "trader_agent"

    def __init__(self, settings, db, store, decision_engine, risk_engine, broker, health=None, mode: str = "paper",
                 state_dir: Path = None):
        if mode not in ("paper", "demo"):
            raise ValueError("mode must be paper or demo - live trading does not exist in this project")
        if getattr(risk_engine, "mode", mode) != mode:
            raise ValueError(f"RiskEngine mode {getattr(risk_engine, 'mode', None)!r} does not match trader mode {mode!r}")
        if mode != "paper" and getattr(risk_engine, "evidence", False):
            raise ValueError("evidence mode is PAPER only - a broker (demo) trader needs the deterministic risk profile")
        self.s, self.db, self.store = settings, db, store
        self.de, self.risk, self.broker, self.health, self.mode = decision_engine, risk_engine, broker, health, mode
        self.state_file = Path(state_dir or settings.root / "data" / "trader") / f"state_{mode}.json"   # legacy only
        self.control = Path(settings.root) / "control"
        self.min_review = int((settings.raw.get("trader") or {}).get("min_review_trades", 50))
        k = settings.root / "knowledge" / "exit_rules.json"
        rules = json.loads(k.read_text(encoding="utf-8")) if k.exists() else {}
        # R2 2026-12-07 (operator approved): per-strategy switches in [exits] disabled_rules switch OFF a studied
        # rule for that strategy only; the study result (knowledge/exit_rules.json) and the code stay untouched.
        self.disabled_rules = {k: set(v) for k, v in ((settings.raw.get("exits") or {}).get("disabled_rules") or {}).items()}
        self.exit_rules = {name: [r for r, v in d.get("rules", {}).items() if v.get("verdict") == "ACCEPTED"
                                  and r not in self.disabled_rules.get(name, set())]
                           for name, d in rules.items()}
        self.expire_slippage = float((settings.raw.get("costs") or {}).get("slippage_entry", 0.0))
        self._exp_ids, self._exp = None, {}
        self.notify_file = Path(settings.root) / "logs" / "notifications.jsonl"
        self.reconciled = False

    # ------------------------------------------------------------ notifications (local, no credentials)
    def notify(self, kind: str, payload: dict, severity: str = "INFO"):
        """Append one line to logs/notifications.jsonl (opened / closed / health / emergency / snapshot problems).
        Local file only: no network, no credentials. A remote channel (e.g. Telegram) would read this file and is
        NOT implemented - it needs operator-provided credentials (see REMAINING_FEATURE_GAPS.md). Never raises."""
        try:
            from xr import alerts as _al                             # RESEARCH 12-10: locked append (no lost line)
            _al.append_line(self.notify_file, {"ts_utc": _now(), "mode": self.mode, "kind": kind,
                                               "severity": severity, **payload})
            # 2026-12-09 (audit must-have 4): forward at once in a background thread (Telegram only if the operator
            # set XAU_TG_BOT_TOKEN / XAU_TG_CHAT_ID; ALERTS.md always). Never blocks or stops trading.
            import threading
            from xr import alerts
            threading.Thread(target=alerts.deliver, args=(Path(self.notify_file).parents[1],), daemon=True).start()
        except Exception:                                             # noqa: BLE001 - a notification never stops trading
            pass

    # ------------------------------------------------------------ OLD SIGNAL (operator 2026-12-13)
    def report_old_signals(self, now, prev_bar, max_age_h: int = 24) -> int:
        """A strategy signal whose bar closed while this trader was off / disconnected (PC off, net off, MT5 down) is
        NOT traded (the validated entry is gone) - it is reported ONCE as an info message, the same idea as the old
        project's OLD SIGNAL. Only when a gap was really missed; last `max_age_h` hours; raw strategy signal (the
        decision checks are not replayed). Never raises, never places an order."""
        try:
            if not prev_bar:
                return 0
            from agents.decision_engine import AsOfStore, TF_MIN as DTF
            from strategies import library
            now = pd.Timestamp(now)
            seen_until = pd.Timestamp(prev_bar) + pd.Timedelta(minutes=15)          # last bar the trader evaluated
            max_age = pd.Timedelta(minutes=self.de.cfg["signal_max_age_minutes"])
            if now - seen_until <= max_age:
                return 0                                                            # no gap: nothing was missed
            lo, hi = max(seen_until, now - pd.Timedelta(hours=max_age_h)), now - max_age
            st = AsOfStore(self.de.store, now)
            state = self._load()
            sent = list(state.get("old_signals_sent") or [])
            n = 0
            for c in self.de.eligible(self.mode):
                tf = c["tf"]
                df = st.read(tf, now - pd.Timedelta(days=500 if tf in ("H4", "D1") else 90))
                if len(df) < 250:
                    continue
                p = {**library.DEFAULTS.get(c["family"].split(":")[-1].split("+")[0], library.COMMON), **c["params"]}
                for o in library.generate(df, c["family"], p, tf):
                    t = pd.Timestamp(o.time)
                    key = f"{c['name']}|{t}"
                    if not (lo < t <= hi) or key in sent:
                        continue
                    if c.get("confirm") and not self.de.confirm_in_position(st, c["confirm"], int(o.direction), at=t):
                        continue                             # 2026-12-14 combo: unconfirmed signal = no call at all
                    sent.append(key)
                    n += 1
                    bar = df[df.time + pd.Timedelta(minutes=DTF[tf]) == t]
                    m1 = st.read("M1", now - pd.Timedelta(hours=6))
                    self.notify("old_signal", {"strategy": c["name"], "side": int(o.direction), "signal_close": str(t),
                                               "entry": round(float(bar.close.iat[-1]), 2) if len(bar) else None,
                                               "now": round(float(m1.close.iat[-1]), 2) if len(m1) else None,
                                               "stop": round(float(o.stop), 2),
                                               "target": None if o.target is None else round(float(o.target), 2)},
                                "WARNING")
            self.update_state(old_signals_sent=sent[-50:])
            return n
        except Exception:                                             # noqa: BLE001 - info only, never stops trading
            return 0

    # ------------------------------------------------------------ persistent account state
    # State lives in the database (table trader_state, one row per mode); a legacy JSON file is migrated once.
    def _load(self) -> dict:
        r = self.db.query("SELECT state_json FROM trader_state WHERE mode = ?", (self.mode,))
        if r:
            return json.loads(r[0]["state_json"])
        if self.state_file.exists():
            return json.loads(self.state_file.read_text(encoding="utf-8"))
        return {}

    def _save(self, st: dict):
        with self.db.tx() as c:
            c.execute("INSERT INTO trader_state(mode, state_json, updated_utc) VALUES (?, ?, ?) ON CONFLICT(mode) DO "
                      "UPDATE SET state_json = excluded.state_json, updated_utc = excluded.updated_utc",
                      (self.mode, json.dumps(st, default=str), _now()))

    def update_state(self, **kw) -> dict:
        st = self._load()
        st.update(kw)
        self._save(st)
        return st

    # ------------------------------------------------------------ paper broker persistence
    def persist(self):
        """Save the paper broker after every change (positions, balance, closed trades, used client ids)."""
        if hasattr(self.broker, "snapshot"):
            with self.db.tx() as c:
                c.execute("INSERT INTO paper_broker(mode, snapshot_json, updated_utc) VALUES (?, ?, ?) ON CONFLICT(mode) "
                          "DO UPDATE SET snapshot_json = excluded.snapshot_json, updated_utc = excluded.updated_utc",
                          (self.mode, json.dumps(self.broker.snapshot(), default=str), _now()))

    def restore_broker(self) -> bool:
        """Restore the paper broker. A snapshot that cannot be parsed or fails the sanity checks is NEVER guessed
        at: the broker stays empty, the raw text is kept in trader_state, a CRITICAL risk event is written and new
        entries stay blocked (uncertain) until the operator resolves `snapshot-corrupt` (2026-12-07 hardening)."""
        r = self.db.query("SELECT snapshot_json FROM paper_broker WHERE mode = ?", (self.mode,))
        if not (r and hasattr(self.broker, "restore")):
            return False
        raw = r[0]["snapshot_json"]
        before = self.broker.snapshot()
        try:
            snap = json.loads(raw)
            bal = float(snap["balance"])
            if not np.isfinite(bal) or bal <= 0:
                raise ValueError(f"balance {bal!r} is not a positive number")
            for d in snap.get("positions", []):
                if int(d["side"]) not in (1, -1) or float(d["lots"]) <= 0 or d.get("stop") is None:
                    raise ValueError(f"position {d.get('ticket')} has no valid side / lots / stop")
                if (float(d["stop"]) - float(d["entry"])) * int(d["side"]) >= 0:
                    raise ValueError(f"position {d.get('ticket')} stop is on the wrong side")
            self.broker.restore(snap)
            return True
        except Exception as e:                                       # noqa: BLE001 - fail closed, never crash
            self.broker.restore(before)
            why = f"{type(e).__name__}: {e}"[:200]
            self.update_state(snapshot_corrupt=why, corrupt_snapshot_raw=str(raw)[:200000], corrupt_seen_utc=_now())
            self.risk._event("paper_snapshot_corrupt", "CRITICAL", {"error": why})
            self.notify("snapshot_corrupt", {"error": why}, "CRITICAL")
            return False

    # ------------------------------------------------------------ operator controls (files in control/)
    def control_flags(self) -> dict:
        """PAPER_* files control the paper trader, DEMO_* files the DEMO trader (2026-12-10); EMERGENCY_STOP is
        shared - it flattens and blocks BOTH."""
        p = "PAPER" if self.mode == "paper" else "DEMO"
        return {"paused": (self.control / f"{p}_PAUSE").exists(), "stopped": (self.control / f"{p}_STOP").exists(),
                "emergency": (self.control / "EMERGENCY_STOP").exists()}

    def emergency_flatten(self, now) -> list:
        """EMERGENCY_STOP: close every open paper position at the current price and block new entries."""
        out = []
        for p in self.broker.positions():
            res = self.broker.close(p.ticket, reason="emergency_stop")
            out.append({"ticket": p.ticket, "ok": res.ok})
        if out:
            self.risk._event("emergency_flatten", "CRITICAL", {"closed": out}, now)
            self.notify("emergency_flatten", {"closed": out}, "CRITICAL")
            self.do_reconcile()
            self.persist()
        return out

    def virtual_account(self, acc: dict, st: dict) -> dict:
        """Operator 2026-12-07: the agent trades a $500 account whatever the DEMO balance is ([trader]
        risk_capital_usd). Virtual = cap + P/L since the first time this account was seen, never above the real
        value -> lot size, daily / weekly / drawdown limits all work on $500. Only ever LOWERS risk."""
        cap = float((self.s.raw.get("trader") or {}).get("risk_capital_usd", 0) or 0)
        if cap <= 0:
            return acc
        base = float(st.setdefault("capital_baseline", acc["balance"]))
        v = dict(acc)
        v["balance"] = min(acc["balance"], cap + acc["balance"] - base)
        v["equity"] = min(acc["equity"], cap + acc["equity"] - base)
        v["real_balance"], v["real_equity"] = acc["balance"], acc["equity"]
        return v

    def risk_watch(self, now) -> list:
        """RESEARCH 2026-12-10 (alert coverage): notify when the set of risk HALT reasons changes - a halt appears
        (daily / weekly limit, max-drawdown latch, loss-streak pause, margin, broker disconnect, emergency) -> CRITICAL;
        a halt disappears -> WARNING 'risk_halt_cleared' naming what cleared, so a latch can never clear silently.
        Read-only: changes no limit, opens / closes nothing."""
        reasons = sorted(self.risk.halted(self.risk_state(now)))
        prev = self._load().get("risk_halt_reasons") or []
        if reasons != prev:
            new, gone = sorted(set(reasons) - set(prev)), sorted(set(prev) - set(reasons))
            if new:
                self.notify("risk_halt", {"reasons": reasons, "new": new}, "CRITICAL")
            if gone:
                self.notify("risk_halt_cleared", {"cleared": gone, "still": reasons}, "WARNING")
            self.update_state(risk_halt_reasons=reasons)
        return reasons

    def risk_state(self, now) -> RiskState:
        st = self._load()
        acc = self.virtual_account(self.broker.account(), st)
        now = pd.Timestamp(now)
        day, week = str(now.normalize().date()), str((now.normalize() - pd.Timedelta(days=now.weekday())).date())
        if st.get("day") != day:
            st["day"], st["day_start_equity"] = day, acc["equity"]
        if st.get("week") != week:
            st["week"], st["week_start_equity"] = week, acc["equity"]
        st["peak_equity"] = max(float(st.get("peak_equity", acc["equity"])), acc["equity"])
        self._save(st)
        pos = self.broker.positions() if acc.get("connected", True) else []
        return RiskState(balance=acc["balance"], equity=acc["equity"], peak_equity=st["peak_equity"],
                         day_start_equity=st["day_start_equity"], week_start_equity=st["week_start_equity"],
                         open_positions=len(pos),
                         open_risk_usd=sum(abs(p.entry - p.stop) * p.lots * self.risk.spec["trade_contract_size"]
                                           for p in pos if p.stop is not None),
                         consecutive_losses=int(st.get("consecutive_losses", 0)),
                         last_loss_time=pd.Timestamp(st["last_loss_time"]) if st.get("last_loss_time") else None,
                         free_margin_pct=float(acc.get("free_margin_pct", 100.0)), connected=acc.get("connected", True),
                         reconciled=self.reconciled, now=now)

    # ------------------------------------------------------------ operator-approved paper account rebase
    REBASE_FILE = "PAPER_REBASE.json"

    def rebase_if_requested(self, now=None) -> dict:
        """Operator 2026-12-09: start a NEW paper account (e.g. $2,500 so that 0.01 lot fits the 1 % rule) once the
        current one is FLAT. control/PAPER_REBASE.json = {"to_balance": 2500}. Nothing happens while any position,
        pending request or open / uncertain order exists (the running trade finishes on its own SL / TP / expiry).
        The old snapshot + state are archived (DB log + JSON file); the loss streak is KEPT (never relaxed); day /
        week / peak equity and the capital baseline restart at the new balance. Returns {} when nothing was done."""
        f = self.control / self.REBASE_FILE
        if self.mode != "paper" or not f.exists():
            return {}
        try:
            to = float(json.loads(f.read_text(encoding="utf-8"))["to_balance"])
            if not np.isfinite(to) or to <= 0:
                raise ValueError(f"to_balance {to!r}")
        except Exception as e:                                       # noqa: BLE001 - bad request: refuse, keep file
            self.risk._event("paper_rebase_refused", "WARNING", {"error": str(e)[:200]}, now)
            return {"rebased": False, "reason": f"bad request: {e}"[:200]}
        if self.broker.positions() or getattr(self.broker, "_pending", None) or self.open_orders() or self.uncertain():
            return {"rebased": False, "reason": "waiting until flat"}
        old = self.broker.snapshot()
        st = self._load()
        stamp = pd.Timestamp.now(tz="UTC").strftime("%Y%m%dT%H%M%S")
        (self.control / f"PAPER_REBASE_archive_{stamp}.json").write_text(
            json.dumps({"old_snapshot": old, "old_state": st}, indent=1, default=str), encoding="utf-8")
        new = dict(old, balance=to, positions=[], pending=[])
        self.broker.restore(new)
        st.update(day_start_equity=to, week_start_equity=to, peak_equity=to, capital_baseline=to,
                  rebased_utc=_now(), rebased_from=old["balance"], rebased_to=to)
        self._save(st)
        self.persist()
        f.replace(self.control / f"PAPER_REBASE_done_{stamp}.json")
        info = {"from_balance": old["balance"], "to_balance": to, "archive": f"PAPER_REBASE_archive_{stamp}.json"}
        self.risk._event("paper_rebase", "INFO", info, now)
        self.db.log(self.name, f"paper account rebased {old['balance']} -> {to} (operator request)")
        self.notify("paper_rebase", info)
        return {"rebased": True, **info}

    # ------------------------------------------------------------ reconcile
    def open_orders(self) -> dict:
        return {r["client_id"]: r["lots"] for r in self.db.query(
            "SELECT client_id, lots FROM orders WHERE mode = ? AND status = 'open'", (self.mode,))}

    def uncertain(self) -> list:
        """Orders whose real state is unknown (e.g. crash between submit and save). Entries stay blocked until the
        operator resolves them (`main.py paper resolve CLIENT_ID`)."""
        u = [r["client_id"] for r in self.db.query(
            "SELECT client_id FROM orders WHERE mode = ? AND status IN ('unknown', 'submitted')", (self.mode,))]
        st = self._load()
        if st.get("gap_uncertain"):
            u.append("price-gap:" + str(st["gap_uncertain"]))
        if st.get("snapshot_corrupt"):
            u.append("snapshot-corrupt:" + str(st["snapshot_corrupt"]))
        return u

    def resolve(self, ref: str, note: str = "operator resolved") -> bool:
        if ref.startswith("price-gap") or ref.startswith("snapshot-corrupt"):
            self.update_state(**({"gap_uncertain": None} if ref.startswith("price-gap") else {"snapshot_corrupt": None}))
            self.risk._event("uncertain_resolved", "INFO", {"ref": ref, "note": note})
            return True
        if not self._order(ref):
            return False
        self._set_status(ref, "resolved_manual", {"note": note})
        self.risk._event("uncertain_resolved", "INFO", {"ref": ref, "note": note})
        return True

    def do_reconcile(self) -> dict:
        try:
            res = reconcile(self.open_orders(), self.broker.positions())
        except Exception as e:                                        # disconnected -> not reconciled, no trading
            self.reconciled = False
            return {"ok": False, "error": str(e)}
        for cid in res["missing_at_broker"]:                          # closed by SL / TP while we were away
            self._journal_close_from_broker(cid)
        res = reconcile(self.open_orders(), self.broker.positions())
        res["uncertain"] = self.uncertain()
        res["ok"] = res["ok"] and not res["uncertain"]
        self.reconciled = res["ok"]
        if not res["ok"]:
            self.risk._event("reconcile_mismatch", "CRITICAL", res)
        return res

    # ------------------------------------------------------------ journal helpers
    def _order(self, cid):
        r = self.db.query("SELECT * FROM orders WHERE client_id = ?", (cid,))
        return dict(r[0]) if r else None

    def _set_status(self, cid, status, detail=None):
        with self.db.tx() as c:
            c.execute("UPDATE orders SET status = ?, detail_json = COALESCE(?, detail_json), updated_utc = ? "
                      "WHERE client_id = ?", (status, json.dumps(detail, default=str) if detail else None, _now(), cid))

    def _journal_close_from_broker(self, cid):
        o = self._order(cid)
        closed = [c for c in getattr(self.broker, "closed", []) if c["client_id"] == cid]
        if o is None:
            return
        if not closed:
            self._set_status(cid, "unknown", {"note": "not at broker and no close record"})
            return
        det = json.loads(o["detail_json"] or "{}")
        pnl = sum(c["pnl"] for c in closed)
        pnl_px = sum(c.get("pnl_price", c["pnl"]) for c in closed)
        risk_usd = abs(o["entry"] - o["stop"]) * o["lots"] * self.risk.spec["trade_contract_size"] if o["stop"] else 0
        last = closed[-1]
        hold_h = None
        try:
            hold_h = round((pd.Timestamp(last["time"]) - pd.Timestamp(o["created_utc"])).total_seconds() / 3600, 2)
        except (ValueError, TypeError):
            pass
        # r = PRICE R (same definition as the backtest trade files); r_net includes swap / commission
        out = {"side": o["side"], "r": round(pnl_px / risk_usd, 3) if risk_usd else 0.0,
               "r_net": round(pnl / risk_usd, 3) if risk_usd else 0.0, "pnl_usd": round(pnl, 2),
               "costs_usd": round(pnl - pnl_px, 2), "reason": last["reason"], "exit": last["exit"],
               "exit_utc": str(last["time"]), "entry_utc": o["created_utc"], "entry": o["entry"], "stop": o["stop"],
               "target": o["target"], "planned_entry": (det.get("plan") or {}).get("entry"), "holding_h": hold_h,
               "gap": bool(last.get("gap", False)), "ambiguous_bar": bool(last.get("ambiguous", False)),
               "confidence": det.get("confidence"), "regime": det.get("regime"), "win": int(pnl_px > 0),
               "evidence_valid": bool(det.get("evidence_valid", False))}
        self.db.insert("trade_journal", kind="closed", ref=cid, ts_utc=str(last["time"]), strategy=det.get("strategy"),
                       regime=det.get("regime"), plan_json=det.get("plan"), outcome_json=out, added_utc=_now())
        self._set_status(cid, "closed", {**det, "outcome": out})
        self.notify("closed", {"client_id": cid, "strategy": det.get("strategy"), **{k: out[k] for k in
                    ("side", "entry", "stop", "reason", "exit", "r", "pnl_usd", "holding_h")}})
        st = self._load()
        st["consecutive_losses"] = (int(st.get("consecutive_losses", 0)) + 1) if pnl < 0 else 0
        if pnl < 0:
            st["last_loss_time"] = str(last["time"])
        self._save(st)

    # ------------------------------------------------------------ R1: validated max_hold expiry (backtest parity)
    def _expiry_map(self) -> dict:
        """client_id -> expiry timestamp from the order's stored plan (survives restarts: it lives in the DB).
        A position opened before R1 has no stored expiry: it is NOT time-managed (never guessed) and is reported."""
        ids = tuple(sorted(p.client_id for p in self.broker.positions()))
        if ids != self._exp_ids:
            m, legacy = {}, []
            for cid in ids:
                plan = json.loads((self._order(cid) or {}).get("detail_json") or "{}").get("plan") or {}
                try:
                    m[cid] = pd.Timestamp(plan["expire"]) if plan.get("expire") else None
                except (ValueError, TypeError):
                    m[cid] = None
                if m[cid] is None:
                    legacy.append(cid)
            st = self._load()
            new = [c for c in legacy if c not in st.get("no_expiry_warned", [])]
            if new:
                self.update_state(no_expiry_warned=st.get("no_expiry_warned", []) + new)
                self.risk._event("position_without_expiry", "WARNING", {"client_ids": new,
                                 "note": "opened before R1 or plan has no valid expiry - held to SL / TP only"})
            self._exp_ids, self._exp = ids, m
        return self._exp

    def expire_due(self, bar_time) -> list:
        """Called after each replayed M1 bar (its SL / TP quotes are processed FIRST, so SL / TP keep priority).
        Backtest rule (xr/engine.simulate): the trade is closed at the CLOSE of the first M1 bar whose open time is
        >= expire, paying slippage_entry. A closed position is gone from the broker, so it can never exit twice."""
        acts = []
        exp = self._expiry_map()
        for p in self.broker.positions():
            e = exp.get(p.client_id)
            if e is not None and pd.Timestamp(bar_time) >= e:
                kw = {"slippage": self.expire_slippage} if self.mode == "paper" else {}
                res = self.broker.close(p.ticket, reason="EXPIRE", **kw)
                acts.append({"ticket": p.ticket, "client_id": p.client_id, "action": "close", "rule": "max_hold",
                             "expire": str(e), "bar": str(bar_time), "ok": res.ok})
        if acts:
            self.persist()
        return acts

    # ------------------------------------------------------------ management (validated exit rules only)
    def manage(self, now) -> list:
        acts = []
        h1 = self.store.read("H1", pd.Timestamp(now) - pd.Timedelta(days=5))
        h1 = h1[h1.time + pd.Timedelta(hours=1) <= pd.Timestamp(now)]
        if h1.empty:
            return acts
        last_close = float(h1.close.iat[-1])
        for p in self.broker.positions():
            o = self._order(p.client_id) or {}
            strat = json.loads(o.get("detail_json") or "{}").get("strategy")
            if "invalidation" in self.exit_rules.get(strat, []) and p.stop is not None:
                r_close = (last_close - p.entry) * p.side / abs(p.entry - p.stop)
                if r_close <= -0.5:
                    res = self.broker.close(p.ticket, reason="invalidation")
                    acts.append({"ticket": p.ticket, "action": "close", "rule": "invalidation", "ok": res.ok})
        if acts:
            self.persist()
        return acts

    # ------------------------------------------------------------ the cycle
    def cycle(self, now=None, price: float = None, spread: float = None) -> dict:
        now = pd.Timestamp(now or pd.Timestamp.now(tz="UTC"))
        out = {"ts_utc": str(now), "mode": self.mode}
        flags = self.control_flags()
        if flags["emergency"]:
            out["emergency_closed"] = self.emergency_flatten(now)
        out["reconcile"] = self.do_reconcile()
        if out["reconcile"].get("ok"):
            out["managed"] = self.manage(now)
            self.do_reconcile()
        self.persist()
        if flags["paused"] or flags["stopped"]:
            out["decision"] = {"action": "PAUSED", "wait": ["operator pause / stop - open positions still managed"]}
            return out
        rs = self.risk_state(now)
        dec = self.de.decide(now=now, mode=self.mode, risk_state=rs, price=price, spread=spread)
        out["decision"] = {"id": dec.get("id"), "action": dec["action"], "wait": dec.get("wait")}
        sigs = (dec.get("evidence", {}).get("6_matching_strategies") or {}).get("signals_now") or []
        if dec["action"] == "WAIT" and sigs:
            self.db.insert("trade_journal", kind="missed", ref=str(dec.get("id")), ts_utc=str(now),
                           strategy=",".join(s["strategy"] for s in sigs),
                           regime=(dec["evidence"].get("1_market_condition") or {}).get("label"),
                           plan_json=sigs, outcome_json={"wait": dec.get("wait"), "price": price}, added_utc=_now())
        if dec["action"] in ("BUY", "SELL") and dec.get("plan"):
            out["execution"] = self.execute(dec, now)
            self.persist()
        return out

    def execute(self, dec: dict, now) -> dict:
        p = dec["plan"]
        cid = f"xr-{self.mode}-{dec.get('id')}"
        if self._order(cid):
            return {"ok": False, "reason": "duplicate decision id - already executed"}
        if p.get("signal_close"):                                     # one trade per strategy signal bar
            for r in self.db.query("SELECT detail_json FROM orders WHERE mode = ?", (self.mode,)):
                q = (json.loads(r["detail_json"] or "{}").get("plan") or {})
                if q.get("strategy") == p["strategy"] and q.get("signal_close") == p["signal_close"]:
                    return {"ok": False, "reason": "duplicate signal - this strategy bar was already traded"}
        regime = (dec["evidence"].get("1_market_condition") or {}).get("label")
        # EXEC_MODEL marks trades executed with the backtest-parity fill model; only these count as paper evidence
        detail = {"strategy": p["strategy"], "plan": p, "confidence": dec.get("confidence"), "regime": regime,
                  "exec_model": EXEC_MODEL, "evidence_valid": self.mode == "paper"}
        self.db.insert("orders", client_id=cid, decision_id=dec.get("id"), mode=self.mode, side=p["side"],
                       lots=p["lots"], entry=p["entry"], stop=p["stop"], target=p["target"], status="submitted",
                       detail_json=detail, created_utc=str(now))
        res = self.broker.submit(OrderRequest(cid, p["side"], p["lots"], stop=p["stop"], target=p["target"]))
        self.persist()                                                # fill saved before anything else can fail
        if not res.ok or res.status not in ("filled", "partial"):
            self._set_status(cid, "failed", {**detail, "broker": res.__dict__})
            self.risk._event("order_failed", "WARNING", res.__dict__, now)
            return {"ok": False, "status": res.status, "reason": res.reason}
        with self.db.tx() as c:
            c.execute("UPDATE orders SET status='open', lots=?, entry=?, broker_ticket=?, updated_utc=? WHERE client_id=?",
                      (res.filled_lots, res.price, res.ticket, _now(), cid))
        spread = (self.broker.ask - self.broker.bid) if getattr(self.broker, "ask", None) is not None else None
        self.db.insert("trade_journal", kind="opened", ref=cid, ts_utc=str(now), strategy=p["strategy"], regime=regime,
                       plan_json=p, outcome_json={"fill": res.price, "lots": res.filled_lots, "status": res.status,
                                                  "planned_entry": p["entry"],
                                                  "slippage": round((res.price - p["entry"]) * p["side"], 2),
                                                  "spread": None if spread is None else round(spread, 2),
                                                  "entry_reason": dec.get("why") or (dec.get("evidence") or {}).get("13_why"),
                                                  "exec_model": EXEC_MODEL},
                       added_utc=_now())
        self.notify("opened", {"client_id": cid, "strategy": p["strategy"], "side": p["side"], "fill": res.price,
                               "stop": p["stop"], "target": p["target"], "expire": p.get("expire"), "lots": res.filled_lots})
        if not self.risk.check_fill(p["entry"], res.price, p["side"], now):
            self.broker.close(res.ticket, reason="slippage_guard")
            self.do_reconcile()
            return {"ok": False, "status": "closed_bad_fill", "price": res.price}
        return {"ok": True, "status": res.status, "price": res.price, "lots": res.filled_lots, "ticket": res.ticket}

    # ------------------------------------------------------------ feedback
    def closed_trades(self) -> pd.DataFrame:
        rows = self.db.query("SELECT ts_utc, strategy, regime, outcome_json FROM trade_journal WHERE kind='closed' "
                             "ORDER BY id")
        return pd.DataFrame([{"regime": r["regime"], **json.loads(r["outcome_json"]), "strategy": r["strategy"],
                              "ts_utc": r["ts_utc"]}
                             for r in rows])

    def update_health(self, baselines: dict) -> dict:
        if self.health is None:
            return {}
        t = self.closed_trades()
        out = {}
        for name, g in (t.groupby("strategy") if len(t) else []):
            if name in baselines:
                out[name] = self.health.update(name, g.r.to_numpy(), baselines[name], cells=g.regime.fillna("?").to_numpy())
        return out

    # ------------------------------------------------------------ health (2026-12-07 hardening; deterministic only)
    def baselines(self) -> dict:
        """Backtest baseline per strategy from the regime-lab trade file, TRAIN + VALIDATION only (never OOS):
        expectancy R, std R and max drawdown R. These are the numbers the HealthAgent compares realised R with."""
        if getattr(self, "_baselines", None) is not None:
            return self._baselines
        out, lab = {}, Path(self.s.root) / "data" / "processed" / "regime_lab"
        oos = pd.Timestamp(self.s.splits["oos"][0], tz="UTC")
        for f in sorted(lab.glob("trades_*.parquet")):
            try:
                t = pd.read_parquet(f, columns=["entry_utc", "r"])
            except Exception:                                         # noqa: BLE001 - a bad file is skipped
                continue
            r = t[pd.to_datetime(t.entry_utc, utc=True) < oos].r.to_numpy(dtype=float)
            if len(r) < 2:
                continue
            fam, tf = f.stem[len("trades_"):].rsplit("_", 1)
            eq = np.r_[0.0, np.cumsum(r)]
            out[f"{fam} {tf}"] = {"exp_r": float(r.mean()), "std_r": float(r.std(ddof=1)),
                                  "max_dd_r": float((np.maximum.accumulate(eq) - eq).max()), "n": int(len(r))}
        self._baselines = out
        return out

    def data_freshness(self, now, last_bar) -> dict:
        """Stale = more than 3 h of normal market time without a new M1 bar (weekends do not count)."""
        if last_bar is None:
            return {"ok": False, "reason": "no M1 bar yet"}
        last_bar, now = pd.Timestamp(last_bar), pd.Timestamp(now)
        stale = _market_gap(last_bar + pd.Timedelta(minutes=1), now)
        return {"ok": not stale, "last_m1": str(last_bar), "age_min": round((now - last_bar).total_seconds() / 60, 1)}

    def execution_health(self, now) -> dict:
        """Failed orders, slippage breaches and reconcile mismatches in the last 24 h."""
        since = pd.Timestamp(now) - pd.Timedelta(hours=24)
        cnt = {"order_failed": 0, "slippage_breach": 0, "reconcile_mismatch": 0}
        for r in self.db.query("SELECT rule, ts_utc FROM risk_events WHERE rule IN "
                               "('order_failed', 'slippage_breach', 'reconcile_mismatch') ORDER BY id DESC LIMIT 2000"):
            try:
                ts = pd.Timestamp(r["ts_utc"])
                ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts
            except (ValueError, TypeError):
                continue
            if ts >= since:
                cnt[r["rule"]] += 1
        cnt["ok"] = cnt["order_failed"] < 3 and cnt["slippage_breach"] < 3
        return cnt

    def health_check(self, now, last_bar=None) -> dict:
        """Strategy health (HealthAgent rules Q1-Q4 / W1 - the ONLY path to quarantine), data freshness and
        execution health. An alert is written (risk_events health_alert + agent log) only when the set of problems
        CHANGES, so a persistent problem is reported once, not every cycle. Nothing here trades or changes a limit."""
        st = self._load()
        n_closed = self.db.query("SELECT COUNT(*) n FROM trade_journal WHERE kind='closed'")[0]["n"]
        if n_closed != st.get("health_closed_n"):                     # re-evaluate only when a trade closed
            states = {k: v.get("state") for k, v in self.update_health(self.baselines()).items()}
            self.update_state(health_closed_n=n_closed, health_states=states)
        else:
            states = st.get("health_states") or {}
        out = {"strategies": states, "data": self.data_freshness(now, last_bar), "execution": self.execution_health(now)}
        alerts = sorted([f"strategy {k} {v}" for k, v in states.items() if v != "ACTIVE"]
                        + ([] if out["data"]["ok"] else [f"data stale ({out['data'].get('age_min')} min)"])
                        + ([] if out["execution"]["ok"] else
                           [f"execution: {out['execution']['order_failed']} failed orders / "
                            f"{out['execution']['slippage_breach']} slippage breaches in 24 h"]))
        if alerts != st.get("health_alerts", []):
            if alerts:
                self.risk._event("health_alert", "WARNING", {"alerts": alerts}, now)
                self.notify("health_alert", {"alerts": alerts}, "WARNING")
                self.db.log(self.name, "health alert: " + "; ".join(alerts), "WARNING")
            else:
                self.db.log(self.name, "health alerts cleared")
                self.notify("health_cleared", {"previous": st.get("health_alerts", [])}, "INFO")   # RESEARCH 12-10
        self.update_state(health_alerts=alerts, health_utc=_now(),
                          health={"data": out["data"], "execution": out["execution"], "strategies": states})
        out["alerts"] = alerts
        return out

    def daily_review(self, now) -> dict:
        """Self-review once per UTC day (recorded in the journal as kind='review')."""
        day = str(pd.Timestamp(now).date())
        if self._load().get("last_review_day") == day:
            return {}
        rep = self.review(record=True)
        self.update_state(last_review_day=day)
        return rep

    @staticmethod
    def _stats(t: pd.DataFrame) -> dict:
        r = t.r.to_numpy(dtype=float)
        eq = np.r_[0.0, np.cumsum(r)]
        gain, loss = r[r > 0].sum(), -r[r < 0].sum()
        return {"trades": int(len(r)), "win_rate": round(float((r > 0).mean()), 3), "exp_r": round(float(r.mean()), 3),
                "profit_factor": round(float(gain / loss), 3) if loss > 0 else None,
                "max_dd_r": round(float((np.maximum.accumulate(eq) - eq).max()), 2),
                "sum_r": round(float(r.sum()), 2), "pnl_usd": round(float(t.pnl_usd.sum()), 2),
                "avg_holding_h": round(float(pd.to_numeric(t.get("holding_h"), errors="coerce").mean()), 1)
                if "holding_h" in t and t.holding_h.notna().any() else None,
                "exits": {k: int(v) for k, v in t.reason.value_counts().items()}}

    def evidence_stats(self, t: pd.DataFrame = None) -> dict:
        """PAPER evidence = closed trades executed with the backtest-parity fill model (EXEC_MODEL) only; trades
        opened before it (e.g. xr-paper-7) are reported separately and never mixed in. Statistics only - a small
        sample proves nothing (no profitability claim before the proof pipeline says so)."""
        t = self.closed_trades() if t is None else t
        if not len(t):
            return {"valid_trades": 0, "note": "no closed paper trades yet"}
        ok = t[t.get("evidence_valid", pd.Series(False, index=t.index)).fillna(False).astype(bool)]
        out = {"valid_trades": int(len(ok)), "excluded_pre_parity": int(len(t) - len(ok))}
        if len(ok):
            out["all"] = self._stats(ok)
            out["by_strategy"] = {k: self._stats(g) for k, g in ok.groupby("strategy")}
        out["note"] = (f"{len(ok)} valid trades - far too few for any conclusion (proof pipeline needs >= 100)"
                       if len(ok) < 100 else "sample large enough to SUBMIT to the proof pipeline - not a proof")
        return out

    def review(self, record: bool = True) -> dict:
        """Self-evaluation. Brier score of the confidence (predicted win probability) vs the actual outcome."""
        t = self.closed_trades()
        missed = self.db.query("SELECT COUNT(*) n FROM trade_journal WHERE kind='missed'")[0]["n"]
        viol = self.db.query("SELECT COUNT(*) n FROM risk_events WHERE severity = 'CRITICAL'")[0]["n"]
        rep = {"closed": int(len(t)), "missed_signals": int(missed), "critical_risk_events": int(viol)}
        if len(t):
            rep.update({"win_rate": round(float(t.win.mean()), 3), "exp_r": round(float(t.r.mean()), 3),
                        "pnl_usd": round(float(t.pnl_usd.sum()), 2)})
            c = t.dropna(subset=["confidence"]) if "confidence" in t else t.iloc[:0]
            if len(c):
                rep["brier"] = round(float(((c.confidence - c.win) ** 2).mean()), 4)
                rep["brier_baseline_0.5"] = 0.25
                rep["mean_confidence"] = round(float(c.confidence.mean()), 3)
        rep["evidence"] = self.evidence_stats(t)
        rep["rule_change_allowed"] = len(t) >= self.min_review
        rep["note"] = ("enough trades to PROPOSE rule changes (must still pass validation / proof)" if
                       rep["rule_change_allowed"] else f"fewer than {self.min_review} closed trades - no rule changes")
        if record:
            self.db.insert("trade_journal", kind="review", ref=None, ts_utc=_now(), strategy=None, regime=None,
                           plan_json=None, outcome_json=rep, review_json=None, added_utc=_now())
        return rep


WEEKEND_GAP = pd.Timedelta(hours=3)


def _market_gap(a: pd.Timestamp, b: pd.Timestamp) -> bool:
    """True if [a, b] holds more than 3 h of normal market time (weekend Fri 21:00 - Sun 22:00 UTC excluded)."""
    t, open_min = a, 0
    step = pd.Timedelta(minutes=15)
    while t < b and open_min <= 180:
        wd, h = t.weekday(), t.hour
        closed = (wd == 4 and h >= 21) or wd == 5 or (wd == 6 and h < 22)
        open_min += 0 if closed else 15
        t += step
    return open_min > 180


def paper_broker(settings, spec):
    """THE paper broker (one place): backtest base-Costs conventions + the verified broker swap / commission."""
    from xr.broker import SimBroker
    c, cr = settings["costs"], settings["costs_realistic"]
    return SimBroker(spec, balance=float((settings.raw.get("trader") or {}).get("paper_balance", 500.0)),
                     swap_long=cr["swap_long_usd_per_lot"], swap_short=cr["swap_short_usd_per_lot"],
                     slip_max=c["slippage_entry"] * 2, commission_per_lot=float(c.get("commission_per_lot", 0.0)),
                     slip_fixed=c["slippage_entry"], slippage_stop=c["slippage_stop"],
                     ambiguity="conservative", triple_swap_weekday=int(cr.get("triple_swap_weekday", 2)))


def build_paper(settings, db):
    from agents.decision_engine import DecisionEngine
    from agents.health_agent import HealthAgent
    from xr.broker import SimBroker, load_spec
    from xr.data.store import Store
    from xr.risk import RiskEngine

    spec = load_spec(settings.root / "data" / "context" / "broker_spec.json")
    store = Store(settings.path("historical"))
    risk = RiskEngine(settings, spec, db, mode="paper")
    health = HealthAgent(settings, db)
    broker = paper_broker(settings, spec)
    trader = TraderAgent(settings, db, store, DecisionEngine(settings, db, store, risk, health), risk, broker, health)
    return trader, spec, store


def replay(trader, spec, m1: pd.DataFrame, spread_floor: float) -> int:
    """Feed completed M1 bars to the paper broker. SimBroker.bar() applies the validated backtest conventions
    (SL / TP levels, gaps, spread, stop slippage, SL-first ambiguity); then the R1 expiry check runs."""
    n = 0
    for b in m1.itertuples():
        spread = max(float(b.spread) * spec["point"], spread_floor)
        if hasattr(trader.broker, "bar"):                              # backtest-parity SL / TP fills (2026-12-07)
            trader.broker.bar(b.time, float(b.open), float(b.high), float(b.low), float(b.close), spread)
        else:                                                          # legacy quote path (other brokers)
            short_open = any(p.side == -1 for p in trader.broker.positions())
            t = b.time + pd.Timedelta(minutes=1)
            for px in ((b.high, b.low) if short_open else (b.low, b.high)) + (b.close,):
                trader.broker.quote(t, float(px), spread)
        if hasattr(trader, "expire_due") and trader.broker.positions():
            trader.expire_due(b.time)                                  # R1: after SL / TP of this bar
        n += 1
    return n


def link_backoff(fails: int) -> int:
    """Operator 2026-12-13 (MT5 update storm: ~115 UAC prompts in 2 h): every failed MT5 connect may relaunch the
    terminal, and a terminal waiting for an update asks for admin rights each time. After consecutive MT5 link failures
    the wait grows 1, 2, 4, 8 cycles (max 8 min: below the Doctor's 10-min heartbeat limit); the first success
    returns to every cycle."""
    return 1 if fails <= 0 else min(2 ** (fails - 1), 8)


def run_paper(settings, db, cycles: int = None, sleep_s: int = 60, feed=None) -> dict:
    """CONTINUOUS PAPER trader (Windows logon task XAU_AI_PaperTrader). Never sends a broker order.

    start    single-instance lock; restore the paper broker + state from the database; replay every M1 bar missed
             while down (positions get their real SL / TP); a gap with no data while a position was open ->
             entries blocked until the operator resolves it
    loop     every minute: read-only bar feed -> replay new M1 bars -> at each NEW M15 close one decision cycle
             (the processed M15 bar is saved, so a restart never decides twice on the same bar) -> heartbeat
    controls control/PAPER_PAUSE (no new entries), control/PAPER_STOP (exit), control/EMERGENCY_STOP (flatten + block)
    errors   every exception is logged with its traceback and the loop continues; 20 errors in a row -> exit and the
             Doctor restarts the task"""
    import logging
    import msvcrt
    import os
    import time
    import traceback

    from xr.data import mt5_feed

    feed = feed or mt5_feed.update
    logs = settings.path("logs")
    logs.mkdir(parents=True, exist_ok=True)
    log = logging.getLogger("papertrade")
    target = str((logs / "papertrade.log").resolve())
    for h in list(log.handlers):                                       # one handler, pointing at this project's log
        if getattr(h, "baseFilename", None) != target:
            log.removeHandler(h)
            h.close()
    if not log.handlers:
        h = logging.FileHandler(target, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        log.addHandler(h)
        log.setLevel(logging.INFO)
    lock = open(logs / "papertrade.lock", "a+")
    try:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        lock.close()
        return {"error": "another paper trader is already running (lock held)"}
    trader, spec, store = build_paper(settings, db)
    from agents.shadow_forward import ShadowForward
    shadow = ShadowForward(settings, store, db)          # operator 2026-12-14: PAPER SHADOW forward test (log only)
    c = settings["costs"]
    out = {"cycles": 0, "decisions": [], "errors": 0}
    started = False          # 2026-12-10 D1: nothing is saved unless this process really restored the broker
    try:
        if trader.control_flags()["stopped"]:
            log.info("PAPER_STOP present - not starting (broker snapshot left untouched)")
            return {**out, "stopped": True}
        restored = trader.restore_broker()
        started = True
        st = trader._load()
        last_m1 = pd.Timestamp(st["last_m1"]) if st.get("last_m1") else None
        last_m15 = st.get("last_m15")
        log.info(f"start pid {os.getpid()} restored={restored} last_m1={last_m1} open={len(trader.broker.positions())}")
        unclean = st.get("status") == "running"            # RESEARCH 12-10: previous run never reached 'stopped'
        trader.notify("trader_started", {"pid": os.getpid(), "restored": restored, "open": len(trader.broker.positions()),
                                         "previous_exit": "UNCLEAN (crash / kill)" if unclean else "clean"},
                      "WARNING" if unclean else "INFO")
        feed_bad, stop_why = False, "loop end"
        link_fails = 0                       # operator 2026-12-13: MT5 link backoff
        db.log(trader.name, f"paper trader started (restored={restored}, open={len(trader.broker.positions())})")
        trader.update_state(pid=os.getpid(), started_utc=_now(), status="running")
        n, errors_in_row, first = 0, 0, True
        while cycles is None or n < cycles:
            try:
                flags = trader.control_flags()
                if flags["stopped"]:
                    log.info("PAPER_STOP - exiting")
                    stop_why = "PAPER_STOP"
                    break
                now = pd.Timestamp.now(tz="UTC")
                need = 500 if last_m1 is None else int(min(20000, max(500, (now - last_m1).total_seconds() / 60 + 60)))
                upd = feed(store, ["M1", "M15", "H1", "H4", "D1"], bars=need)
                if "error" in upd:
                    trader.update_state(heartbeat_utc=_now(), feed="error: " + str(upd["error"])[:120])
                    if not feed_bad:
                        trader.notify("feed_error", {"error": str(upd["error"])[:200]}, "ERROR")
                        feed_bad = True
                else:
                    if feed_bad:
                        trader.notify("feed_recovered", {}, "INFO")
                        feed_bad = False
                    m1 = store.read("M1", (last_m1 - pd.Timedelta(minutes=1)) if last_m1 is not None
                                    else now - pd.Timedelta(hours=6))
                    new = m1 if last_m1 is None else m1[m1.time > last_m1]
                    if first and last_m1 is not None and trader.broker.positions() and len(new) and \
                            _market_gap(last_m1, new.time.iat[0]):
                        trader.update_state(gap_uncertain=f"{last_m1} -> {new.time.iat[0]}")
                        log.warning(f"price gap with an open position {last_m1} -> {new.time.iat[0]}: entries blocked")
                    first = False
                    if len(new):
                        replay(trader, spec, new, c["spread_floor"])
                        last_m1 = new.time.iat[-1]
                        trader.persist()
                    rb = trader.rebase_if_requested(now)
                    if rb.get("rebased"):
                        log.info(f"PAPER REBASE {json.dumps(rb, default=str)} - exiting for a clean restart (new settings)")
                        trader.update_state(last_m1=str(last_m1) if last_m1 is not None else None, last_m15=last_m15)
                        stop_why = "paper rebase"
                        break
                    m15 = str(last_m1.floor("15min")) if last_m1 is not None else None
                    if m15 and m15 != last_m15:
                        trader.report_old_signals(now, last_m15)                  # operator 2026-12-13: info only
                        res = trader.cycle(now, price=float(m1.close.iat[-1]),
                                           spread=max(float(m1.spread.iat[-1]) * spec["point"], c["spread_floor"]))
                        last_m15 = m15
                        hc = trader.health_check(now, last_m1)
                        trader.risk_watch(now)
                        rv = trader.daily_review(now)
                        rec = {"ts": str(now), "bar": m15, "action": res["decision"]["action"],
                               "wait": (res["decision"].get("wait") or [])[:3], "exec": res.get("execution"),
                               "alerts": hc["alerts"], **({"review": rv} if rv else {})}
                        out["decisions"].append(rec)
                        log.info(json.dumps(rec, default=str))
                        sh = shadow.maybe_update(now)          # operator 2026-12-14: log-only shadow, new H4 bar only
                        if "skipped" not in sh:
                            log.info("shadow " + json.dumps(sh, default=str)[:600])
                    trader.update_state(last_m1=str(last_m1) if last_m1 is not None else None, last_m15=last_m15,
                                        heartbeat_utc=_now(), feed="ok", account=trader.broker.account())
                if errors_in_row >= 3:
                    trader.notify("cycle_errors_cleared", {"after": errors_in_row}, "INFO")
                errors_in_row = 0
            except Exception as e:                                   # noqa: BLE001 - crash recovery: log, continue
                errors_in_row += 1
                out["errors"] += 1
                log.error(f"cycle error {type(e).__name__}: {e}\n{traceback.format_exc()}")
                db.log(trader.name, f"paper cycle error {type(e).__name__}: {e}", "ERROR")
                if errors_in_row == 3:                                # RESEARCH 12-10: one alert per error streak
                    trader.notify("cycle_errors", {"in_row": 3, "last": f"{type(e).__name__}: {str(e)[:150]}"}, "ERROR")
                if errors_in_row >= 20:
                    log.error("20 errors in a row - exiting for a clean restart by the Doctor")
                    stop_why = "20 errors in a row"
                    break
            n += 1
            out["cycles"] = n
            if cycles is None or n < cycles:
                link_fails = link_fails + 1 if feed_bad else 0
                time.sleep(sleep_s * link_backoff(link_fails))
    finally:
        # 2026-12-10 D1 (production incident): an aborted start (PAPER_STOP present) used to persist the EMPTY,
        # never-restored broker over the real snapshot, wiping open positions. Persist only after a real start.
        if started:
            trader.update_state(status="stopped", stopped_utc=_now())
            trader.persist()
            log.info("paper trader stopped")
            trader.notify("trader_stopped", {"why": locals().get("stop_why", "loop end")},
                          "ERROR" if locals().get("stop_why") == "20 errors in a row" else "INFO")
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        finally:
            lock.close()
    return {**out, "account": trader.broker.account(), "decisions": out["decisions"][-5:],
            "review": trader.review(record=False)}


# =====================================================================================================================
# 2026-12-10 operator (explicit): DEMO trading on the verified MT5 DEMO account (demo_login, pinned MT5_Lab terminal)
# =====================================================================================================================
def build_demo(settings, db, mt5=None):
    """DEMO trader: the deterministic [risk] profile (never evidence mode), the DemoBroker guards on every request,
    sizing on the virtual [trader] risk_capital_usd. The risk engine never sizes above the adapter's own lot cap
    (spec volume_max lowered to it - can only REDUCE risk)."""
    from agents.decision_engine import DecisionEngine
    from agents.health_agent import HealthAgent
    from execution.demo_broker import DemoBroker
    from xr.broker import load_spec
    from xr.data.store import Store
    from xr.risk import RiskEngine

    spec = load_spec(settings.root / "data" / "context" / "broker_spec.json")
    broker = DemoBroker(settings, spec, mt5=mt5)
    rspec = dict(spec, volume_max=min(float(spec["volume_max"]), broker.max_lots))
    store = Store(settings.path("historical"))
    risk = RiskEngine(settings, rspec, db, mode="demo")
    health = HealthAgent(settings, db)
    trader = TraderAgent(settings, db, store, DecisionEngine(settings, db, store, risk, health), risk, broker, health,
                         mode="demo")
    return trader, rspec, store


def run_demo(settings, db, cycles: int = None, sleep_s: int = 60, feed=None, mt5=None) -> dict:
    """CONTINUOUS DEMO trader (Windows logon task XAU_AI_DemoTrader). Orders go ONLY through execution/demo_broker
    (LIVE false + demo_orders_enabled + approved login + trade_mode DEMO + pinned terminal, re-checked every request).

    loop     every minute: read-only bar feed -> re-attach + verify the DEMO account (fail closed: no guard, no
             trading, one CRITICAL alert) -> max_hold expiry at market -> at each NEW M15 close one decision cycle
             (reconcile with MT5 first; SL / TP live at the broker; closes journaled from the MT5 deal history)
    controls control/DEMO_PAUSE (no new entries), control/DEMO_STOP (exit), control/EMERGENCY_STOP (flatten + block)
    errors   logged with traceback, loop continues; 20 in a row -> exit (the Doctor restarts the task)"""
    import logging
    import msvcrt
    import os
    import time
    import traceback

    from execution.demo_broker import DemoGuardError

    # 2026-12-10 incident (WinError 32): two processes writing the same parquet store collide. The DEMO trader NEVER
    # writes the store - it reads the bars the paper trader's feed writes every minute. Stale bars -> the decision
    # engine's C8 bar-age rule makes it WAIT (fail closed); the age is reported in the state + Doctor.
    feed = feed or (lambda store, tfs, bars=0: {"shared": "paper trader feed (read-only here)"})
    logs = settings.path("logs")
    logs.mkdir(parents=True, exist_ok=True)
    log = logging.getLogger("demotrade")
    target = str((logs / "demotrade.log").resolve())
    for h in list(log.handlers):
        if getattr(h, "baseFilename", None) != target:
            log.removeHandler(h)
            h.close()
    if not log.handlers:
        h = logging.FileHandler(target, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        log.addHandler(h)
        log.setLevel(logging.INFO)
    lock = open(logs / "demotrade.lock", "a+")
    try:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        lock.close()
        return {"error": "another DEMO trader is already running (lock held)"}
    trader, spec, store = build_demo(settings, db, mt5)
    broker = trader.broker
    c = settings["costs"]
    out = {"cycles": 0, "decisions": [], "errors": 0}
    started, stop_why = False, "loop end"
    try:
        if trader.control_flags()["stopped"]:
            log.info("DEMO_STOP present - not starting")
            return {**out, "stopped": True}
        if not broker.enabled:
            log.info("[execution] demo_orders_enabled = false - DEMO trader not started")
            return {**out, "error": "demo_orders_enabled is false"}
        started = True
        st = trader._load()
        last_m15 = st.get("last_m15")
        unclean = st.get("status") == "running"
        log.info(f"start pid {os.getpid()} last_m15={last_m15}")
        trader.notify("trader_started", {"pid": os.getpid(), "account": broker.login,
                                         "strategies": (settings.raw.get("execution") or {}).get("demo_strategies"),
                                         "previous_exit": "UNCLEAN (crash / kill)" if unclean else "clean"},
                      "WARNING" if unclean else "INFO")
        db.log(trader.name, "DEMO trader started")
        trader.update_state(pid=os.getpid(), started_utc=_now(), status="running")
        n, errors_in_row, feed_bad, guard_bad = 0, 0, False, False
        link_fails = 0                       # operator 2026-12-13: MT5 link backoff (no relaunch storm / UAC prompts)
        while cycles is None or n < cycles:
            try:
                if trader.control_flags()["stopped"]:
                    log.info("DEMO_STOP - exiting")
                    stop_why = "DEMO_STOP"
                    break
                now = pd.Timestamp.now(tz="UTC")
                upd = feed(store, ["M1", "M15", "H1", "H4", "D1"], bars=500)      # closes the MT5 link at the end
                if "error" in upd:
                    trader.update_state(heartbeat_utc=_now(), feed="error: " + str(upd["error"])[:120])
                    if not feed_bad:
                        trader.notify("feed_error", {"error": str(upd["error"])[:200]}, "ERROR")
                        feed_bad = True
                else:
                    if feed_bad:
                        trader.notify("feed_recovered", {}, "INFO")
                        feed_bad = False
                    try:
                        info = broker.reconnect()                                   # every guard, every minute
                    except DemoGuardError as e:
                        info = None
                        trader.reconciled = False
                        trader.update_state(heartbeat_utc=_now(), feed="ok", guard="REFUSED: " + str(e)[:150])
                        if not guard_bad:
                            log.error(f"DEMO guard refused: {e}")
                            trader.notify("demo_guard_refused", {"reason": str(e)[:200]}, "CRITICAL")
                            guard_bad = True
                    if info is not None:
                        if guard_bad:
                            trader.notify("demo_guard_ok", {"login": info["login"]}, "INFO")
                            guard_bad = False
                        if trader.broker.positions():
                            trader.expire_due(now)                                  # R1 max_hold at market
                        m1 = store.read("M1", now - pd.Timedelta(hours=6))
                        last_m1 = m1.time.iat[-1] if len(m1) else None
                        m15 = str(last_m1.floor("15min")) if last_m1 is not None else None
                        if m15 and m15 != last_m15:
                            trader.report_old_signals(now, last_m15)              # operator 2026-12-13: info only
                            q = broker.quote()
                            res = trader.cycle(now, price=(q["bid"] + q["ask"]) / 2,
                                               spread=max(q["ask"] - q["bid"], c["spread_floor"]))
                            last_m15 = m15
                            hc = trader.health_check(now, last_m1)
                            trader.risk_watch(now)
                            rec = {"ts": str(now), "bar": m15, "action": res["decision"]["action"],
                                   "wait": (res["decision"].get("wait") or [])[:3], "exec": res.get("execution"),
                                   "reconcile_ok": (res.get("reconcile") or {}).get("ok"), "alerts": hc["alerts"]}
                            out["decisions"].append(rec)
                            log.info(json.dumps(rec, default=str))
                        acc = broker.account()
                        age = (now - last_m1).total_seconds() / 60 if last_m1 is not None else None
                        trader.update_state(last_m15=last_m15, heartbeat_utc=_now(), guard="ok",
                                            feed=f"shared, last M1 {age:.0f} min old" if age is not None else "no bars",
                                            account=acc, virtual=trader.virtual_account(acc, trader._load()))
                if errors_in_row >= 3:
                    trader.notify("cycle_errors_cleared", {"after": errors_in_row}, "INFO")
                errors_in_row = 0
            except Exception as e:                                   # noqa: BLE001 - crash recovery: log, continue
                errors_in_row += 1
                out["errors"] += 1
                log.error(f"cycle error {type(e).__name__}: {e}\n{traceback.format_exc()}")
                db.log(trader.name, f"demo cycle error {type(e).__name__}: {e}", "ERROR")
                if errors_in_row == 3:
                    trader.notify("cycle_errors", {"in_row": 3, "last": f"{type(e).__name__}: {str(e)[:150]}"}, "ERROR")
                if errors_in_row >= 20:
                    log.error("20 errors in a row - exiting for a clean restart by the Doctor")
                    stop_why = "20 errors in a row"
                    break
            n += 1
            out["cycles"] = n
            link_fails = link_fails + 1 if (feed_bad or guard_bad) else 0
            if cycles is None or n < cycles:
                time.sleep(sleep_s * link_backoff(link_fails))
    finally:
        if started:
            trader.update_state(status="stopped", stopped_utc=_now())
            log.info("DEMO trader stopped")
            trader.notify("trader_stopped", {"why": stop_why}, "ERROR" if stop_why == "20 errors in a row" else "INFO")
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        finally:
            lock.close()
    return {**out, "decisions": out["decisions"][-5:]}
