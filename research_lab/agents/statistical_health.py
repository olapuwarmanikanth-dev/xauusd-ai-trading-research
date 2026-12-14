"""Statistical strategy health - "normal losing streak or lost edge?" (NEXT research copy, 2026-12-09).

Wald sequential probability ratio test (SPRT) on a strategy's realised R multiples, one trade at a time:
  H0  the edge is intact:  mean R = mu0  (baseline from evidence available BEFORE monitoring starts)
  H1  the edge is gone:    mean R = mu1  (default 0 = no edge)
Normal log-likelihood-ratio increment for one trade x (R clipped to [clip_lo, clip_hi] so one outlier cannot decide):
  ((x - mu0)^2 - (x - mu1)^2) / (2 sigma^2)  =  (x (mu1 - mu0) - (mu1^2 - mu0^2) / 2) / sigma^2
Boundaries: LLR >= ln((1 - beta) / alpha) -> DECAY (suspend);  LLR <= ln(beta / (1 - alpha)) -> H0 accepted, the
test restarts at 0 (continuous monitoring). alpha = probability of suspending an intact strategy per test cycle,
beta = probability of missing a decay of size mu0 - mu1.

Deterministic and stateless between calls (state is passed in / out), so replays are reproducible. This module only
REPORTS a verdict. Suspension authority stays with the HealthAgent / lifecycle; the account RiskEngine limits are
untouched. Q2 (8-loss streak) is kept as the control rule in research. It is not removed anywhere."""

from dataclasses import asdict, dataclass

import numpy as np


@dataclass
class SPRTState:
    llr: float = 0.0
    n: int = 0              # trades seen in total
    cycles_h0: int = 0      # times H0 was accepted and the test restarted
    verdict: str = "MONITOR"  # MONITOR | DECAY | NOT_TESTABLE


class SPRT:
    def __init__(self, mu0: float, sigma: float, mu1: float = 0.0, alpha: float = 0.01, beta: float = 0.20,
                 clip_lo: float = -1.5, clip_hi: float = 6.0, min_edge: float = 0.05):
        if not (0 < alpha < 0.5 and 0 < beta < 0.5):
            raise ValueError("alpha and beta must be in (0, 0.5)")
        self.mu0, self.mu1, self.alpha, self.beta = float(mu0), float(mu1), alpha, beta
        self.sigma = max(float(sigma), 1e-6)
        self.lo, self.hi = clip_lo, clip_hi
        self.upper, self.lower = np.log((1 - beta) / alpha), np.log(beta / (1 - alpha))
        self.testable = self.mu0 - self.mu1 >= min_edge   # a baseline with no edge cannot "lose" it

    def step(self, st: SPRTState, r: float) -> SPRTState:
        st = SPRTState(**asdict(st))
        st.n += 1
        if not self.testable:
            st.verdict = "NOT_TESTABLE"
            return st
        if st.verdict == "DECAY":            # sticky: only a revalidation (lifecycle) can clear it
            return st
        x = float(np.clip(r, self.lo, self.hi))
        st.llr += (x * (self.mu1 - self.mu0) - (self.mu1 ** 2 - self.mu0 ** 2) / 2) / self.sigma ** 2
        if st.llr >= self.upper:
            st.verdict = "DECAY"
        elif st.llr <= self.lower:
            st.llr, st.cycles_h0 = 0.0, st.cycles_h0 + 1
        return st

    def run(self, rs) -> tuple:
        """-> (final state, index of the trade that triggered DECAY or None)"""
        st = SPRTState()
        for i, r in enumerate(rs):
            st = self.step(st, r)
            if st.verdict == "DECAY":
                return st, i
        return st, None


def streak_rule(rs, k: int = 8):
    """The production Q2 control rule: index of the trade completing k consecutive losses, or None."""
    run = 0
    for i, r in enumerate(rs):
        run = run + 1 if r < 0 else 0
        if run >= k:
            return i
    return None


def baseline(rs, clip_lo: float = -1.5, clip_hi: float = 6.0) -> dict:
    x = np.clip(np.asarray(rs, float), clip_lo, clip_hi)
    return {"mu0": float(x.mean()), "sigma": float(x.std(ddof=1)) if len(x) > 1 else 1.0, "n": int(len(x))}
