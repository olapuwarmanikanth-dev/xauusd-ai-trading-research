"""TRADE-BY-TRADE INVESTIGATION + LOSS PREVENTABILITY TEST (research copy, cycle 2, 2026-12-09).

build_dossier() turns one closed trade into a complete, JSON-serialisable investigation:
  actual          - decision time, market conditions + indicators + price-action evidence available AT the decision,
                    strategy and why it was selected, entry/SL/TP, size + $ result per capital scenario (A, B),
                    spread / slippage / swap, exit reason, net R and $
  diagnosis       - failure_intel factors (categories, confidence, hindsight flag), decision quality vs outcome
  preventability  - for LOSSES, the operator's questions A-G:
       A recognisable before entry?   only avoidance-grade signs count (validated + negative expectancy held out);
                                      caution signs and descriptive factors are listed but do NOT make it avoidable
       B would WAIT have avoided it?  yes in this trade's R - and its cost elsewhere is answered in G
       C a better VALIDATED strategy? only PROVEN strategies count (none today -> "no validated alternative");
                                      another E6 signal at the same time is shown as diagnostic only
       D delayed entry?               engine replay on the same M1 path
       E a different VALIDATED exit?  only exits with status ACTIVE count; tested-but-rejected exits are replayed
                                      and shown as counterfactuals with their rejection reference
       F normal uncertainty?          failure_intel normal-variance verdict
       G cost on other trades?        each alternative's net effect over ALL forward trades so far and over the
                                      2004-2026 history (cycle 1) - an alternative is never judged on one trade
  counterfactual  - kept separate from actual; labelled "diagnostic, not knowable at the time"
  verdict         - UNAVOIDABLE_NORMAL_VARIANCE / POTENTIALLY_AVOIDABLE / UNKNOWN / NOT_A_LOSS"""

from __future__ import annotations

import math

from xr.engine import rollovers
from xr.failure_intel import diagnose

ALT_NAMES = ("WAIT", "DELAY_1BAR", "BE_1R", "WIDE_1_5", "INVALIDATION_diag", "HALF_SIZE")


def _f(x, nd=4):
    try:
        return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), nd)
    except (TypeError, ValueError):
        return None


def swap_usd(side: int, entry_utc, exit_utc, lots: float, swap_long: float, swap_short: float, triple: int = 2) -> float:
    rate = swap_long if side == 1 else swap_short
    return round(rate * lots * rollovers(entry_utc, exit_utc, triple), 2)


