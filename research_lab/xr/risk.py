"""Deterministic risk engine (Step 6, 2026-12-07) - the FINAL authority on every trade. No AI / LLM path can raise,
disable or bypass it.

* Limits come from settings [risk] but are checked against ABSOLUTE caps written in this file; a config value above
  a cap (or a missing value) stops the engine from starting (fail closed). Limits are a frozen dataclass - nothing
  can change them at run time. The engine only ever REDUCES size, never increases it after losses (no martingale,
  no averaging down, no recovery legs, one position at a time by default).
* approve(plan, state) returns an Approval with the lot size computed from the verified contract spec and the
  actual stop distance, rounded DOWN to the lot step; below the minimum lot -> rejected (never rounded up).
* Every rejection / halt is written to the append-only `risk_events` table.
* EMERGENCY STOP: the file control/EMERGENCY_STOP (or state.emergency) blocks all new trades until removed by the
  operator.
* EVIDENCE MODE (operator 2026-12-07: "remove the risk limit - what we need is trading accuracy"), [risk]
  evidence_mode = true, PAPER / DEMO only (LIVE_TRADING must be false or the engine refuses to start): every trade
  is the MINIMUM lot (0.01) whatever the stop distance, and the money-based halts (per-trade %, total risk %,
  daily / weekly loss, max drawdown, loss-streak pause) are not applied, so every signal is measured in R.
  Still enforced: stop required and on the right side, one position (no stacking / averaging), spread, slippage,
  news window, free margin, disconnect, reconcile after restart, EMERGENCY_STOP. Size is never increased."""

import math
from dataclasses import dataclass, fields
from pathlib import Path

import pandas as pd

ABSOLUTE = {                       # hard ceilings - lowering is allowed in settings, raising is impossible
    "risk_per_trade_pct": 1.0,
    "daily_loss_pct": 3.0,
    "weekly_loss_pct": 6.0,
    "max_drawdown_pct": 15.0,
    "max_open_positions": 1,
    "max_total_risk_pct": 1.0,
    "max_consecutive_losses": 5,
    "max_spread_usd": 1.00,
    "max_slippage_usd": 0.60,
    "news_block_minutes": 60,       # this one is a MINIMUM (bigger = safer)
    "min_free_margin_pct": 50.0,    # MINIMUM
    "pause_hours_after_streak": 24,  # MINIMUM
}
MINIMUMS = ("news_block_minutes", "min_free_margin_pct", "pause_hours_after_streak")


class RiskConfigError(ValueError):
    pass


@dataclass(frozen=True)
class RiskLimits:
    risk_per_trade_pct: float
    daily_loss_pct: float
    weekly_loss_pct: float
    max_drawdown_pct: float
    max_open_positions: int
    max_total_risk_pct: float
    max_consecutive_losses: int
    max_spread_usd: float
    max_slippage_usd: float
    news_block_minutes: int
    min_free_margin_pct: float
    pause_hours_after_streak: int

    @classmethod
    def from_settings(cls, settings) -> "RiskLimits":
        raw = settings.raw.get("risk")
        if not raw:
            raise RiskConfigError("settings [risk] missing - the risk engine will not start without limits")
        vals = {}
        for f in fields(cls):
            if f.name not in raw:
                raise RiskConfigError(f"[risk] {f.name} missing")
            v = raw[f.name]
            cap = ABSOLUTE[f.name]
            if f.name in MINIMUMS:
                if v < cap:
                    raise RiskConfigError(f"[risk] {f.name}={v} is below the safety minimum {cap}")
            elif v > cap or v <= 0:
                raise RiskConfigError(f"[risk] {f.name}={v} outside (0, {cap}] - raising a risk limit is impossible")
            vals[f.name] = v
        return cls(**vals)


@dataclass
class RiskState:
    balance: float
    equity: float
    peak_equity: float
    day_start_equity: float
    week_start_equity: float
    open_positions: int = 0
    open_risk_usd: float = 0.0
    consecutive_losses: int = 0
    last_loss_time: object = None
    free_margin_pct: float = 100.0
    connected: bool = True
    reconciled: bool = False        # must be True after (re)start before any trade
    emergency: bool = False
    spread_usd: float = 0.0
    now: object = None


@dataclass
class Approval:
    ok: bool
    lots: float = 0.0
    risk_usd: float = 0.0
    reasons: tuple = ()


