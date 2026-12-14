"""[PERSONAL SETUP] (operator 2026-12-13): daily-open +/-10 rule on the DEMO account. FAKE MetaTrader5 only - no
terminal, no account, no order leaves the machine."""

from types import SimpleNamespace as NS

import numpy as np
import pandas as pd

from agents.personal_setup import PersonalSetup, run_personal
from execution.demo_broker import MAGIC, PERSONAL_MAGIC, DemoBroker
from tests.test_demo_trader import SPEC, FakeMT5, settings
from xr import alerts


def server_epoch(s):                         # MT5 stamps ticks / bars with SERVER wall time as epoch
    return int(pd.Timestamp(s).timestamp())


class FakeMT5P(FakeMT5):
    TIMEFRAME_D1 = 16408

    def __init__(self):
        super().__init__()
        self.bid, self.spread, self.now, self.level, self.day = 3950.0, 0.2, "2026-12-14 10:00", 3950.0, "2026-12-14"
        self._t = 100

    def symbol_info_tick(self, s):
        return NS(bid=self.bid, ask=round(self.bid + self.spread, 2), time=server_epoch(self.now))

    def copy_rates_from_pos(self, s, tf, a, n):
        return np.array([(server_epoch(self.day), self.level)], dtype=[("time", "i8"), ("open", "f8")])

    def order_send(self, req):
        self.sent.append(req)
        if req.get("position"):                                    # a close
            self.pos = [p for p in self.pos if p.ticket != req["position"]]
            return NS(retcode=10009, volume=req["volume"], price=req["price"], order=req["position"], comment="done")
        self._t += 1
        self.pos.append(NS(ticket=self._t, comment=req["comment"], type=req["type"], volume=req["volume"],
                           price_open=req["price"], sl=req["sl"], tp=req["tp"], time=server_epoch(self.now), swap=0.0,
                           profit=0.0, magic=req["magic"]))
        return NS(retcode=10009, volume=req["volume"], price=req["price"], order=self._t, comment="done")


def rig(tmp_path, **cfg):
    s = settings(tmp_path)
    s.raw["personal_setup"] = {"enabled": True, **cfg}
    m = FakeMT5P()
    b = DemoBroker(s, SPEC, mt5=m, magic=PERSONAL_MAGIC)
    msgs = []
    ps = PersonalSetup(s, b, notify=lambda k, p, sev="INFO": msgs.append((k, p)))
    return ps, m, msgs


def test_buy_at_open_plus_10_with_sl_at_open(tmp_path):
    ps, m, msgs = rig(tmp_path)
    assert ps.step()["action"] in ("watching", "armed")
    m.bid = 3960.0
    r = ps.step()
    assert r["action"] == "opened" and r["side"] == 1
    req = m.sent[-1]
    assert req["type"] == m.ORDER_TYPE_BUY and req["sl"] == 3950.0 and req["volume"] == 0.01
    assert req["magic"] == PERSONAL_MAGIC and req["tp"] == 0.0
    assert msgs[-1][0] == "personal_opened" and msgs[-1][1]["stop"] == 3950.0


def test_sell_at_open_minus_10(tmp_path):
    ps, m, _ = rig(tmp_path)
    ps.step()
    m.bid = 3940.0
    assert ps.step()["side"] == -1
    assert m.sent[-1]["type"] == m.ORDER_TYPE_SELL and m.sent[-1]["sl"] == 3950.0


def test_only_one_trade_at_a_time(tmp_path):
    ps, m, _ = rig(tmp_path)
    ps.step()
    m.bid = 3960.0
    ps.step()
    m.bid = 3939.0                                                # sell trigger while the buy is still open
    assert ps.step()["action"] == "holding"
    assert len(m.sent) == 1


def test_reentry_only_after_price_is_back_in_the_band(tmp_path):
    ps, m, msgs = rig(tmp_path)
    ps.step()
    m.bid = 3960.0
    ps.step()
    m.pos = []                                                    # SL hit at the broker (history not yet visible)
    m.bid = 3950.0
    for _ in range(12):                                           # waits for the close record (~1 min), then reports
        ps.step()
    m.bid = 3938.0                                                # fast drop right after the SL: armed at once
    assert ps.step()["action"] == "opened"
    assert m.sent[-1]["comment"].endswith("-2") and m.sent[-1]["type"] == m.ORDER_TYPE_SELL


def test_late_trigger_is_skipped_not_chased(tmp_path):
    ps, m, _ = rig(tmp_path)
    ps.step()
    m.bid = 3981.0                                                # $21 past the trigger (> max_entry_slip 20)
    assert ps.step()["action"] == "skipped_late"
    assert not m.sent


def test_day_end_closes_the_trade(tmp_path):
    ps, m, msgs = rig(tmp_path)
    ps.step()
    m.bid = 3960.0
    ps.step()
    m.now, m.bid = "2026-12-14 22:55", 3971.0
    assert ps.step()["action"] == "day_end_close"
    assert m.sent[-1]["position"] and not m.pos
    k, p = msgs[-1]
    assert k == "personal_closed" and p["reason"] == "day_end" and p["exit"] == 3971.0


def test_no_entry_late_in_day_or_stale_day(tmp_path):
    ps, m, _ = rig(tmp_path)
    ps.step()
    m.bid, m.now = 3960.0, "2026-12-14 22:51"
    assert ps.step()["action"] == "no_entry_window"
    m.now = "2026-12-19 12:00"                    # Saturday: D1 bar is still Friday's
    assert ps.step()["action"] == "no_entry_window"
    assert not m.sent


