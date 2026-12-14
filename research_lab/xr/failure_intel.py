"""FAILURE INTELLIGENCE + ROOT-CAUSE ANALYSIS (research copy, 2026-12-09).

Investigates a completed trade and returns MULTIPLE contributing factors (categories A market, B strategy, C trade,
D execution, E system), each with a confidence level and the evidence used, or UNKNOWN. It separates:

  * EX-ANTE facts  - known at the decision time (regime, volatility, cost, data state, strategy health, compliance).
  * EX-POST facts  - the path after entry (MFE/MAE, regime at exit, stop-then-target, gaps, fills). Factors built on
                     them carry hindsight=True and are NEVER used to judge the decision itself.

Confidence is a fixed evidence grade, not an invented probability:
  HIGH   - a deterministic fact (a data gap existed, slippage exceeded the limit, the strategy was in DECAY)
  MEDIUM - a path pattern measured on the price data (e.g. +1R reached, then stopped)
  LOW    - a descriptive association that has NOT been validated as predictive

A loss is called AVOIDABLE only when, at entry, (a) a rule was violated (system / health / compliance), or (b) an
ex-ante factor was present that the diagnostic-validity test (PREREGISTRATION.md) has VALIDATED as a warning sign.
Everything else is "not avoidable with the information and knowledge available at entry"."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

CATEGORIES = {"A": "market", "B": "strategy", "C": "trade", "D": "execution", "E": "system"}
OPPOSITE = {1: ("strong_down", "weak_down"), -1: ("strong_up", "weak_up")}
SAME = {1: ("strong_up", "weak_up"), -1: ("strong_down", "weak_down")}
BREAKOUT_FAMILIES = ("atr_breakout", "asian_range_breakout", "triangle_breakout", "trendline_break", "dual_thrust")


@dataclass
class Factor:
    category: str          # A..E
    code: str
    confidence: str        # HIGH / MEDIUM / LOW
    evidence: str
    hindsight: bool        # True = uses information from after entry
    validated: bool = False  # True = an ex-ante factor proven predictive (diagnostic-validity test)


@dataclass
class Diagnosis:
    trade_id: str
    outcome: str                       # WIN / LOSS / FLAT
    r: float
    factors: list = field(default_factory=list)
    not_assessed: list = field(default_factory=list)
    rca: dict = field(default_factory=dict)
    decision_quality: str = ""

    def to_dict(self):
        d = asdict(self)
        d["factor_codes"] = [f.code for f in self.factors]
        return d


def ex_ante_factors(t: dict, validated: set) -> list:
    """Factors visible at entry. `validated` = codes that passed the diagnostic-validity test."""
    f, side, reg = [], t.get("side"), t.get("regime_dir")

    def add(cat, code, conf, ev):
        f.append(Factor(cat, code, conf, ev, False, code in validated))
    if reg in OPPOSITE.get(side, ()):
        add("A", "AGAINST_REGIME", "LOW", f"side {side} vs as-of H4 regime {reg}")
    if reg in ("choppy", "range"):
        add("A", "CHOPPY_OR_RANGE", "LOW", f"as-of H4 regime {reg}")
    if t.get("vol") == "high":
        add("A", "HIGH_VOL", "LOW", "as-of H4 volatility tercile = high")
    if t.get("vol_change") == "expansion" or t.get("abnormal"):
        add("A", "REGIME_TRANSITION", "LOW", f"vol_change {t.get('vol_change')}, abnormal {t.get('abnormal')}")
    if t.get("cost_r") is not None and t["cost_r"] > 0.05:
        add("D", "HIGH_COST", "LOW", f"model cost {t['cost_r']:.3f}R of the stop")
    # deterministic rule violations at entry
    if t.get("data_ok") is False:
        add("E", "STALE_OR_GAPPED_DATA", "HIGH", "data-integrity gate failed at entry")
    if t.get("duplicate_signal"):
        add("E", "DUPLICATE_SIGNAL", "HIGH", "same signal already acted on")
    if t.get("strategy_health") == "DECAY":
        add("B", "STRATEGY_DECAY", "HIGH", "SPRT verdict DECAY at entry")
    for flag in t.get("strategy_flags") or ():
        add("B", flag, "MEDIUM", "strategy knowledge flag at entry")
    e, s = t.get("entry"), t.get("stop")
    if e is not None and s is not None and side in (1, -1) and (s - e) * side >= 0:
        add("E", "CALCULATION_ERROR", "HIGH", "stop on the wrong side of the entry")
    if t.get("timestamp_error"):
        add("E", "INCORRECT_TIMESTAMP", "HIGH", str(t["timestamp_error"]))
    return f


def ex_post_factors(t: dict, max_slip: float = 0.50, model_spread: float = 0.24) -> list:
    """Factors that need the path after entry (hindsight=True)."""
    f, side, r = [], t.get("side"), float(t.get("r", 0.0))
    mfe, mae, mins = t.get("mfe_r"), t.get("mae_r"), t.get("minutes")
    tgt_r = t.get("target_r")

    def add(cat, code, conf, ev):
        f.append(Factor(cat, code, conf, ev, True))
    # D execution (deterministic when fills exist)
    if t.get("slippage") is not None and t["slippage"] > max_slip:
        add("D", "SLIPPAGE", "HIGH", f"adverse slippage {t['slippage']:.2f} > {max_slip}")
    for k in ("spread_entry", "spread_exit"):
        if t.get(k) is not None and t[k] > 2 * model_spread:
            add("D", "SPREAD_EXPANSION", "HIGH", f"{k} {t[k]:.2f} > 2 x model {model_spread}")
            break
    if t.get("latency_ms") is not None and t["latency_ms"] > 2000:
        add("D", "DELAYED_EXECUTION", "MEDIUM", f"latency {t['latency_ms']:.0f} ms")
    if t.get("rejected"):
        add("D", "REJECTED_ORDER", "HIGH", "broker rejected an order of this trade")
    if t.get("gap_through_stop"):
        add("D", "INCORRECT_FILL_ASSUMPTION", "HIGH", "price gapped through the stop: fill worse than the stop price")
    if t.get("disconnected"):
        add("D", "BROKER_DISCONNECTION", "HIGH", "terminal disconnected while the trade was open")
    # E system during the trade
    if t.get("bars_missing", 0):
        add("E", "MISSING_CANDLES", "HIGH", f"{t['bars_missing']} M1 bars missing while open")
    if t.get("restart_during_trade"):
        add("E", "RESTART_STATE_RECOVERY", "MEDIUM", "process restarted while the trade was open")
    if r >= 0:
        return f
    # A market (path)
    rex = t.get("regime_dir_exit")
    if rex in OPPOSITE.get(side, ()) and t.get("regime_dir") not in OPPOSITE.get(side, ()):
        add("A", "TREND_REVERSAL", "MEDIUM", f"as-of regime turned {rex} before the exit")
    elif rex is not None and rex != t.get("regime_dir"):
        add("A", "REGIME_TRANSITION_IN_TRADE", "LOW", f"regime {t.get('regime_dir')} -> {rex}")
    if any(t.get("strategy", "").startswith(b) for b in BREAKOUT_FAMILIES) and mfe is not None and mfe < 0.5 \
            and mins is not None and mins <= 8 * 60:
        add("A", "FALSE_BREAKOUT", "MEDIUM", f"breakout reversed: MFE {mfe:.2f}R, stopped in {mins / 60:.1f} h")
    if t.get("vol_ratio_in_trade") is not None and t["vol_ratio_in_trade"] >= 1.5:
        add("A", "ABNORMAL_VOLATILITY", "MEDIUM", f"ATR in trade {t['vol_ratio_in_trade']:.2f} x entry ATR")
    if t.get("news_in_trade"):
        add("A", "NEWS_MOVE", "MEDIUM", "scheduled high-impact event while open")
    if t.get("mss_against"):
        add("A", "STRUCTURE_INVALIDATION", "MEDIUM", "market-structure shift against the trade")
    # C trade
    if mfe is not None and mfe < 0.3:
        add("C", "INCORRECT_DIRECTION", "MEDIUM", f"never more than {mfe:.2f}R in favour")
    if t.get("stop_then_target"):
        add("C", "STOP_PLACEMENT", "MEDIUM", "stopped, then price reached the original target within the hold")
        if mae is not None and mae >= 0.8 and (mfe or 0) < 1:
            add("C", "POOR_ENTRY_TIMING", "MEDIUM", "direction right, entry early (adverse move first)")
    if mfe is not None and tgt_r and mfe >= 0.8 * tgt_r:
        add("C", "TARGET_PLACEMENT", "MEDIUM", f"reached {mfe:.2f}R of a {tgt_r:.2f}R target, then lost")
    elif mfe is not None and mfe >= 1.0:
        add("C", "MISSED_EXIT_OPPORTUNITY", "MEDIUM", f"was +{mfe:.2f}R, closed at {r:.2f}R")
    if t.get("reason") == "EXPIRE" and t.get("target_after_exit"):
        add("C", "PREMATURE_EXIT", "MEDIUM", "time exit; target was reached later")
    if t.get("reason") == "EXPIRE" and mfe is not None and mfe >= 1.0:
        add("C", "LATE_EXIT", "MEDIUM", "time exit gave back a +1R move")
    return f


def diagnose(t: dict, validated: set = frozenset(), trade_id: str = "") -> Diagnosis:
    """t: one completed trade with ex-ante fields, path fields and optional decision record (t['decision'])."""
    r = float(t.get("r", 0.0))
    outcome = "WIN" if r > 0.05 else ("LOSS" if r < -0.05 else "FLAT")
    pre = ex_ante_factors(t, validated)
    post = ex_post_factors(t)
    d = Diagnosis(trade_id or str(t.get("entry_utc", "")), outcome, r, pre + post)
    for need, what in (("regime_dir", "market regime"), ("mfe_r", "price path"), ("slippage", "real fills"),
                       ("liquidity", "liquidity / order-book depth"), ("decision", "original decision record")):
        if t.get(need) is None:
            d.not_assessed.append(what)
    violations = [f for f in pre if f.confidence == "HIGH"]
    warnings = [f for f in pre if f.validated]
    compliant = not violations and not warnings
    exec_sys = [f for f in post if f.category in ("D", "E") and f.confidence == "HIGH"]
    if outcome == "LOSS":
        d.decision_quality = "GOOD_DECISION_BAD_OUTCOME" if compliant else "BAD_DECISION_BAD_OUTCOME"
    elif outcome == "WIN":
        d.decision_quality = "GOOD_DECISION_GOOD_OUTCOME" if compliant else "BAD_DECISION_GOOD_OUTCOME"
    else:
        d.decision_quality = "GOOD_DECISION_FLAT" if compliant else "BAD_DECISION_FLAT"
    dec = t.get("decision") or {}
    causes = sorted(d.factors, key=lambda f: {"HIGH": 0, "MEDIUM": 1, "LOW": 2}[f.confidence])
    normal = outcome == "LOSS" and compliant and not exec_sys and r >= -1.25
    d.rca = {
        "1_known_before_entry": {k: t.get(k) for k in ("strategy", "side", "regime_dir", "vol", "vol_change",
                                                       "cost_r", "data_ok", "strategy_health", "entry", "stop",
                                                       "target")},
        "2_why_chosen": dec.get("why") or f"{t.get('strategy')} signal ({'BUY' if t.get('side') == 1 else 'SELL'})",
        "3_supporting_evidence": dec.get("evidence_summary") or [f.evidence for f in pre if f.category == "B"] or
                                 ["validated strategy signal at a closed bar"],
        "4_assumptions_invalidated": [f.code for f in post if f.category in ("A", "C")],
        "5_contributing_causes": [{"code": f.code, "category": CATEGORIES[f.category], "confidence": f.confidence,
                                   "hindsight": f.hindsight} for f in causes] or [{"code": "UNKNOWN"}],
        "6_normal_variance": normal,
        "7_avoidable_with_entry_information": outcome == "LOSS" and not compliant,
        "8_decision_correct_despite_loss": outcome == "LOSS" and compliant,
        "9_decision_incorrect_despite_profit": outcome == "WIN" and not compliant,
    }
    if outcome == "LOSS" and not d.factors:
        d.factors.append(Factor("A", "UNKNOWN", "LOW", "no factor matched; information insufficient", False))
    return d