def build_dossier(t: dict, *, regime_in: dict | None, regime_out: dict | None, path: dict, costs: dict,
                  swaps: dict, scenario_rows: dict, alternatives: dict, other_signal: dict | None = None,
                  decision: dict | None = None, avoidance_signs=frozenset(), caution_signs=frozenset(),
                  alt_status: dict | None = None, alt_history: dict | None = None, proven: tuple = ()) -> dict:
    """t: strategy, tag, signal_utc, entry_utc, exit_utc, side, entry, stop, target, reason, r, pnl_usd (0.01 lot),
    spread_entry. scenario_rows: name -> {taken, why, lots, pnl, equity}. alternatives: name -> R on this trade."""
    regime_in, regime_out, alt_status, alt_history = regime_in or {}, regime_out or {}, alt_status or {}, alt_history or {}
    side, risk = int(t["side"]), abs(t["entry"] - t["stop"])
    sw = swap_usd(side, t["entry_utc"], t["exit_utc"], 0.01, swaps["long"], swaps["short"], swaps.get("triple", 2))
    f = {"strategy": t["strategy"], "side": side, "entry": t["entry"], "stop": t["stop"], "target": t.get("target"),
         "r": t["r"], "reason": t.get("reason"), "regime_dir": regime_in.get("direction"), "vol": regime_in.get("vol"),
         "vol_change": regime_in.get("vol_change"), "abnormal": regime_in.get("abnormal"),
         "cost_r": (costs["spread_floor"] + costs["slippage_entry"] + costs["slippage_stop"]) / risk if risk else None,
         "regime_dir_exit": regime_out.get("direction"), "news_in_trade": t.get("news_in_trade"),
         "vol_ratio_in_trade": (regime_out.get("atr") / regime_in["atr"]) if regime_in.get("atr") and regime_out.get("atr") else None,
         "target_r": abs(t["target"] - t["entry"]) / risk if t.get("target") is not None and risk else None,
         "decision": decision, **{k: path.get(k) for k in ("mfe_r", "mae_r", "minutes", "stop_then_target",
                                                          "gap_through_stop")}}
    d = diagnose(f, set(avoidance_signs), t["tag"])
    pre_codes = [x.code for x in d.factors if not x.hindsight]
    loss = d.outcome == "LOSS"
    actual = {
        "decision_utc": str(t.get("signal_utc") or t["entry_utc"]),
        "market_conditions_at_decision": {k: _f(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v
                                          for k, v in regime_in.items() if k in ("direction", "vol", "vol_pct",
                                          "vol_change", "adx", "er", "ext_atr", "atr", "abnormal", "avail")},
        "price_action_evidence": (decision or {}).get("evidence_summary") or
                                 "no engine record for this bar (lab signal); regime indicators above",
        "strategy": t["strategy"],
        "engine_decision_at_signal": {k: (decision or {}).get(k) for k in ("engine", "policy")} if decision else
                                     "no journal record for this bar",
        "selection_reason": (decision or {}).get("why") or
                            f"{t['strategy']} signal on the closed {t.get('tf', 'H4')} bar while flat (one position, "
                            "first eligible E6 signal); fixed pre-registered parameters",
        "side": "BUY" if side == 1 else "SELL", "entry": _f(t["entry"], 2), "stop": _f(t["stop"], 2),
        "target": _f(t.get("target"), 2), "stop_distance_usd": _f(risk, 2),
        "costs_model": {"spread_entry_usd": _f(t.get("spread_entry", costs["spread_floor"]), 3),
                        "slippage_entry_usd": costs["slippage_entry"], "slippage_stop_usd": costs["slippage_stop"],
                        "swap_usd_per_0.01lot": sw, "fills": "model (no real fills exist)"},
        "exit": {"utc": str(t["exit_utc"]), "reason": t.get("reason"), "r": _f(t["r"]),
                 "r_after_swap": _f(t["r"] + sw / risk if risk else t["r"])},
        "scenarios": {k: {"taken": bool(v.get("taken")), "skip_reason": v.get("why") or None, "lots": v.get("lots"),
                          "pnl_usd": _f(v.get("pnl"), 2), "equity_after": _f(v.get("equity"), 2)}
                      for k, v in scenario_rows.items()},
    }
    diag = {"outcome": d.outcome, "decision_quality": d.decision_quality,
            "factors": [{"category": x.category, "code": x.code, "confidence": x.confidence, "hindsight": x.hindsight,
                         "evidence": x.evidence} for x in d.factors],
            "not_assessed": d.not_assessed, "rca": d.rca}
    cf = {k: {"r": _f(v), "delta_r": _f(v - t["r"]) if v is not None else None} for k, v in alternatives.items()}
    prev = None
    verdict = "NOT_A_LOSS"
    if loss:
        avoid = [c for c in pre_codes if c in avoidance_signs]
        caution = [c for c in pre_codes if c in caution_signs]
        exits = {k: alt_status.get(k, "NOT_TESTED") for k in ("BE_1R", "WIDE_1_5", "INVALIDATION_diag")}
        prev = {
            "A_recognisable_before_entry": {"answer": bool(avoid), "avoidance_grade_signs_present": avoid,
                                            "caution_signs_present": caution,
                                            "descriptive_factors_present": [c for c in pre_codes if c not in avoid + caution],
                                            "note": "only avoidance-grade signs (validated AND negative held-out "
                                                    "expectancy) make a loss recognisable"},
            "B_wait_would_avoid": {"answer": True, "saved_r": _f(-t["r"]),
                                   "but": "WAIT also removes winners; see G"},
            "C_better_validated_strategy": {"answer": False if not proven else None,
                                            "validated_strategies": list(proven) or "none PROVEN",
                                            "other_e6_signal_diagnostic": other_signal},
            "D_delayed_entry": cf.get("DELAY_1BAR"),
            "E_different_validated_exit": {"answer": any(s == "ACTIVE" for s in exits.values()),
                                           "exit_rule_status": exits,
                                           "replayed": {k: cf.get(k) for k in exits}},
            "F_normal_uncertainty": d.rca["6_normal_variance"],
            "G_cost_on_other_trades": {"forward_so_far": "filled by the pipeline after all trades",
                                       "history_2004_2026": alt_history},
        }
        if avoid or not d.rca["6_normal_variance"] and any(x.confidence == "HIGH" for x in d.factors if not x.hindsight):
            verdict = "POTENTIALLY_AVOIDABLE"
        elif d.rca["6_normal_variance"]:
            verdict = "UNAVOIDABLE_NORMAL_VARIANCE"
        elif any(x.category in ("D", "E") and x.hindsight and x.confidence == "HIGH" for x in d.factors):
            verdict = "EXECUTION_OR_GAP_IMPACT"          # e.g. price gapped through the stop: not knowable at entry
        else:
            verdict = "UNKNOWN"
    return {"id": t["tag"], "strategy": t["strategy"], "entry_utc": str(t["entry_utc"]), "exit_utc": str(t["exit_utc"]),
            "actual": actual, "diagnosis": diag, "preventability": prev,
            "counterfactual": {"label": "diagnostic replay on the same M1 path; not knowable at the decision time",
                               "alternatives": cf}, "verdict": verdict,
            "cause": ("UNKNOWN" if not loss or [x.code for x in d.factors] == ["UNKNOWN"] and loss else
                      [x.code for x in sorted(d.factors, key=lambda x: {"HIGH": 0, "MEDIUM": 1, "LOW": 2}[x.confidence])][:3])
            if loss else None}