def test_sl_close_reported_from_history(tmp_path):
    ps, m, msgs = rig(tmp_path)
    ps.step()
    m.bid = 3960.0
    ps.step()
    t = m.pos[0].ticket
    m.pos = []
    m.deals = [NS(entry=0, position_id=t, comment="PS-20261214-1", price=3960.2, profit=0.0, reason=0,
                  magic=PERSONAL_MAGIC, type=0, time=server_epoch(m.now), time_msc=0, volume=0.01, swap=0.0,
                  commission=0.0, fee=0.0, symbol="XAUUSD"),
               NS(entry=1, position_id=t, comment="", price=3950.0, profit=-10.2, reason=4, magic=PERSONAL_MAGIC,
                  type=1, time=server_epoch(m.now), time_msc=1, volume=0.01, swap=0.0, commission=0.0, fee=0.0,
                  symbol="XAUUSD")]
    m.bid = 3951.0
    ps.step()
    k, p = next(x for x in msgs if x[0] == "personal_closed")
    assert p["reason"] == "SL" and p["pnl_usd"] == -10.2 and p["exit"] == 3950.0


def test_emergency_stop_flattens(tmp_path):
    ps, m, _ = rig(tmp_path)
    ps.step()
    m.bid = 3960.0
    ps.step()
    assert ps.step(emergency=True)["action"] == "emergency_flat" and not m.pos


def test_esp_book_ignores_personal_positions_and_pnl(tmp_path):
    s = settings(tmp_path)
    m = FakeMT5P()
    esp = DemoBroker(s, SPEC, mt5=m)
    assert esp.magic == MAGIC
    m.pos = [NS(ticket=7, comment="PS-1", type=0, volume=0.01, price_open=3960.0, sl=3950.0, tp=0.0,
                time=server_epoch(m.now), swap=-0.1, profit=-4.0, magic=PERSONAL_MAGIC)]
    m.deals = [NS(entry=1, position_id=5, comment="", price=3950.0, profit=-10.0, reason=4, magic=PERSONAL_MAGIC,
                  type=1, time=0, time_msc=0, volume=0.01, swap=0.0, commission=0.0, fee=0.0, symbol="XAUUSD")]
    m.balance = 100000.0
    acc = esp.account()
    assert esp.positions() == []
    assert acc["balance"] == 100010.0 and acc["equity"] == 100014.1      # personal -10 realized, -4.1 floating removed
    assert acc["personal_excluded_usd"] == -14.1
    m.history_deals_get = lambda a, b: None                               # unknown personal book -> fail closed
    assert esp.account()["connected"] is False


def test_message_texts():
    o = alerts.format_line({"kind": "personal_opened", "mode": "demo", "severity": "INFO", "ts_utc": "2026-12-14T10:00",
                            "side": 1, "fill": 3960.2, "stop": 3950.0, "trigger": 3960.0, "level": 3950.0, "lots": 0.01})
    assert "[PERSONAL SETUP] NEW TRADE - XAUUSD BUY (DEMO" in o and "Entry: 3960.2" in o and "SL: 3950.0" in o and "MT5 chart time: 2026.12.14 12:00" in o
    c = alerts.format_line({"kind": "personal_closed", "mode": "demo", "severity": "INFO", "ts_utc": "2026-12-14T10:00",
                            "side": -1, "entry": 3940.0, "exit": 3950.0, "reason": "SL", "pnl_usd": -10.2})
    assert "[PERSONAL SETUP] TRADE CLOSED - XAUUSD SELL" in c and "P/L: -$10.20" in c and "SL hit" in c


def test_disabled_never_starts(tmp_path):
    s = settings(tmp_path)
    s.raw["personal_setup"] = {"enabled": False}
    assert "error" in run_personal(s, cycles=1, mt5=FakeMT5P())


def test_loop_runs_and_stops(tmp_path):
    s = settings(tmp_path)
    s.raw["personal_setup"] = {"enabled": True, "poll_s": 0}
    (tmp_path / "data" / "context").mkdir(parents=True)
    (tmp_path / "data" / "context" / "broker_spec.json").write_text(__import__("json").dumps(SPEC))
    m = FakeMT5P()
    assert run_personal(s, cycles=2, mt5=m) == {"cycles": 2}
    (tmp_path / "control").mkdir(exist_ok=True)
    (tmp_path / "control" / "PERSONAL_STOP").write_text("x")
    assert run_personal(s, cycles=5, mt5=m) == {"cycles": 1}


def test_wide_spread_does_not_block_entry(tmp_path):            # operator 2026-12-13: spread rule removed
    ps, m, _ = rig(tmp_path)
    ps.step()
    m.bid, m.spread = 3960.0, 1.5
    assert ps.step()["action"] == "opened"


def test_next_trade_waits_until_the_sl_close_is_reported(tmp_path):     # audit 2026-12-13
    ps, m, msgs = rig(tmp_path)
    ps.step()
    m.bid = 3960.0
    ps.step()
    m.pos = []                                                    # SL hit, history not visible yet
    m.bid = 3950.5
    assert ps.step()["action"] == "awaiting_close_record"
    for _ in range(11):
        ps.step()
    assert any(k == "personal_closed" for k, _ in msgs)           # reported after ~1 min even without P/L
    assert ps.step()["action"] == "watching"                     # armed again after the SL report
    m.bid = 3960.0
    assert ps.step()["action"] == "opened"
