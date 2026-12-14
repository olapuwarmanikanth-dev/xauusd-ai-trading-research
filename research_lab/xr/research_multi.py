"""RESEARCH-ONLY multi-position risk engine for the historical replay (NEXT copy, 2026-12-09). Never used by the
production paper/DEMO trader: xr/risk.py and its ABSOLUTE ceilings (max_open_positions = 1) are unchanged.

Pre-registered experiment E7 (FINAL_RECOMMENDATION.md): E6 strategies, up to 3 open positions (any direction), and a
portfolio heat cap - a new position is rejected when (open stop risk + its own stop risk) > heat_pct % of equity.
The heat cap applies only while at least one position is open (same rule as the lab study where X = 5 % was chosen on
TRAIN). Every other RiskEngine rule (halts, spread, news window, stop side, margin, evidence-mode minimum lot) is
inherited unchanged."""

import dataclasses

from xr.risk import Approval, RiskEngine


class MultiPositionRiskEngine(RiskEngine):
    def __init__(self, settings, spec, db=None, control_dir=None, mode="paper", max_open=3, heat_pct=5.0):
        super().__init__(settings, spec, db, control_dir=control_dir, mode=mode)
        if not 1 <= int(max_open) <= 3:
            raise ValueError("research multi-position replay allows at most 3 legs")
        # research simulation only: bypasses the production ceiling of 1 open position, never written to settings
        self.limits = dataclasses.replace(self.limits, max_open_positions=int(max_open))
        self.heat_pct = float(heat_pct)

    def approve(self, plan, s, news_times=()):
        a = super().approve(plan, s, news_times)
        if not a.ok or s.open_positions == 0:
            return a
        if (s.open_risk_usd + a.risk_usd) > s.equity * self.heat_pct / 100.0 + 1e-9:
            self._event("rejected", "WARN", {"plan": plan, "reasons": ["heat_cap"]}, s.now)
            return Approval(False, 0.0, 0.0, ("heat_cap",))
        return a
