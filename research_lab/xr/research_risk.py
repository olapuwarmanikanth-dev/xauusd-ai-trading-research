"""RESEARCH-ONLY risk extensions (NEXT phase, 2026-12-08). Lives in the isolated research copy; production PAPER
settings and xr/risk.py are not changed.

RiskSizer
    lots = floor_to_step( risk_budget / loss_per_lot ), never rounded up; below the broker minimum -> rejected.
    loss_per_lot = (effective stop distance / tick_size) x tick_value x quote->account conversion + commission/lot
    effective stop distance = |planned entry - stop| + spread (BUY: fills on the ask) + entry slippage + stop slippage
    Margin: lots x price x contract / leverage (+ the open margin) must leave free margin >= min_free_margin_pct.
    Maximum lot: min(spec volume_max, MAX_LOTS_PER_ORDER 0.10 of the DEMO adapter).

AccountGuard (deterministic, persistent, latched)
    daily loss   >= daily_loss_pct of the day-start equity   -> no new trades until the next UTC day
    weekly loss  >= weekly_loss_pct of the week-start equity -> no new trades until the next ISO week
    drawdown     >= dd_stop_pct from the peak equity          -> LATCHED: no new trades until an operator writes
                                                                 control/RESUME_AFTER_DD_REVIEW (never in a replay)
    streak       >= max_consecutive_losses                     -> pause pause_hours_after_streak
    plus the base RiskEngine checks (emergency file, disconnect, reconcile, spread, news, one position, margin).
    The latch is stored in control/account_guard.json, so it survives a restart. Every halt is a risk_event.

ResearchRiskEngine(RiskEngine) = base engine + sizing mode ("fixed_min" | "risk_pct") + optional AccountGuard.
Neither the strategy engine nor any LLM can change it: limits are frozen and checked against the ABSOLUTE caps."""

import json
import math
from dataclasses import dataclass, replace

import pandas as pd

from xr.risk import ABSOLUTE, Approval, RiskConfigError, RiskEngine, RiskState

MAX_LOTS_PER_ORDER = 0.10
DEFAULT_LEVERAGE = 100.0          # MetaQuotes-Demo account_info leverage 1:100 (spec margin_initial is 0)


@dataclass(frozen=True)
class SizingSpec:
    contract_size: float
    tick_size: float
    tick_value: float               # account currency per tick per 1.0 lot
    volume_min: float
    volume_step: float
    volume_max: float
    leverage: float
    commission_per_lot: float = 0.0

    @classmethod
    def from_broker_spec(cls, spec: dict, account_currency="USD", quote_to_account: float = None,
                         leverage: float = DEFAULT_LEVERAGE, commission_per_lot: float = 0.0) -> "SizingSpec":
        prof = spec.get("currency_profit", "USD")
        if prof != account_currency and not quote_to_account:
            raise RiskConfigError(f"profit currency {prof} != account {account_currency}: a conversion rate is required")
        conv = 1.0 if prof == account_currency else float(quote_to_account)
        tick_size = float(spec.get("trade_tick_size") or spec["point"])
        tick_value = float(spec.get("trade_tick_value") or tick_size * spec["trade_contract_size"]) * conv
        return cls(float(spec["trade_contract_size"]), tick_size, tick_value, float(spec["volume_min"]),
                   float(spec["volume_step"]), min(float(spec["volume_max"]), MAX_LOTS_PER_ORDER), float(leverage),
                   float(commission_per_lot))


