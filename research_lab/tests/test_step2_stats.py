"""Step 2 (2026-12-07): edge-proof statistics and gate logic."""

import numpy as np

from xr.stats import bootstrap_ci, deflated_sharpe, expected_max_sr, pbo_cscv, profit_factor


def test_luck_benchmark_grows_with_trials():
    assert expected_max_sr(10000, 0.01) > expected_max_sr(100, 0.01) > expected_max_sr(2, 0.01)


def test_pure_noise_is_not_proven_and_strong_edge_is():
    rng = np.random.default_rng(3)
    noise = rng.normal(0.0, 1.0, 500)
    edge = rng.normal(0.6, 1.0, 500)
    assert deflated_sharpe(noise, 4300, 0.007)["dsr"] < 0.95
    assert deflated_sharpe(edge, 4300, 0.007)["dsr"] > 0.95


def test_bootstrap_ci_brackets_the_mean_and_needs_samples():
    r = np.random.default_rng(4).normal(0.2, 1.0, 400)
    ci = bootstrap_ci(r)
    assert ci["lo"] < r.mean() < ci["hi"]
    assert bootstrap_ci(r[:5])["lo"] is None
    assert profit_factor([1, -1, 2]) == 3.0


def test_pbo_high_for_noise_low_for_a_real_winner():
    rng = np.random.default_rng(5)
    noise = rng.normal(0, 1, (160, 20))
    assert pbo_cscv(noise)["pbo"] > 0.25
    real = noise.copy()
    real[:, 0] += 1.0                                   # one configuration with a persistent edge
    assert pbo_cscv(real)["pbo"] < 0.1


def test_proof_never_passes_without_base_validation(monkeypatch):
    from agents import proof_agent as pa
    agent = pa.ProofAgent.__new__(pa.ProofAgent)
    agent.cfg = dict(pa.DEFAULTS)
    import pandas as pd
    t = pd.date_range("2014-01-01", periods=400, freq="10D", tz="UTC")
    tr = pd.DataFrame({"entry_utc": t, "exit_utc": t + pd.Timedelta(days=1), "r": 1.0, "r_net": 1.0,
                       "direction": 1, "entry": 100.0, "stop": 99.0, "target": 102.0})
    agent.s = type("S", (), {"__getitem__": lambda self, k: {"start_balance": 500.0}})()

    class Lab:
        def split_of(self, x):
            return pd.Series(np.where(x < pd.Timestamp("2022-01-01", tz="UTC"), "train",
                                      np.where(x < pd.Timestamp("2026-01-01", tz="UTC"), "oos", "forward")), index=x.index)
    agent.lab = Lab()
    monkeypatch.setattr(agent, "base_passed", lambda *a: False, raising=False)
    monkeypatch.setattr(agent, "split_trades", lambda c, **k: tr.assign(split=Lab().split_of(tr.entry_utc)),
                        raising=False)
    rows = []
    agent.db = type("D", (), {"insert": lambda self, *a, **k: rows.append(k)})()
    rec = agent.prove({"family": "x", "tf": "H4", "params": {}}, 4300, 0.007)
    assert rec["passed"] is False and rec["stopped_at"] == "base_validation"
    assert "random_entry" not in rec["checks"]           # expensive gates never run for base failures
    assert rows and rows[0]["passed"] == 0
