import numpy as np
import pytest

from agents.health_agent import HealthAgent, spec_hash
from xr.db import DB


class S:
    raw = {}


@pytest.fixture
def ha(tmp_path):
    return HealthAgent(S(), DB(tmp_path / "t.sqlite"))


BASE = {"exp_r": 0.2, "max_dd_r": 6.0}


def test_healthy_strategy_stays_active(ha):
    r = np.tile([1.5, -1.0, 1.0, -1.0, 0.5], 8)
    assert ha.update("s", r, BASE)["state"] == "ACTIVE"
    assert ha.state("s") == "ACTIVE"


def test_small_sample_never_triggers_decay(ha):
    assert ha.evaluate([-1.0] * 5, BASE)["state"] == "ACTIVE"


def test_loss_streak_and_drawdown_quarantine(ha):
    assert ha.evaluate([1.0] * 5 + [-1.0] * 8, BASE)["state"] == "QUARANTINED"
    res = ha.evaluate([1, -1, -1, 1, -1, -1, -1, 1, -1, -1, -1, -1, 1, -1, -1], {"max_dd_r": 4.0})
    assert res["state"] == "QUARANTINED" and any(x.startswith("Q1") for x in res["reasons"])


def test_decay_and_watch(ha):
    rng = np.random.default_rng(1)
    bad = rng.normal(-0.6, 0.8, 40)
    assert ha.evaluate(bad, {"exp_r": 0.2})["state"] == "QUARANTINED"
    weak = np.tile([1.0, -1.0, -0.6, 0.4], 10)                  # mean -0.05, below the 0.2 baseline but not decayed
    out = ha.evaluate(weak, {"exp_r": 0.2})
    assert out["state"] in ("WATCH", "ACTIVE") and out["state"] != "QUARANTINED"


def test_parameter_drift_quarantines(ha):
    v = spec_hash({"fast": 10})
    assert ha.evaluate([1.0], BASE, spec={"fast": 12}, validated_hash=v)["state"] == "QUARANTINED"
    assert ha.evaluate([1.0], BASE, spec={"fast": 10}, validated_hash=v)["state"] == "ACTIVE"


def test_quarantine_sticks_until_revalidated_and_history_is_kept(ha):
    ha.update("s", [-1.0] * 8, BASE)
    assert ha.state("s") == "QUARANTINED"
    ha.update("s", [1.0] * 30, BASE)                              # good trades alone do not lift it
    assert ha.state("s") == "QUARANTINED"
    assert ha.reactivate("s", {"passed": True, "data_end": "2000-01-01"}) is False   # old data refused
    assert ha.reactivate("s", {"passed": True, "data_end": "2999-01-01"}) is True
    assert ha.state("s") == "ACTIVE"
    assert len(ha.history("s")) >= 4                              # append-only history


def test_regime_cell_disabled(ha):
    r = np.r_[np.full(20, -0.8), np.tile([1.5, -1.0], 15)]
    cells = ["up/high"] * 20 + ["down/mid"] * 30
    assert ha.evaluate(r, BASE, cells=cells)["stats"]["disabled_cells"] == ["up/high"]


def test_q2_loss_streak_can_be_disabled(tmp_path):
    class Off:
        raw = {"health": {"max_streak": 0}}
    h = HealthAgent(Off(), DB(tmp_path / "off.sqlite"))
    res = h.evaluate([1.0] * 5 + [-1.0] * 8, BASE)            # 8 in a row: Q2 is off, Q1 (8 R < 1.5 x 6 R) not hit
    assert res["state"] == "ACTIVE" and not any(x.startswith("Q2") for x in res["reasons"])
    big = h.evaluate([1.0] * 5 + [-1.0] * 10, BASE)           # Q1 drawdown still guards: 10 R > 9 R
    assert big["state"] == "QUARANTINED" and any(x.startswith("Q1") for x in big["reasons"])
