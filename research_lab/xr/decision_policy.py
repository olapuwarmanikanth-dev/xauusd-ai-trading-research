"""AUTONOMOUS DECISION POLICY (research copy, 2026-12-09).

Combines the three kinds of knowledge into one auditable decision:
  TRADING knowledge   - DecisionEngine record (regime, strategy signal, plan), calibrated strategy statistics
  FAILURE knowledge   - validated warning signs + the situation playbook (only VALIDATED_ACTIVE entries act)
  DECISION knowledge  - the fixed precedence below, applied every cycle

Actions: BUY, SELL, WAIT, HOLD, EXIT, REDUCE, SUSPEND_STRATEGY, SUSPEND_TRADING.
Precedence (first match wins for new entries; open positions are handled separately):
  1 data unreliable (G1)                  -> SUSPEND_TRADING   (open positions HOLD on their broker SL/TP)
  2 RiskEngine halt                       -> SUSPEND_TRADING   (emergency_stop -> EXIT all, existing path)
  3 execution quality blocked (G3)        -> SUSPEND_TRADING
  4 strategy unhealthy (SPRT DECAY / lifecycle blocked) -> SUSPEND_STRATEGY for it; its signal -> WAIT
  5 unknown situation (as-of features missing/unseen)   -> WAIT
  6 ACTIVE playbook situation says WAIT / avoids the strategy -> WAIT
  7 mode rules: DEMO/LIVE need a PROVEN strategy; PAPER may use UNPROVEN (labelled, evidence collection)
  8 engine BUY/SELL with an approved plan -> BUY/SELL (size = RiskEngine's, never changed here)
Open positions: validated max-hold reached -> EXIT; validated invalidation rule triggered -> EXIT; otherwise HOLD.
REDUCE exists only if an ACTIVE playbook rule defines it - none does, so it is never chosen today. The policy can
never widen a stop, add to a position, or increase size; the RiskEngine stays the final authority on every entry.

Confidence = the strategy's measured win rate with a Wilson 95 % interval (n from lab + forward trades). If n < 30 the
confidence is reported as INSUFFICIENT - no number is invented."""

from __future__ import annotations

import math

KNOWN_REGIMES = {"strong_up", "weak_up", "strong_down", "weak_down", "choppy", "range"}
KNOWN_VOL = {"low", "mid", "high"}


def wilson(wins: int, n: int, z: float = 1.96) -> dict:
    if n < 30:
        return {"status": "INSUFFICIENT", "n": n}
    p = wins / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return {"status": "CALIBRATED", "n": n, "win_rate": round(p, 3), "ci95": [round(c - h, 3), round(c + h, 3)]}


def decide(engine_rec: dict, *, mode: str = "paper", data_ok: bool = True, data_reasons=(), risk_halts=(),
           exec_ok: bool = True, exec_reasons=(), health: dict | None = None, snapshot: dict | None = None,
           playbook_match: dict | None = None, calibration: dict | None = None, positions=(), now=None,
           validated_exit_rules: dict | None = None) -> dict:
    """Pure function. health: strategy -> 'OK'|'DECAY'|'BLOCKED'. calibration: strategy -> {'wins','n'}.
    positions: dicts with ticket, strategy, expire (Timestamp/str), invalidation_triggered (bool)."""
    health, calibration = health or {}, calibration or {}
    snapshot, validated_exit_rules = snapshot or {}, validated_exit_rules or {}
    pm = playbook_match or {"version": 0, "active": [], "candidates": []}
    why, pos_actions = [], []
    # ---- open positions first (never widen, never add)
    for p in positions:
        exp = p.get("expire")
        if exp is not None and now is not None and str(now) >= str(exp):
            pos_actions.append({"ticket": p.get("ticket"), "action": "EXIT", "why": "validated max-hold reached"})
        elif p.get("invalidation_triggered") and "invalidation" in validated_exit_rules.get(p.get("strategy"), ()):
            pos_actions.append({"ticket": p.get("ticket"), "action": "EXIT", "why": "validated invalidation rule"})
        else:
            pos_actions.append({"ticket": p.get("ticket"), "action": "HOLD", "why": "thesis rules not triggered; "
                                "broker SL/TP in place"})
    if "emergency_stop" in risk_halts:
        pos_actions = [{"ticket": p.get("ticket"), "action": "EXIT", "why": "emergency stop"} for p in positions]
    suspended = sorted(s for s, h in health.items() if h in ("DECAY", "BLOCKED"))
    act = engine_rec.get("action", "WAIT")
    plan = engine_rec.get("plan") or {}
    strat = plan.get("strategy") or engine_rec.get("strategy")
    action = None
    if not data_ok:
        action, why = "SUSPEND_TRADING", ["data unreliable: " + "; ".join(data_reasons)]
    elif risk_halts:
        action, why = "SUSPEND_TRADING", ["risk engine halt: " + ", ".join(risk_halts)]
    elif not exec_ok:
        action, why = "SUSPEND_TRADING", ["execution quality: " + "; ".join(exec_reasons)]
    elif act in ("BUY", "SELL"):
        if strat in suspended:
            action, why = "WAIT", [f"strategy {strat} suspended ({health.get(strat)})"]
        elif snapshot.get("regime_dir") not in KNOWN_REGIMES or snapshot.get("vol") not in KNOWN_VOL:
            action, why = "WAIT", ["unknown situation: as-of regime/volatility missing or unseen"]
        else:
            blocks = [s for s in pm["active"] if s.action == "WAIT" or strat in s.avoid_strategies]
            if blocks:
                action, why = "WAIT", [f"validated situation {s.sid}: {s.wait_conditions or 'avoid'}" for s in blocks]
            elif mode in ("demo", "live") and plan.get("status") != "PROVEN":
                action, why = "WAIT", [f"{mode} requires a PROVEN strategy; {strat} is {plan.get('status')}"]
            elif not plan.get("lots"):
                action, why = "WAIT", ["no RiskEngine-approved size"]
            else:
                action = act
                why = [engine_rec.get("evidence", {}).get("13_why") or f"{strat} signal approved by RiskEngine"]
    if action is None:
        action = "WAIT"
        why = list(engine_rec.get("wait") or ["no qualifying signal"])
    c = calibration.get(strat) or {}
    conf = wilson(int(c.get("wins", 0)), int(c.get("n", 0))) if strat else {"status": "NONE"}
    return {"action": action, "strategy": strat if action in ("BUY", "SELL") else None,
            "plan": plan if action in ("BUY", "SELL") else None, "position_actions": pos_actions,
            "suspend_strategies": suspended, "why": why, "confidence": conf,
            "playbook_version": pm.get("version"), "playbook_candidates_matched": [s.sid for s in pm["candidates"]],
            "mode": mode}
