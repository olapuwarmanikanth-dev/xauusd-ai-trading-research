"""Operator 2026-12-13: OLD SIGNAL info message (missed while the system was off; never traded, once) and the MT5 link
backoff (no terminal relaunch / UAC storm)."""

from types import SimpleNamespace as NS

import pandas as pd

from agents import trader_agent
from agents.trader_agent import link_backoff
from strategies import library
from tests.test_step11_trader import rig  # noqa: F401 - fixture
from xr import alerts

NOW = pd.Timestamp("2026-03-03 12:05", tz="UTC")


class H4Store:
    """300 closed H4 bars ending 2026-03-03 12:00 (last bar opens 08:00) plus a few M1 bars."""

    def read(self, tf, start=None, end=None):
        if tf == "M1":
            t = pd.date_range(NOW - pd.Timedelta(minutes=10), periods=5, freq="1min", tz="UTC")
            return pd.DataFrame({"time": t, "close": [2001.0] * 5})
        t = pd.date_range(end=pd.Timestamp("2026-03-03 08:00", tz="UTC"), periods=300, freq="4h")
        return pd.DataFrame({"time": t, "open": 2000.0, "high": 2001.0, "low": 1999.0, "close": 2000.0})


def _wire(tr, monkeypatch, signal_closes):
    tr.de.cfg = {"signal_max_age_minutes": 20}
    tr.de.store = H4Store()
    tr.de.eligible = lambda mode: [{"name": "ema_stack_pullback H4", "family": "ema_stack_pullback", "tf": "H4",
                                    "params": {"max_hold": 53}}]
    monkeypatch.setattr(library, "generate", lambda df, fam, p, tf: [
        NS(time=t, direction=1, stop=1990.0, target=2030.0) for t in signal_closes])
    sent = []
    monkeypatch.setattr(tr, "notify", lambda kind, payload, severity="INFO": sent.append((kind, payload, severity)))
    return sent


def test_backoff_sequence_capped_below_doctor_limit():
    assert [link_backoff(k) for k in range(0, 7)] == [1, 1, 2, 4, 8, 8, 8]


def test_no_gap_no_message(rig, monkeypatch):  # noqa: F811
    tr = rig[0]
    sent = _wire(tr, monkeypatch, [pd.Timestamp("2026-03-03 12:00", tz="UTC")])
    assert tr.report_old_signals(NOW, "2026-03-03 11:45:00+00:00") == 0     # evaluated up to 12:00 -> no gap
    assert tr.report_old_signals(NOW, None) == 0
    assert sent == []


def test_missed_signal_reported_once_never_traded(rig, monkeypatch):  # noqa: F811
    tr, de, br, db = rig
    missed = pd.Timestamp("2026-03-03 08:00", tz="UTC")
    sent = _wire(tr, monkeypatch, [missed, pd.Timestamp("2026-03-01 08:00", tz="UTC")])   # 2nd: older than 24 h
    assert tr.report_old_signals(NOW, "2026-03-03 04:00:00+00:00") == 1      # off 04:15 .. 12:05
    kind, payload, sev = sent[0]
    assert kind == "old_signal" and payload["signal_close"] == str(missed) and payload["side"] == 1
    assert payload["now"] == 2001.0 and sev == "WARNING"
    assert tr.report_old_signals(NOW, "2026-03-03 04:00:00+00:00") == 0      # once only
    assert len(sent) == 1 and br.positions() == []                           # info only: no order


def test_fresh_signal_left_to_the_normal_cycle(rig, monkeypatch):  # noqa: F811
    tr = rig[0]
    sent = _wire(tr, monkeypatch, [pd.Timestamp("2026-03-03 12:00", tz="UTC")])   # 5 min old -> cycle takes it
    assert tr.report_old_signals(NOW, "2026-03-03 04:00:00+00:00") == 0 and sent == []


def test_failure_never_raises(rig, monkeypatch):  # noqa: F811
    tr = rig[0]
    _wire(tr, monkeypatch, [])
    monkeypatch.setattr(library, "generate", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))
    assert tr.report_old_signals(NOW, "2026-03-03 04:00:00+00:00") == 0


def test_old_signal_message_text():
    txt = alerts.format_line({"ts_utc": "2026-03-03T12:05:00+00:00", "mode": "demo", "kind": "old_signal",
                              "severity": "WARNING", "strategy": "ema_stack_pullback H4", "side": -1,
                              "signal_close": "2026-03-03 08:00:00+00:00", "entry": 2000.0, "now": 1995.5,
                              "stop": 2010.0, "target": 1980.0})
    assert "(DEMO) OLD SIGNAL (missed while system was off) - XAUUSD SELL" in txt
    assert "Entry would have been ~2000.0, SL 2010.0" in txt and "Now: 1995.5" in txt
    assert "do NOT enter now" in txt


def test_loops_call_old_signal_and_backoff():
    src = open(trader_agent.__file__, encoding="utf-8").read()
    assert src.count("trader.report_old_signals(now, last_m15)") == 2
    assert src.count("time.sleep(sleep_s * link_backoff(link_fails))") == 2
