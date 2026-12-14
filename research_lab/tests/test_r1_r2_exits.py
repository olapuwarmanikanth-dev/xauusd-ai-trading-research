"""R1 (validated max_hold expiry in the live PAPER path) and R2 (per-strategy switch-off of the -0.5 R invalidation
exit for bos_choch H4 / ichimoku H4), operator-approved 2026-12-07."""

import json

import pandas as pd
import pytest

from agents.trader_agent import TraderAgent, replay
from tests.test_paper_continuous import make, m1_bars
from tests.test_step11_trader import SPEC, T0
from xr import config

EXP = T0 + pd.Timedelta(hours=10)                     # e.g. an H1 strategy, max_hold 10, signal close T0
PLAN = {"side": 1, "entry": 2000.2, "stop": 1990.0, "target": 2030.0, "strategy": "x H1", "tf": "H1",
        "max_hold": 10, "signal_close": str(T0), "expire": str(EXP)}


def opened(tmp_path, plan=PLAN, db=None):
    tr, de, br, db = make(tmp_path, db)
    br.quote(T0, 2000.0, 0.2)
    de.next = (plan, [])
    assert tr.cycle(T0, price=2000.2)["execution"]["ok"]
    return tr, de, br, db


def bars(start, n, px=2000.0, **over):
    b = m1_bars(start, n, px)
    for k, v in over.items():
        b[k] = v
    return b


def journal(db):
    return [json.loads(r["outcome_json"]) for r in db.query("SELECT outcome_json FROM trade_journal WHERE kind='closed'")]


def test_expires_at_close_of_first_bar_at_or_after_expiry_like_the_backtest(tmp_path):
    tr, de, br, db = opened(tmp_path)
    m1 = bars(T0, 10 * 60 + 5, px=2001.0)                       # flat path: no SL / TP
    replay(tr, SPEC, m1, 0.2)
    assert not br.positions()
    c = br.closed[-1]
    assert c["reason"] == "EXPIRE"
    assert c["time"] == EXP + pd.Timedelta(minutes=1)            # bar opened AT expiry, closed at its close
    assert c["exit"] == pytest.approx(2001.0 - 0.05)             # backtest: close - slippage_entry (BUY)
    assert tr.do_reconcile()["ok"]
    j = journal(db)
    assert len(j) == 1 and j[0]["reason"] == "EXPIRE"
    assert db.query("SELECT status FROM orders")[0]["status"] == "closed"


def test_expiry_never_fires_twice_and_not_before_expiry(tmp_path):
    tr, de, br, db = opened(tmp_path)
    replay(tr, SPEC, bars(T0, 10 * 60 - 1), 0.2)                # last bar opens 1 min before expiry
    assert br.positions()
    assert tr.expire_due(EXP - pd.Timedelta(minutes=1)) == []
    assert len(tr.expire_due(EXP)) == 1
    assert tr.expire_due(EXP) == [] and tr.expire_due(EXP + pd.Timedelta(hours=1)) == []
    replay(tr, SPEC, bars(EXP, 30), 0.2)
    assert len([c for c in br.closed if c["reason"] == "EXPIRE"]) == 1


def test_sl_and_tp_keep_priority_over_expiry(tmp_path):
    tr, de, br, db = opened(tmp_path)
    m1 = bars(T0, 10 * 60 + 1)
    m1.loc[m1.index[-1], "low"] = 1985.0                          # the expiry bar itself hits the stop
    replay(tr, SPEC, m1, 0.2)
    assert br.closed[-1]["reason"] == "SL" and not br.positions()
    tr2, de2, br2, db2 = opened(tmp_path / "b")
    m1 = bars(T0, 60)
    m1.loc[m1.index[30], "high"] = 2031.0                         # TP long before expiry
    replay(tr2, SPEC, m1, 0.2)
    assert br2.closed[-1]["reason"] == "TP"


def test_expiry_survives_restart_and_missed_bars_are_replayed(tmp_path):
    tr, de, br, db = opened(tmp_path)
    replay(tr, SPEC, bars(T0, 120), 0.2)
    tr.persist()
    db.close()
    from xr.db import DB
    tr2, de2, br2, db2 = make(tmp_path, DB(tmp_path / "t.sqlite"))   # "new process": expiry comes from the DB
    assert tr2.restore_broker() and br2.positions()
    m1 = bars(T0 + pd.Timedelta(minutes=120), 10 * 60)            # bars missed while down, through the expiry
    replay(tr2, SPEC, m1, 0.2)
    assert br2.closed[-1]["reason"] == "EXPIRE" and br2.closed[-1]["time"] == EXP + pd.Timedelta(minutes=1)
    assert tr2.do_reconcile()["ok"] and len(journal(db2)) == 1


