"""AGENT 16 - Decision engine (Step 9, 2026-12-07): thinks through BUY / SELL / WAIT like a disciplined trader and
writes an auditable decision record. Deterministic Python - no LLM is needed or allowed to decide.

Inputs, all AS OF `now` (closed bars only - an as-of store wrapper hides later bars, so historical replays cannot
peek): D1 / H4 / H1 / M15 bars, the unified regime (xr/regime), playbook levels / plans (agents/playbook),
price-action events (xr/price_action), economic events + data freshness (xr/data/context), live signals of the
ELIGIBLE strategies (proven by agent 14, not quarantined by agent 17), historical win rate of the strategy in the
current regime (confidence calibration), and the deterministic risk engine (xr/risk) as the final gate.

Conflict rules (any one -> WAIT; all reasons are recorded):
  C1 news / abnormal market window            C6 setup against a strong higher-timeframe trend without an MSS
  C2 choppy regime                            C7 risk / reward below min_rr
  C3 no eligible strategy signal              C8 context data stale or market data old
  C4 opposite signals at the same time        C9 discipline: max trades per day, cool-down after a loss,
  C5 duplicate signals -> ONE trade only         no re-entry in the same direction right after a stop (revenge),
     (confidence uses the agreement)             no chasing: price must be within chase_atr of the planned entry
  C10 risk engine rejection (final authority)
The 13 questions of the operator's checklist are answered in `evidence` for every decision (trade or WAIT)."""

import json

import numpy as np
import pandas as pd

from agents import playbook
from strategies import library
from xr import price_action, regime
from xr.data.context import all_events, freshness, intermarket_asof
from xr.db import now as now_utc

TF_MIN = {"M15": 15, "H1": 60, "H4": 240, "D1": 1440}
DEFAULTS = {"min_rr": 1.5, "max_trades_per_day": 2, "cooldown_minutes_after_loss": 120, "revenge_block_minutes": 240,
            "chase_atr": 0.3, "news_block_minutes": 60, "allow_unproven_in_paper": True, "max_bar_age_minutes": 300,
            "min_h4_bars": 250, "min_h1_bars": 300,
            "signal_max_age_minutes": 20,
            "d1_trend_gate": False}  # 2026-12-11 operator approved research result (esp_indicators, prereg cc8fefd8)   # 2026-12-07: a signal is tradable only in the first M15 cycle after its bar
                                            # closed (the backtest enters AT the close); later -> stale, not chased


def invalid_bars(frames: dict, price=None, tail: int = 300) -> list:
    """Data validation before any decision: the recent bars must be finite, positive, OHLC-consistent and in time
    order; an explicit decision price must be finite, positive and near the last H1 close (< 10 x H1 range)."""
    out = []
    for tf, df in frames.items():
        if df is None or not len(df):
            continue
        x = df.tail(tail)
        px = x[["open", "high", "low", "close"]].to_numpy(dtype=float)
        if not np.isfinite(px).all() or (px <= 0).any():
            out.append(f"{tf} has NaN / non-positive prices")
        elif ((x.high < x[["open", "close", "low"]].max(axis=1) - 1e-9) |
              (x.low > x[["open", "close", "high"]].min(axis=1) + 1e-9)).any():
            out.append(f"{tf} has OHLC-inconsistent bars")
        if not x.time.is_monotonic_increasing or x.time.duplicated().any():
            out.append(f"{tf} bars out of order / duplicated")
    if price is not None:
        h1 = frames.get("H1")
        if not np.isfinite(price) or price <= 0:
            out.append(f"decision price {price!r} invalid")
        elif h1 is not None and len(h1):
            rng = float((h1.high - h1.low).tail(14).mean())
            if rng > 0 and abs(price - float(h1.close.iat[-1])) > 10 * rng:
                out.append(f"decision price {price} far from the last H1 close {float(h1.close.iat[-1])}")
    return out


class AsOfStore:
    """Store view that never returns bars that had not CLOSED at `now`."""

    def __init__(self, store, now):
        self.store, self.now = store, pd.Timestamp(now)

    def read(self, tf, start=None, end=None):
        df = self.store.read(tf, start, self.now + pd.Timedelta(days=1))
        if df.empty:
            return df.reset_index(drop=True)
        return df[df.time + pd.Timedelta(minutes=TF_MIN.get(tf, 1)) <= self.now].reset_index(drop=True)