class RiskSizer:
    def __init__(self, sz: SizingSpec, slippage_entry: float, slippage_stop: float, min_free_margin_pct: float):
        self.sz, self.slip_in, self.slip_out, self.min_free = sz, slippage_entry, slippage_stop, min_free_margin_pct

    def effective_distance(self, side: int, entry: float, stop: float, spread: float) -> float:
        return abs(entry - stop) + (spread if side == 1 else 0.0) + self.slip_in + self.slip_out

    def loss_per_lot(self, dist: float) -> float:
        return dist / self.sz.tick_size * self.sz.tick_value + 2 * self.sz.commission_per_lot

    def margin(self, lots: float, price: float) -> float:
        return lots * price * self.sz.contract_size / self.sz.leverage

    def size(self, side, entry, stop, spread, equity, risk_pct, open_margin=0.0) -> dict:
        """Returns {"lots", "risk_usd", "reason"}; lots == 0 means rejected (reason says why). Never rounds up."""
        if equity <= 0:
            return {"lots": 0.0, "risk_usd": 0.0, "reason": "no_equity"}
        dist = self.effective_distance(side, entry, stop, spread)
        if dist <= 0:
            return {"lots": 0.0, "risk_usd": 0.0, "reason": "invalid_stop"}
        per_lot = self.loss_per_lot(dist)
        budget = equity * risk_pct / 100.0
        raw = budget / per_lot
        step = self.sz.volume_step
        lots = math.floor(raw / step + 1e-9) * step
        lots = round(min(lots, self.sz.volume_max), 8)
        if lots < self.sz.volume_min - 1e-12:
            return {"lots": 0.0, "risk_usd": round(self.sz.volume_min * per_lot, 2), "reason": "below_min_lot_for_risk",
                    "raw_lots": raw}
        # margin: free margin after the trade must stay >= min_free_margin_pct of equity (reduce, never increase)
        while lots >= self.sz.volume_min - 1e-12 and \
                (equity - open_margin - self.margin(lots, entry)) / equity * 100 < self.min_free:
            lots = round(lots - step, 8)
        if lots < self.sz.volume_min - 1e-12:
            return {"lots": 0.0, "risk_usd": 0.0, "reason": "margin_insufficient"}
        return {"lots": lots, "risk_usd": round(lots * per_lot, 2), "reason": None, "raw_lots": raw,
                "margin": round(self.margin(lots, entry), 2)}


class AccountGuard:
    RESUME_FILE = "RESUME_AFTER_DD_REVIEW"

    def __init__(self, limits, control_dir, dd_stop_pct: float, db=None):
        if not 0 < dd_stop_pct <= ABSOLUTE["max_drawdown_pct"]:
            raise RiskConfigError(f"dd_stop_pct {dd_stop_pct} outside (0, {ABSOLUTE['max_drawdown_pct']}]")
        self.L, self.dd_stop, self.db = limits, float(dd_stop_pct), db
        self.file = control_dir / "account_guard.json"
        self.control = control_dir

    def _load(self):
        return json.loads(self.file.read_text(encoding="utf-8")) if self.file.exists() else {}

    def _save(self, st):
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, default=str), encoding="utf-8")
        tmp.replace(self.file)

    def _event(self, rule, detail, now):
        if self.db is not None:
            from xr.db import now as _now
            self.db.insert("risk_events", ts_utc=str(now), rule=rule, severity="ERROR", detail_json=detail, added_utc=_now())

    def check(self, s: RiskState) -> list:
        st, r, now = self._load(), [], pd.Timestamp(s.now)
        # latched drawdown stop
        if st.get("dd_latched") and (self.control / self.RESUME_FILE).exists():
            st["dd_latched"], st["dd_resumed"] = False, str(now)
            st["peak"] = s.equity                                  # operator review: the peak restarts here
        peak = max(float(st.get("peak", s.equity)), s.equity)
        st["peak"] = peak
        dd = (peak - s.equity) / peak * 100 if peak > 0 else 0.0
        if not st.get("dd_latched") and dd >= self.dd_stop:
            st["dd_latched"], st["dd_time"], st["dd_pct"] = True, str(now), round(dd, 2)
            self._event("account_dd_stop", {"dd_pct": round(dd, 2), "peak": peak, "equity": s.equity}, now)
        if st.get("dd_latched"):
            r.append("account_dd_stop_latched")
        # daily / weekly halts (recover at the next UTC day / ISO week)
        day = str(now.normalize().date())
        week = str((now.normalize() - pd.Timedelta(days=now.weekday())).date())
        if s.day_start_equity > 0 and (s.day_start_equity - s.equity) / s.day_start_equity * 100 >= self.L.daily_loss_pct:
            if st.get("daily_halt") != day:
                st["daily_halt"] = day
                self._event("account_daily_halt", {"day": day, "equity": s.equity}, now)
        if st.get("daily_halt") == day:
            r.append("daily_loss_limit")
        if s.week_start_equity > 0 and (s.week_start_equity - s.equity) / s.week_start_equity * 100 >= self.L.weekly_loss_pct:
            if st.get("weekly_halt") != week:
                st["weekly_halt"] = week
                self._event("account_weekly_halt", {"week": week, "equity": s.equity}, now)
        if st.get("weekly_halt") == week:
            r.append("weekly_loss_limit")
        # consecutive-loss pause
        if s.consecutive_losses >= self.L.max_consecutive_losses and s.last_loss_time is not None and \
                now - pd.Timestamp(s.last_loss_time) < pd.Timedelta(hours=self.L.pause_hours_after_streak):
            r.append("consecutive_losses_pause")
        self._save(st)
        return r