def test_data_gap_or_market_closure_exits_on_first_bar_after_expiry(tmp_path):
    tr, de, br, db = opened(tmp_path)
    before = bars(T0, 9 * 60)                                    # data stops 1 h before expiry
    after = bars(EXP + pd.Timedelta(hours=3), 5, px=2003.0)       # resumes 3 h after it
    replay(tr, SPEC, pd.concat([before, after], ignore_index=True), 0.2)
    c = br.closed[-1]
    assert c["reason"] == "EXPIRE" and c["time"] == EXP + pd.Timedelta(hours=3, minutes=1)
    assert c["exit"] == pytest.approx(2003.0 - 0.05)


def test_sell_expiry_pays_spread_and_slippage_like_the_backtest(tmp_path):
    plan = {**PLAN, "side": -1, "entry": 2000.0, "stop": 2010.0, "target": 1970.0}
    tr, de, br, db = opened(tmp_path, plan)
    m1 = bars(T0, 10 * 60 + 1, px=1999.0)                         # spread 20 points = $0.20
    replay(tr, SPEC, m1, 0.2)
    assert br.closed[-1]["exit"] == pytest.approx(1999.0 + 0.20 + 0.05)


def test_position_without_stored_expiry_is_never_guessed_and_warned_once(tmp_path):
    legacy = {k: v for k, v in PLAN.items() if k not in ("tf", "max_hold", "signal_close", "expire")}
    tr, de, br, db = make(tmp_path)
    br.quote(T0, 2000.0, 0.2)
    dec = {"id": None, "plan": {**legacy, "lots": 0.01}, "evidence": {}}
    db.insert("decisions", ts_utc=str(T0), mode="paper", action="BUY", confidence=0.5, strategy="x H1",
              plan_json=dec["plan"], evidence_json={}, added_utc="x")
    dec["id"] = 1
    tr.reconciled = True
    assert tr.execute(dec, T0)["ok"]
    replay(tr, SPEC, bars(T0, 3 * 24 * 60), 0.2)                  # 3 days, far beyond any expiry
    assert br.positions()                                          # untouched: held to SL / TP only
    assert db.query("SELECT COUNT(*) n FROM risk_events WHERE rule='position_without_expiry'")[0]["n"] == 1


def test_r2_invalidation_switched_off_only_for_bos_choch_and_ichimoku(tmp_path):
    s = config.load()
    assert s.raw["exits"]["disabled_rules"] == {"bos_choch H4": ["invalidation"], "ichimoku H4": ["invalidation"]}
    t = TraderAgent(s, None, None, None, None, None)
    assert "invalidation" not in t.exit_rules["bos_choch H4"] and "invalidation" not in t.exit_rules["ichimoku H4"]
    raw = json.loads((s.root / "knowledge" / "exit_rules.json").read_text(encoding="utf-8"))
    assert raw["bos_choch H4"]["rules"]["invalidation"]["verdict"] == "ACCEPTED"   # study record untouched
    for name, d in raw.items():                                     # every other accepted rule still applies
        acc = [r for r, v in d["rules"].items() if v["verdict"] == "ACCEPTED"]
        if name not in ("bos_choch H4", "ichimoku H4"):
            assert t.exit_rules[name] == acc


class H1Store:
    def __init__(self, close):
        self.close = close

    def read(self, tf, start=None, end=None):
        t = pd.date_range(T0 - pd.Timedelta(hours=5), periods=5, freq="1h", tz="UTC").astype("datetime64[us, UTC]")
        return pd.DataFrame({"time": t, "close": self.close})


@pytest.mark.parametrize("strategy,expect_close", [("bos_choch H4", False), ("ichimoku H4", False),
                                                   ("other H1", True)])
def test_r2_manage_applies_the_minus_half_r_rule_only_where_still_enabled(tmp_path, strategy, expect_close):
    tr, de, br, db = opened(tmp_path, {**PLAN, "strategy": strategy})
    tr.store = H1Store(1994.0)                                      # H1 close at about -0.6 R
    tr.exit_rules = {**tr.exit_rules, "other H1": ["invalidation"]}  # a strategy that still has the rule
    acts = tr.manage(T0)
    assert bool(acts) is expect_close
    assert bool(br.positions()) is (not expect_close)