class DecisionEngine:
    name = "decision_engine"

    def __init__(self, settings, db, store, risk_engine, health=None):
        self.s, self.db, self.store, self.risk = settings, db, store, risk_engine
        self.health = health
        self.cfg = {**DEFAULTS, **(settings.raw.get("discipline") or {})}
        self.ctx = settings.root / "data" / "context"

    @staticmethod
    def d1_gate(d1: pd.DataFrame, side: int):
        """C11 (2026-12-11, research esp_indicators + account prereg cc8fefd8): no entry AGAINST the D1 trend, defined
        exactly as in the study: last CLOSED D1 close vs EMA50 (span 50, adjust=False). Equal counts as against.
        Not enough D1 bars -> fail closed. Returns a WAIT reason or None."""
        from xr.indicators import ema
        if d1 is None or len(d1) < 60:
            return "C11 D1 trend unknown (fewer than 60 closed D1 bars) - no entry"
        e = ema(d1.close, 50).iat[-1]
        if not np.isfinite(e):
            return "C11 D1 trend unknown (EMA50 not available) - no entry"
        if (float(d1.close.iat[-1]) - float(e)) * side <= 0:
            return "C11 against the D1 trend (D1 close vs EMA50) - no entry"
        return None

    # ------------------------------------------------ strategy universe
    def eligible(self, mode: str) -> list:
        k = self.s.root / "knowledge"
        proven = json.loads((k / "edge_proof.json").read_text(encoding="utf-8")).get("proven", []) \
            if (k / "edge_proof.json").exists() else []
        cands = []
        # 2026-12-10 operator (explicit): DEMO-only allowlist [execution] demo_strategies. On the verified MT5 DEMO
        # account ONLY the listed strategies may trade (UNPROVEN allowed there, labelled DEMO_ALLOWLIST - never
        # "PROVEN"). PAPER is unchanged (allow_unproven_in_paper); live trading does not exist.
        demo_allow = set((self.s.raw.get("execution") or {}).get("demo_strategies") or []) if mode == "demo" else None
        from agents.regime_lab import RegimeLab
        for c in RegimeLab(self.s, self.db).candidates():
            name = f"{c['family']} {c['tf']}"
            status = "PROVEN" if name in proven else "UNPROVEN"
            if demo_allow is not None:
                if name not in demo_allow:
                    continue
                if status == "UNPROVEN":
                    status = "DEMO_ALLOWLIST"
            if status == "UNPROVEN" and not (mode == "paper" and self.cfg["allow_unproven_in_paper"]):
                continue
            if self.health is not None and self.health.state(name) == "QUARANTINED":
                continue
            if name in self.combos(mode):
                continue                     # a combo leg is built below with the study's own (default) params
            cands.append({**c, "name": name, "status": status})
        # 2026-12-14 operator: DEMO combos ([execution] demo_combos) - the leg uses library DEFAULT params, exactly as
        # in the combo study (grand-sweep trade files), and needs the confirming strategy in a same-direction position.
        for name, confirm in self.combos(mode).items():
            fam, tf = name.rsplit(" ", 1)
            if fam not in library.FAMILIES or tf not in TF_MIN:
                continue
            if self.health is not None and self.health.state(name) == "QUARANTINED":
                continue
            cands.append({"family": fam, "tf": tf, "params": dict(library.DEFAULTS.get(fam, library.COMMON)),
                          "name": name, "status": "DEMO_ALLOWLIST", "confirm": confirm})
        return cands

    def combos(self, mode: str) -> dict:
        if mode != "demo":
            return {}
        ex = self.s.raw.get("execution") or {}
        allow = set(ex.get("demo_strategies") or [])
        return {k: v for k, v in (ex.get("demo_combos") or {}).items() if k in allow}

    def confirm_in_position(self, st, confirm: str, side: int, at=None) -> bool:
        """Combo check (2026-12-14): is `confirm` (e.g. 'ema_stack_pullback H4', library DEFAULT params) in a position
        in direction `side` at time `at` (default: now)? Same definition as the study: one of its simulated trades
        (xr.engine.simulate, realistic costs, conservative ambiguity) entered at / before `at` and not yet exited;
        a confirm signal on the very same closed bar counts (the study compares entries with <=). Fail closed."""
        try:
            from xr.engine import Costs, simulate
            fam, tf = confirm.rsplit(" ", 1)
            at = pd.Timestamp(at if at is not None else st.now)
            p = dict(library.DEFAULTS.get(fam, library.COMMON))
            df = st.read(tf, at - pd.Timedelta(days=500 if tf in ("H4", "D1") else 90))
            df = df[df.time + pd.Timedelta(minutes=TF_MIN[tf]) <= at]
            if len(df) < 250:
                return False
            look = pd.Timedelta(minutes=TF_MIN[tf] * (int(p.get("max_hold", 48)) + 2))
            orders = [o for o in library.generate(df, fam, p, tf) if pd.Timestamp(o.time) >= at - look]
            last_close = df.time.iat[-1] + pd.Timedelta(minutes=TF_MIN[tf])
            if any(int(o.direction) == side and pd.Timestamp(o.time) == last_close for o in orders):
                return True                  # confirm signal on the same bar: its entry is at / before ours
            orders = [o for o in orders if pd.Timestamp(o.time) < last_close]
            if not orders:
                return False
            r = self.s.raw.get("costs_realistic") or {}
            costs = Costs(0.15, 0.05, 0.10, 100, 0.0, ambiguity="conservative", delay_bars=int(r.get("delay_bars", 1)),
                          swap_long=r.get("swap_long_usd_per_lot", 0.0), swap_short=r.get("swap_short_usd_per_lot", 0.0),
                          triple_swap_weekday=r.get("triple_swap_weekday", 2))
            m1 = st.read("M1", min(pd.Timestamp(o.time) for o in orders) - pd.Timedelta(hours=1))
            m1 = m1[m1.time < at]
            if m1.empty:
                return False
            last_m1 = m1.time.iat[-1]
            for tr in simulate(orders, m1, costs):
                if int(tr.order.direction) != side or tr.entry_time > at:
                    continue
                still_open = tr.reason == "EXPIRE" and tr.exit_time >= last_m1 and (
                    tr.order.expire is None or pd.Timestamp(tr.order.expire) > at)
                if still_open or tr.exit_time > at:
                    return True
            return False
        except Exception:                    # noqa: BLE001 - unknown -> no confirmation -> no trade
            return False

    def signals(self, st: AsOfStore, cands: list) -> list:
        out = []
        self.blocked = {}
        for c in cands:
            tf = c["tf"]
            df = st.read(tf, st.now - pd.Timedelta(days=500 if tf in ("H4", "D1") else 90))
            if len(df) < 250:
                continue
            mh = c.get("params", {}).get("max_hold")
            if isinstance(mh, bool) or not isinstance(mh, (int, float)) or mh != int(mh) or int(mh) < 1:
                self.blocked[c["name"]] = f"max_hold missing / invalid ({mh!r}) - entries blocked, no value invented"
                continue                     # R1 2026-12-07: never fall back to a default holding time
            p = {**library.DEFAULTS.get(c["family"].split(":")[-1].split("+")[0], library.COMMON), **c["params"]}
            try:
                orders = library.generate(df, c["family"], p, tf)
            except ValueError:
                continue
            last_close = df.time.iat[-1] + pd.Timedelta(minutes=TF_MIN[tf])
            if st.now - last_close > pd.Timedelta(minutes=self.cfg["signal_max_age_minutes"]):
                continue                     # the signal bar closed too long ago: the validated entry is gone
            for o in orders:
                if pd.Timestamp(o.time) == last_close:
                    if c.get("confirm") and not self.confirm_in_position(st, c["confirm"], int(o.direction)):
                        self.blocked[c["name"]] = f"combo: {c['confirm']} not in a same-direction position"
                        continue
                    out.append({"strategy": c["name"], "status": c["status"], "side": o.direction,
                                "stop": round(float(o.stop), 2),
                                "target": None if o.target is None else round(float(o.target), 2),
                                # R1: the backtest's own expiry = signal close + max_hold x TF (xr/engine.simulate)
                                "tf": tf, "max_hold": int(p["max_hold"]), "signal_close": str(last_close),
                                "expire": str(pd.Timestamp(o.expire)) if o.expire is not None else None})
        return out

    def calibrated(self, strategy: str, cell: str) -> dict:
        """Historical win rate of this strategy in this regime cell (train + validation only)."""
        f = self.s.root / "data" / "processed" / "regime_lab" / f"trades_{strategy.replace(' ', '_').replace(':', '_')}.parquet"
        lab = self.s.root / "data" / "processed" / "regime_lab" / "regimes_H4.parquet"
        if not f.exists() or not lab.exists():
            return {"win_rate": None, "n": 0}
        tr = pd.read_parquet(f)
        tr = tr[pd.to_datetime(tr.entry_utc, utc=True) < pd.Timestamp(self.s.splits["oos"][0], tz="UTC")]
        lb = pd.read_parquet(lab)[["avail", "direction", "vol"]].rename(columns={"direction": "regime_dir"})
        tr = tr.assign(entry_utc=pd.to_datetime(tr.entry_utc, utc=True).astype("datetime64[us, UTC]")).sort_values("entry_utc")
        lb = lb.assign(avail=pd.to_datetime(lb.avail, utc=True).astype("datetime64[us, UTC]")).sort_values("avail")
        m = pd.merge_asof(tr, lb, left_on="entry_utc", right_on="avail")
        g = m[(m.regime_dir + "/" + m.vol) == cell]       # 2026-12-07 fix: trade `direction` clashed in the merge
        return {"win_rate": round(float((g.r > 0).mean()), 3) if len(g) else None, "n": int(len(g)),
                "exp_r": round(float(g.r.mean()), 3) if len(g) else None}

    def recent_activity(self, now, mode: str = None) -> dict:
        """2026-12-10: scoped to ONE mode when given (a PAPER loss must not cool down the DEMO trader and vice versa;
        trade refs are xr-<mode>-<decision id>). mode=None keeps the old all-modes behaviour."""
        day = pd.Timestamp(now).normalize()
        if mode is None:
            rows = self.db.query("SELECT ts_utc, kind, outcome_json FROM trade_journal WHERE kind='closed' ORDER BY id "
                                 "DESC LIMIT 20")
            opened = self.db.query("SELECT COUNT(*) n FROM decisions WHERE action IN ('BUY','SELL') AND ts_utc >= ?",
                                   (str(day),))[0]["n"]
        else:
            rows = self.db.query("SELECT ts_utc, kind, outcome_json FROM trade_journal WHERE kind='closed' AND ref LIKE ? "
                                 "ORDER BY id DESC LIMIT 20", (f"xr-{mode}-%",))
            opened = self.db.query("SELECT COUNT(*) n FROM decisions WHERE action IN ('BUY','SELL') AND ts_utc >= ? AND "
                                   "mode = ?", (str(day), mode))[0]["n"]
        last_loss = next((r for r in rows if (json.loads(r["outcome_json"] or "{}").get("r") or 0) < 0), None)
        lo = json.loads(last_loss["outcome_json"]) if last_loss else {}
        return {"trades_today": opened, "last_loss_utc": last_loss["ts_utc"] if last_loss else None,
                "last_loss_side": lo.get("side"), "last_loss_reason": lo.get("reason")}

    # ------------------------------------------------ the decision
    def decide(self, now=None, mode: str = "paper", risk_state=None, price: float = None, spread: float = None,
               record: bool = True) -> dict:
        now = pd.Timestamp(now or pd.Timestamp.now(tz="UTC"))
        st = AsOfStore(self.store, now)
        h4, h1 = st.read("H4", now - pd.Timedelta(days=500)), st.read("H1", now - pd.Timedelta(days=200))
        m15, d1 = st.read("M15", now - pd.Timedelta(days=30)), st.read("D1", now - pd.Timedelta(days=500))
        wait, ev = [], {}
        if len(h4) < self.cfg["min_h4_bars"] or len(h1) < self.cfg["min_h1_bars"]:
            return self._finish(now, mode, "WAIT", ["C8 not enough closed bars"], {}, None, None, record)
        bad = invalid_bars({"H4": h4, "H1": h1, "M15": m15}, price)
        if bad:                                        # 2026-12-07: never decide on broken data (fail closed)
            return self._finish(now, mode, "WAIT", ["C0 invalid market data: " + "; ".join(bad)], {}, None, None, record)
        events = all_events(self.ctx)
        reg = regime.latest(h4, h1, events.time if len(events) else None)
        px = float(price if price is not None else h1.close.iat[-1])
        atr_h1 = float((h1.high - h1.low).tail(14).mean())
        d1_dir = "up" if len(d1) > 60 and d1.close.iat[-1] > d1.close.ewm(span=50).mean().iat[-1] else "down"
        pb = playbook.run(st, now, {})
        pa_h1, pa_m15 = price_action.summary(h1), price_action.summary(m15) if len(m15) > 100 else {}
        near = events[(events.time >= now - pd.Timedelta(hours=2)) & (events.time <= now + pd.Timedelta(hours=24))] \
            if len(events) else events
        fresh = freshness(self.ctx, now)
        cands = self.eligible(mode)
        sigs = self.signals(st, cands)
        ev["1_market_condition"] = reg
        try:                                           # information only; never blocks or changes a decision
            ev["5b_intermarket_info"] = intermarket_asof(self.s.root, now)
        except Exception as e:                         # noqa: BLE001
            ev["5b_intermarket_info"] = {"error": f"{type(e).__name__}: {e}"[:160]}
        ev["2_higher_timeframe"] = {"d1_vs_ema50": d1_dir, "h4_regime": reg.get("direction"),
                                    "playbook_bias": pb.get("1_context", {}).get("bias")}
        ev["3_liquidity"] = {"h1": {k: pa_h1.get(k) for k in ("range_hi", "range_lo", "zone", "eq")},
                             "m15_events": pa_m15.get("recent_events")}
        ev["4_levels"] = {"above": [(z["lo"], z["hi"], z["confluence"]) for z in pb.get("3_4_zones_above", [])[:3]],
                          "below": [(z["lo"], z["hi"], z["confluence"]) for z in pb.get("3_4_zones_below", [])[:3]],
                          "nearest": pa_h1.get("nearest_level"), "touches": pa_h1.get("level_touches")}
        ev["5_events"] = {"next_24h": [(str(t), e) for t, e in zip(near.time, near.event)][:6],
                          "stale_context": [k for k, v in fresh.items() if v["status"] != "ok"]}
        ev["6_matching_strategies"] = {"eligible": [c["name"] + f" ({c['status']})" for c in cands],
                                       "blocked_max_hold": dict(getattr(self, "blocked", {})), "signals_now": sigs}
        buy = [s for s in sigs if s["side"] == 1]
        sell = [s for s in sigs if s["side"] == -1]
        pro_b, pro_s = [], []
        if d1_dir == "up":
            pro_b.append("D1 above EMA50")
        else:
            pro_s.append("D1 below EMA50")
        if "up" in str(reg.get("direction")):
            pro_b.append(f"H4 {reg['direction']}")
        if "down" in str(reg.get("direction")):
            pro_s.append(f"H4 {reg['direction']}")
        for e in pa_h1.get("recent_events", []) + pa_m15.get("recent_events", []):
            (pro_b if e.endswith("_up") else pro_s if e.endswith("_dn") else []).append(f"price action: {e}")
        if pa_h1.get("zone") == "discount":
            pro_b.append("H1 price in discount")
        if pa_h1.get("zone") == "premium":
            pro_s.append("H1 price in premium")
        pro_b += [f"signal {s['strategy']}" for s in buy]
        pro_s += [f"signal {s['strategy']}" for s in sell]
        ev["7_supports_buy"], ev["8_supports_sell"] = pro_b, pro_s
        # ---- conflict rules
        if int(reg.get("abnormal", 0)) or any(abs((t - now).total_seconds()) <= self.cfg["news_block_minutes"] * 60
                                             for t in near.time):
            wait.append("C1 news / abnormal market window")
        if reg.get("direction") == "choppy":
            wait.append("C2 choppy regime")
        if not sigs:
            wait.append("C3 no eligible strategy signal on the last closed bar")
        if buy and sell:
            wait.append("C4 opposite strategy signals at the same time")
        side = 1 if buy and not sell else -1 if sell and not buy else 0
        chosen = None
        if side:
            group = buy if side == 1 else sell
            best = None
            for s in group:                                    # C5: duplicates -> one trade, best calibrated
                cal = self.calibrated(s["strategy"], f"{reg.get('direction')}/{reg.get('volatility')}")
                s["calibration"] = cal
                score = cal.get("exp_r") if cal.get("exp_r") is not None else -9
                if best is None or score > best[0]:
                    best = (score, s)
            chosen = best[1]
            strong_against = (side == 1 and reg.get("direction") == "strong_down") or \
                             (side == -1 and reg.get("direction") == "strong_up")
            mss = ("mss_up" if side == 1 else "mss_dn") in (pa_h1.get("recent_events", []) + pa_m15.get("recent_events", []))
            if strong_against and not mss:
                wait.append("C6 against a strong H4 trend without a market-structure shift")
            risk_d = abs(px - chosen["stop"])
            rr = abs((chosen["target"] or px) - px) / risk_d if risk_d > 0 else 0
            chosen["rr"] = round(rr, 2)
            if rr < self.cfg["min_rr"]:
                wait.append(f"C7 risk/reward {rr:.2f} < {self.cfg['min_rr']}")
        bar_age = (now - (h1.time.iat[-1] + pd.Timedelta(hours=1))).total_seconds() / 60
        if bar_age > self.cfg["max_bar_age_minutes"]:
            wait.append(f"C8 market data {bar_age:.0f} min old")
        act = self.recent_activity(now, mode)
        if act["trades_today"] >= self.cfg["max_trades_per_day"]:
            wait.append("C9 discipline: max trades per day reached (overtrading guard)")
        if act["last_loss_utc"]:
            mins = (now - pd.Timestamp(act["last_loss_utc"])).total_seconds() / 60
            if mins < self.cfg["cooldown_minutes_after_loss"]:
                wait.append("C9 discipline: cool-down after a loss")
            if side and act.get("last_loss_side") == side and act.get("last_loss_reason") == "SL" \
                    and mins < self.cfg["revenge_block_minutes"]:
                wait.append("C9 discipline: no revenge re-entry in the same direction after a stop")
        if chosen is not None and self.cfg.get("d1_trend_gate"):
            why = self.d1_gate(d1, side)
            if why:
                wait.append(why)
        if chosen is not None and abs(px - float(h1.close.iat[-1])) > self.cfg["chase_atr"] * atr_h1:
            wait.append("C9 discipline: price ran away from the planned entry (no chasing / FOMO)")
        ev["9_invalidation"] = {"buy": pb.get("7_plans", [{}])[0].get("invalidation") if pb.get("7_plans") else None,
                                "sell": pb.get("7_plans", [{}, {}])[1].get("invalidation") if len(pb.get("7_plans", [])) > 1 else None,
                                "chosen_stop": chosen["stop"] if chosen else None}
        ev["10_expected_rr"] = chosen.get("rr") if chosen else None
        plan, approval = None, None
        if chosen is not None and not wait:
            plan = {"side": side, "entry": px, "stop": chosen["stop"], "target": chosen["target"],
                    "strategy": chosen["strategy"], "status": chosen["status"], "tf": chosen.get("tf"),
                    "max_hold": chosen.get("max_hold"), "signal_close": chosen.get("signal_close"),
                    "expire": chosen.get("expire")}
            if not plan["expire"]:
                wait.append("C10 no validated max_hold expiry for this strategy - entry blocked")
                plan = None
            if plan is not None and risk_state is not None:
                if spread is not None:
                    risk_state.spread_usd = spread
                risk_state.now = now
                approval = self.risk.approve(plan, risk_state, list(near.time))
                if not approval.ok:
                    wait.append("C10 risk engine: " + ", ".join(approval.reasons))
                else:
                    plan["lots"], plan["risk_usd"] = approval.lots, approval.risk_usd
            elif plan is not None:
                wait.append("C10 risk engine: no account state - cannot size")
        ev["11_acceptable"] = {"statistically": (chosen or {}).get("status") == "PROVEN",
                               "operationally": not wait, "wait_reasons": wait}
        action = ("BUY" if side == 1 else "SELL") if plan and not wait else "WAIT"
        ev["12_decision"] = action
        ev["13_why"] = ("; ".join(wait) if action == "WAIT" else
                        f"{chosen['strategy']} ({chosen['status']}) signal, regime {reg.get('label')}, RR {chosen['rr']}, "
                        f"supports {len(pro_b if side == 1 else pro_s)} vs {len(pro_s if side == 1 else pro_b)}")
        conf = (chosen or {}).get("calibration", {}).get("win_rate")
        return self._finish(now, mode, action, wait, ev, plan if action != "WAIT" else None, conf, record,
                            {"approval": None if approval is None else approval.__dict__})

    def _finish(self, now, mode, action, wait, ev, plan, conf, record, risk=None):
        rec = {"ts_utc": str(now), "mode": mode, "action": action, "confidence": conf,
               "strategy": (plan or {}).get("strategy"), "plan": plan, "evidence": ev, "wait": wait, "risk": risk}
        if record:
            rec["id"] = self.db.insert("decisions", ts_utc=str(now), mode=mode, action=action, confidence=conf,
                                       strategy=rec["strategy"], plan_json=plan, evidence_json=json.loads(
                                           json.dumps(ev, default=str)), risk_json=risk, added_utc=now_utc())
        return rec