class RiskEngine:
    def __init__(self, settings, spec: dict, db=None, control_dir: Path = None, mode: str = "demo"):
        """mode: "paper" or "demo". The default is the STRICT profile: evidence mode (fixed minimum lot, no
        money-based halts) applies ONLY when the caller explicitly builds a PAPER engine. Any broker-facing engine
        (demo) always uses the deterministic [risk] profile (1 % / 3 % / 6 % / 15 % / streak pause), whatever the
        evidence_mode flag says (2026-12-07 hardening)."""
        if mode not in ("paper", "demo"):
            raise RiskConfigError("RiskEngine mode must be 'paper' or 'demo' - live trading does not exist here")
        self.limits = RiskLimits.from_settings(settings)
        self.spec = spec
        self.db = db
        self.mode = mode
        self.control = Path(control_dir or settings.root / "control")
        self.evidence_requested = bool((settings.raw.get("risk") or {}).get("evidence_mode", False))
        if self.evidence_requested and (settings.raw.get("safety") or {}).get("LIVE_TRADING") is not False:
            raise RiskConfigError("evidence_mode is allowed only with LIVE_TRADING = false (PAPER only)")
        self.evidence = self.evidence_requested and mode == "paper"

    def _event(self, rule: str, severity: str, detail: dict, now=None):
        if self.db is not None:
            from xr.db import now as _now
            self.db.insert("risk_events", ts_utc=str(now or _now()), rule=rule, severity=severity, detail_json=detail,
                           added_utc=_now())

    def emergency_active(self, state: RiskState) -> bool:
        return state.emergency or (self.control / "EMERGENCY_STOP").exists()

    def lots_for(self, entry: float, stop: float, equity: float) -> tuple:
        dist = abs(entry - stop)
        if dist <= 0:
            return 0.0, 0.0
        budget = equity * self.limits.risk_per_trade_pct / 100.0
        raw = budget / (dist * self.spec["trade_contract_size"])
        step = self.spec["volume_step"]
        lots = math.floor(raw / step + 1e-9) * step
        lots = round(min(lots, self.spec["volume_max"]), 8)
        if lots < self.spec["volume_min"]:
            return 0.0, 0.0
        return lots, round(lots * dist * self.spec["trade_contract_size"], 2)

    def halted(self, s: RiskState) -> list:
        L, r = self.limits, []
        if self.emergency_active(s):
            r.append("emergency_stop")
        if not s.connected:
            r.append("broker_disconnected")
        if not s.reconciled:
            r.append("not_reconciled_after_start")
        if self.evidence:                                  # PAPER accuracy mode only: no money-based halts
            if s.free_margin_pct < L.min_free_margin_pct:
                r.append("margin_protection")
            return r
        if s.day_start_equity > 0 and (s.day_start_equity - s.equity) / s.day_start_equity * 100 >= L.daily_loss_pct:
            r.append("daily_loss_limit")
        if s.week_start_equity > 0 and (s.week_start_equity - s.equity) / s.week_start_equity * 100 >= L.weekly_loss_pct:
            r.append("weekly_loss_limit")
        if s.peak_equity > 0 and (s.peak_equity - s.equity) / s.peak_equity * 100 >= L.max_drawdown_pct:
            r.append("max_drawdown")
        if s.consecutive_losses >= L.max_consecutive_losses and s.last_loss_time is not None and s.now is not None \
                and pd.Timestamp(s.now) - pd.Timestamp(s.last_loss_time) < pd.Timedelta(hours=L.pause_hours_after_streak):
            r.append("consecutive_losses_pause")
        if s.free_margin_pct < L.min_free_margin_pct:
            r.append("margin_protection")
        return r

    def approve(self, plan: dict, s: RiskState, news_times=()) -> Approval:
        """plan: side, entry, stop, target (optional), strategy. Pure function of plan + state + limits."""
        L, reasons = self.limits, list(self.halted(s))
        side, entry, stop = int(plan.get("side", 0)), plan.get("entry"), plan.get("stop")
        if side not in (1, -1) or entry is None or stop is None:
            reasons.append("plan_incomplete_no_stop")
        elif (stop - entry) * side >= 0:
            reasons.append("stop_on_wrong_side")
        if s.open_positions >= L.max_open_positions:
            reasons.append("max_open_positions")      # also blocks averaging down / stacking
        if s.spread_usd > L.max_spread_usd:
            reasons.append("spread_too_wide")
        if s.now is not None:
            t = pd.Timestamp(s.now)
            for n in news_times:
                if abs((pd.Timestamp(n) - t).total_seconds()) <= L.news_block_minutes * 60:
                    reasons.append("news_window")
                    break
        lots, risk = (0.0, 0.0)
        if not reasons and self.evidence:                  # minimum lot, whatever the stop distance
            lots = self.spec["volume_min"]
            risk = round(lots * abs(entry - stop) * self.spec["trade_contract_size"], 2)
        elif not reasons:
            lots, risk = self.lots_for(entry, stop, min(s.equity, s.balance))
            if lots <= 0:
                reasons.append("below_min_lot_for_risk")
            elif (s.open_risk_usd + risk) / max(s.equity, 1e-9) * 100 > L.max_total_risk_pct + 1e-9:
                reasons.append("max_total_risk")
        if reasons:
            self._event("rejected", "WARN", {"plan": plan, "reasons": reasons}, s.now)
            return Approval(False, 0.0, 0.0, tuple(reasons))
        return Approval(True, lots, risk, ())

    def check_fill(self, planned: float, filled: float, side: int, now=None) -> bool:
        """Slippage restriction after a fill: True if acceptable; a breach is logged (caller closes / halts)."""
        slip = (filled - planned) * side
        if slip > self.limits.max_slippage_usd:
            self._event("slippage_breach", "ERROR", {"planned": planned, "filled": filled, "slip": slip}, now)
            return False
        return True
