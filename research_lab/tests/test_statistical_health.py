"""SPRT strategy health (NEXT research copy, 2026-12-09)."""
import numpy as np
import pytest

from agents.statistical_health import SPRT, SPRTState, baseline, streak_rule


def _stream(mean, n, seed, p_win=0.38):
    """+k / -1 trades with the given mean R (k chosen so that p*k - (1-p) = mean)."""
    rng = np.random.default_rng(seed)
    k = (mean + (1 - p_win)) / p_win
    return np.where(rng.random(n) < p_win, k, -1.0)


def test_eight_losses_alone_do_not_prove_decay():
    t = SPRT(mu0=0.30, sigma=1.6, alpha=0.01)
    st, idx = t.run([-1.0] * 8)
    assert idx is None and st.verdict == "MONITOR"          # Q2 would fire here
    assert streak_rule([-1.0] * 8) == 7


def test_real_decay_is_detected_and_sticky():
    t = SPRT(mu0=0.30, sigma=1.6, alpha=0.01)
    st, idx = t.run(_stream(-0.30, 400, 1))
    assert idx is not None and st.verdict == "DECAY"
    st2 = t.step(st, 5.0)                                   # a big winner afterwards does not clear it
    assert st2.verdict == "DECAY"


def test_intact_edge_rarely_suspended():
    t = SPRT(mu0=0.30, sigma=1.6, alpha=0.01)
    fired = sum(t.run(_stream(0.30, 300, s))[1] is not None for s in range(200))
    assert fired / 200 <= 0.05


def test_no_edge_baseline_is_not_testable():
    t = SPRT(mu0=0.02, sigma=1.5)
    st, idx = t.run([-1.0] * 50)
    assert idx is None and st.verdict == "NOT_TESTABLE"


def test_outlier_is_clipped_and_steps_are_deterministic():
    t = SPRT(mu0=0.30, sigma=1.6)
    a = t.step(SPRTState(), 1000.0)
    b = t.step(SPRTState(), 6.0)
    assert a.llr == pytest.approx(b.llr)
    assert t.run([0.5, -1, 2.0])[0] == t.run([0.5, -1, 2.0])[0]


def test_baseline_and_bad_parameters():
    b = baseline([1, -1, 2, -1])
    assert b["n"] == 4 and b["mu0"] == pytest.approx(0.25)
    with pytest.raises(ValueError):
        SPRT(0.3, 1.0, alpha=0.6)