class ResearchRiskEngine(RiskEngine):
    """mode is always "paper" (research). sizing: "fixed_min" (production evidence lot) or "risk_pct"."""

    def __init__(self, settings, spec, db=None, control_dir=None, sizing="fixed_min", risk_pct=None,
                 account_guard=False, dd_stop_pct=None, leverage=DEFAULT_LEVERAGE):
        super().__init__(settings, spec, db, control_dir, mode="paper")
        if sizing not in ("fixed_min", "risk_pct"):
            raise RiskConfigError("sizing must be fixed_min or risk_pct")
        if sizing == "risk_pct" and not (0 < float(risk_pct) <= ABSOLUTE["risk_per_trade_pct"]):
            raise RiskConfigError(f"risk_pct {risk_pct} outside (0, {ABSOLUTE['risk_per_trade_pct']}]")
        self.sizing, self.risk_pct = sizing, (float(risk_pct) if risk_pct else None)
        c = settings.raw.get("costs") or {}
        self.sizer = RiskSizer(SizingSpec.from_broker_spec(spec, leverage=leverage,
                                                           commission_per_lot=c.get("commission_per_lot", 0.0)),
                               c.get("slippage_entry", 0.05), c.get("slippage_stop", 0.10),
                               self.limits.min_free_margin_pct)
        self.guard = AccountGuard(self.limits, self.control, dd_stop_pct, db) if account_guard else None
        self.leverage = leverage

    def approve(self, plan: dict, s: RiskState, news_times=()) -> Approval:
        base = super().approve(plan, s, news_times)          # evidence-profile checks (stop, spread, news, ...)
        reasons = list(base.reasons)
        if self.guard is not None:
            reasons += [x for x in self.guard.check(s) if x not in reasons]
        side, entry, stop = int(plan.get("side", 0)), plan.get("entry"), plan.get("stop")
        lots, risk = base.lots, base.risk_usd
        if not reasons and entry is not None and stop is not None:
            if self.sizing == "risk_pct":
                r = self.sizer.size(side, entry, stop, s.spread_usd, min(s.equity, s.balance), self.risk_pct)
                if r["lots"] <= 0:
                    reasons.append(r["reason"])
                else:
                    lots, risk = r["lots"], r["risk_usd"]
                    if (s.open_risk_usd + risk) / max(s.equity, 1e-9) * 100 > self.limits.max_total_risk_pct + 1e-9:
                        reasons.append("max_total_risk")
            else:                                            # fixed minimum lot: margin still checked
                m = self.sizer.margin(lots, entry)
                if (s.equity - m) / max(s.equity, 1e-9) * 100 < self.limits.min_free_margin_pct:
                    reasons.append("margin_insufficient")
                risk = round(lots * self.sizer.loss_per_lot(self.sizer.effective_distance(side, entry, stop, s.spread_usd)), 2)
        if reasons:
            if base.ok:                                      # base already logged its own rejections
                self._event("rejected", "WARN", {"plan": plan, "reasons": reasons}, s.now)
            return Approval(False, 0.0, 0.0, tuple(reasons))
        return Approval(True, lots, risk, ())
