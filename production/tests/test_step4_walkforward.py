"""Step 4 (2026-12-07): nested walk-forward - fitting never sees the test window or locked data."""

from tests.test_phase2_8 import env  # noqa: F401
from agents.walkforward_agent import WalkForwardAgent


def test_nested_walk_forward_windows_are_chronological_and_never_fit_on_test(env):  # noqa: F811
    s, db, st = env
    s.raw["walkforward"] = {"first_test": "2021-02-01", "step_months": 1, "trials": 3, "inner_share": 0.75}
    wf = WalkForwardAgent(s, db)
    fits = []
    real = wf.opt.optimize

    def spy(family, tf, n, a, b):
        fits.append((a, b))
        return real(family, tf, n, a, b)
    wf.opt.optimize = spy
    out = wf.run("ema_cross", "H1")
    rows = db.query("SELECT window, fit_start, fit_end, test_start, test_end FROM walkforward_runs "
                    "WHERE family='ema_cross' AND tf='H1' ORDER BY id")
    assert [r["window"] for r in rows] == ["wf2021-02", "wf2021-03"]
    for (a, b), r in zip(fits, rows):
        assert str(b)[:10] < r["test_start"]                    # inner fit ends before the test window
        assert r["fit_end"] == r["test_start"]
    assert rows[-1]["test_end"] == "2021-03-08"                 # stops at the lock (oos start)
    assert len(out["years"]) == 2


def test_final_oos_view_is_recorded_each_time(env):  # noqa: F811
    s, db, st = env
    s.raw["walkforward"] = {"first_test": "2021-02-01", "step_months": 1, "trials": 3, "inner_share": 0.75}
    wf = WalkForwardAgent(s, db)
    a = wf.final_oos("ema_cross", "H1")
    b = wf.final_oos("ema_cross", "H1")
    assert b["locked_result"]["previous_views"] == a["locked_result"]["previous_views"] + 1
