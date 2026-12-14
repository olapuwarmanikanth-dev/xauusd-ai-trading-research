"""2026-12-14 operator: ONLY the best combo (sr_break_retest H4 confirmed by ema_stack_pullback H4 in a same-direction
position) trades on DEMO; PAPER trade lines and the personal setup are not sent to Telegram."""

import pandas as pd

from agents.decision_engine import DecisionEngine
from strategies import library
from tests.test_demo_trader import settings
from xr import alerts, config


def demo_settings(tmp_path):
    s = settings(tmp_path, allow=("sr_break_retest H4",))
    s.raw["execution"]["demo_combos"] = {"sr_break_retest H4": "ema_stack_pullback H4"}
    return s


class NoLab:
    def candidates(self):
        return [{"family": "ema_stack_pullback", "tf": "H4", "params": {"max_hold": 53}, "n": 9}]


def test_demo_eligible_is_only_the_combo_with_default_params(tmp_path, monkeypatch):
    import agents.regime_lab as rl
    monkeypatch.setattr(rl, "RegimeLab", lambda s, db: NoLab())
    de = DecisionEngine(demo_settings(tmp_path), None, None, None)
    c = de.eligible("demo")
    assert [x["name"] for x in c] == ["sr_break_retest H4"]
    assert c[0]["confirm"] == "ema_stack_pullback H4" and c[0]["status"] == "DEMO_ALLOWLIST"
    assert c[0]["params"] == library.DEFAULTS["sr_break_retest"]          # the study's params, not a tuned set
    assert de.combos("paper") == {}


def test_signal_dropped_when_confirm_is_not_in_position(tmp_path, monkeypatch):
    de = DecisionEngine(demo_settings(tmp_path), None, None, None)
    t = pd.date_range("2026-01-01", periods=300, freq="4h", tz="UTC")
    df = pd.DataFrame({"time": t, "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0})

    class St:
        now = t[-1] + pd.Timedelta(hours=4) + pd.Timedelta(minutes=1)
        def read(self, tf, start=None, end=None): return df

    class O:
        time, direction, stop, target, expire = t[-1] + pd.Timedelta(hours=4), 1, 0.5, 2.0, None
    monkeypatch.setattr(library, "generate", lambda *a, **k: [O()])
    cand = [{"family": "sr_break_retest", "tf": "H4", "params": dict(library.DEFAULTS["sr_break_retest"]),
             "name": "sr_break_retest H4", "status": "DEMO_ALLOWLIST", "confirm": "ema_stack_pullback H4"}]
    monkeypatch.setattr(de, "confirm_in_position", lambda st, c, side, at=None: False)
    assert de.signals(St(), cand) == [] and "not in a same-direction position" in de.blocked["sr_break_retest H4"]
    monkeypatch.setattr(de, "confirm_in_position", lambda st, c, side, at=None: True)
    out = de.signals(St(), cand)
    assert len(out) == 1 and out[0]["side"] == 1 and out[0]["strategy"] == "sr_break_retest H4"


def test_confirm_fails_closed_on_bad_data(tmp_path):
    de = DecisionEngine(demo_settings(tmp_path), None, None, None)

    class Bad:
        now = pd.Timestamp("2026-01-01", tz="UTC")
        def read(self, *a, **k): raise OSError("store down")
    assert de.confirm_in_position(Bad(), "ema_stack_pullback H4", 1) is False


def test_telegram_only_demo_trades_paper_lines_stay_local():
    base = {"ts_utc": "2026-12-14T10:00:00+00:00", "severity": "INFO", "strategy": "sr_break_retest H4", "side": 1}
    assert alerts.telegram_wanted({**base, "kind": "opened", "mode": "demo"})
    assert not alerts.telegram_wanted({**base, "kind": "opened", "mode": "paper"})
    assert not alerts.telegram_wanted({**base, "kind": "closed", "mode": "paper"})
    assert "SR-RETEST + ESP H4 (DEMO) NEW TRADE - XAUUSD BUY" in alerts.format_line({**base, "kind": "opened", "mode": "demo"})


def test_live_settings_select_only_the_combo_and_personal_setup_off():
    s = config.load()
    ex = s.raw["execution"]
    assert ex["demo_strategies"] == ["sr_break_retest H4"]
    assert ex["demo_combos"] == {"sr_break_retest H4": "ema_stack_pullback H4"}
    assert s.raw["personal_setup"]["enabled"] is False
