"""PAPER SHADOW forward test (operator 2026-12-14): study rules, log only, never raises into the trader."""
import types

import pandas as pd

from agents import shadow_forward as S


def T(rows):
    d = pd.DataFrame(rows, columns=["entry_utc", "exit_utc", "direction", "r_net"])
    d["entry_utc"] = pd.to_datetime(d.entry_utc, utc=True)
    d["exit_utc"] = pd.to_datetime(d.exit_utc, utc=True)
    return d


def test_combo_filter_matches_study_rule():
    a = T([("2026-12-14 04:00", "2026-12-14 12:00", 1, 1.0),     # B long open since 00:00 -> kept
           ("2026-12-15 04:00", "2026-12-15 08:00", 1, -1.0),    # B closed at 02:00 -> dropped
           ("2026-12-16 04:00", "2026-12-16 08:00", 1, 2.0)])    # B short open -> wrong direction -> dropped
    b = T([("2026-12-14 00:00", "2026-12-14 20:00", 1, 0.0),
           ("2026-12-15 00:00", "2026-12-15 02:00", 1, 0.0),
           ("2026-12-16 00:00", "2026-12-16 20:00", -1, 0.0)])
    k = S.combo_filter(a, b)
    assert list(k.r_net) == [1.0]


def test_combo_same_bar_confirm_counts():
    a = T([("2026-12-14 04:00", "2026-12-14 12:00", -1, 1.0)])
    b = T([("2026-12-14 04:00", "2026-12-14 10:00", -1, 0.0)])     # entered on the same bar (<=)
    assert len(S.combo_filter(a, b)) == 1


def test_one_position_skips_overlap():
    t = T([("2026-12-14 04:00", "2026-12-14 12:00", 1, 1.0),
           ("2026-12-14 08:00", "2026-12-14 16:00", 1, 5.0),     # overlaps the first -> skipped
           ("2026-12-14 12:00", "2026-12-14 16:00", -1, -1.0)])  # starts exactly at the exit -> taken
    assert list(S.one_position(t).r_net) == [1.0, -1.0]


def test_bias_filter_uses_last_closed_bias():
    a = T([("2026-12-14 05:30", "2026-12-14 09:00", 1, 1.0), ("2026-12-14 06:30", "2026-12-14 09:00", 1, 2.0)])
    bt = pd.DataFrame({"avail": pd.to_datetime(["2026-12-14 05:00", "2026-12-14 06:00"], utc=True), "bias": [1, 0]})
    assert list(S.bias_filter(a, bt).r_net) == [1.0]


def _sh(tmp_path, cfg, h4_times):
    s = types.SimpleNamespace(raw={"shadow": cfg}, root=tmp_path, path=lambda k: tmp_path)
    store = types.SimpleNamespace(read=lambda tf, *a, **k: pd.DataFrame({"time": pd.to_datetime(h4_times, utc=True)}))
    return S.ShadowForward(s, store=store)


def test_disabled_and_before_start(tmp_path):
    assert _sh(tmp_path, {"enabled": False}, []).maybe_update() == {"skipped": "disabled"}
    sh = _sh(tmp_path, {"enabled": True, "start": "2030-01-01T00:00:00Z"}, [])
    assert sh.maybe_update(pd.Timestamp("2026-12-14 10:00", tz="UTC")) == {"skipped": "before start"}


def test_runs_once_per_h4_bar_and_never_raises(tmp_path):
    sh = _sh(tmp_path, {"enabled": True, "start": "2026-12-14T00:00:00Z"}, ["2026-12-14 04:00"])
    calls = []
    sh.update = lambda now: calls.append(now) or {"updated": str(now)}
    now = pd.Timestamp("2026-12-14 08:05", tz="UTC")
    assert "updated" in sh.maybe_update(now)
    assert sh.maybe_update(now + pd.Timedelta(minutes=15)) == {"skipped": "no new H4 bar"}
    assert len(calls) == 1

    def boom(now):
        raise RuntimeError("x")
    sh2 = _sh(tmp_path / "b", {"enabled": True, "start": "2026-12-14T00:00:00Z"}, ["2026-12-14 08:00"])
    sh2.update = boom
    assert "error" in sh2.maybe_update(pd.Timestamp("2026-12-14 12:05", tz="UTC"))


def test_settings_candidates_are_library_families():
    from strategies import library
    from xr import config
    cfg = config.load().raw["shadow"]
    assert cfg["enabled"] is True and len(cfg["candidates"]) == 4
    for n in cfg["candidates"]:
        spec, tf = n.rsplit(" ", 1)
        assert tf == "H4" and all(f in library.FAMILIES for f in spec.split("|"))


def test_summary_and_markdown(tmp_path):
    t = T([("2026-12-14 04:00", "2026-12-14 12:00", 1, 1.5), ("2026-12-15 04:00", "2026-12-15 12:00", -1, -1.0)])
    t["strategy"], t["status"] = "atr_breakout H4", ["CLOSED", "OPEN"]
    for c, v in (("entry", 1.0), ("exit", 2.0), ("stop", 0.5), ("reason", "TP")):
        t[c] = v
    s = S.ShadowForward.summarize(t, ["atr_breakout H4", "macd_cross H4"])
    assert s["atr_breakout H4"] == {"closed": 1, "open": 1, "wins": 1, "R": 1.5, "usd_1pct": 150.0, "pf": None,
                                    "mean_R": 1.5}
    assert s["macd_cross H4"]["closed"] == 0
    sh = _sh(tmp_path, {"enabled": True}, [])
    md = sh.markdown(t, s, pd.Timestamp("2026-12-15 12:00", tz="UTC"))
    assert "running" in md and "POST-HOC" in md
