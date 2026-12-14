"""Final paper phase (2026-12-07/08): duplicate signals, invalid data, legacy position, paper evidence statistics."""

import json

import numpy as np
import pandas as pd
import pytest

from agents.decision_engine import invalid_bars
from agents.trader_agent import EXEC_MODEL, replay
from tests.test_paper_continuous import make, m1_bars
from tests.test_r1_r2_exits import PLAN, T0, bars, opened
from tests.test_step11_trader import SPEC
from xr.db import DB


def test_same_strategy_signal_bar_is_never_traded_twice(tmp_path):
    tr, de, br, db = opened(tmp_path)
    replay(tr, SPEC, bars(T0, 3, px=1985.0), 0.2)                  # stopped out quickly
    tr.do_reconcile()
    de.next = (PLAN, [])                                            # same signal bar seen again next M15 cycle
    out = tr.cycle(T0 + pd.Timedelta(minutes=15), price=2000.2)
    assert "duplicate signal" in out["execution"]["reason"]
    assert db.query("SELECT COUNT(*) n FROM orders WHERE status IN ('open','submitted')")[0]["n"] == 0


def test_new_orders_carry_the_parity_exec_model_and_entry_costs(tmp_path):
    tr, de, br, db = opened(tmp_path)
    det = json.loads(db.query("SELECT detail_json FROM orders")[0]["detail_json"])
    assert det["exec_model"] == EXEC_MODEL and det["evidence_valid"] is True
    o = json.loads(db.query("SELECT outcome_json FROM trade_journal WHERE kind='opened'")[0]["outcome_json"])
    assert {"planned_entry", "slippage", "spread", "fill"} <= set(o)


def test_invalid_market_data_is_detected():
    t = pd.date_range("2026-03-02", periods=50, freq="1h", tz="UTC")
    good = pd.DataFrame({"time": t, "open": 2000.0, "high": 2001.0, "low": 1999.0, "close": 2000.5})
    assert invalid_bars({"H1": good}, 2000.4) == []
    nan = good.copy(); nan.loc[10, "close"] = np.nan
    ohlc = good.copy(); ohlc.loc[5, "high"] = 1990.0
    dup = pd.concat([good, good.tail(1)], ignore_index=True)
    assert invalid_bars({"H1": nan}) and invalid_bars({"H1": ohlc}) and invalid_bars({"H1": dup})
    assert invalid_bars({"H1": good}, float("nan")) and invalid_bars({"H1": good}, 2500.0) and invalid_bars({"H1": good}, -1)


def test_legacy_position_warned_once_even_across_restarts_and_never_closed_by_time(tmp_path):
    legacy = {k: v for k, v in PLAN.items() if k not in ("tf", "max_hold", "signal_close", "expire")}
    tr, de, br, db = opened(tmp_path, legacy)
    replay(tr, SPEC, bars(T0, 600), 0.2)
    tr.persist()
    db.close()
    tr2, de2, br2, db2 = make(tmp_path, DB(tmp_path / "t.sqlite"))
    assert tr2.restore_broker()
    replay(tr2, SPEC, bars(T0 + pd.Timedelta(minutes=600), 3000), 0.2)
    assert br2.positions() and br2.positions()[0].stop == PLAN["stop"] and br2.positions()[0].target == PLAN["target"]
    assert db2.query("SELECT COUNT(*) n FROM risk_events WHERE rule='position_without_expiry'")[0]["n"] == 1
    assert db2.query("SELECT COUNT(*) n FROM orders")[0]["n"] == 1        # no duplicate position after restart


def test_evidence_statistics_only_count_parity_trades(tmp_path):
    tr, de, br, db = make(tmp_path)
    for i, (r, valid) in enumerate([(2.0, True), (-1.0, True), (-1.0, True), (3.0, False)]):
        db.insert("trade_journal", kind="closed", ref=f"c{i}", ts_utc=str(T0), strategy="x H1", regime="up",
                  plan_json={}, outcome_json={"r": r, "pnl_usd": r * 10, "win": int(r > 0), "reason": "SL",
                                              "holding_h": 5.0, "evidence_valid": valid}, added_utc="x")
    ev = tr.evidence_stats()
    assert ev["valid_trades"] == 3 and ev["excluded_pre_parity"] == 1
    a = ev["all"]
    assert a["exp_r"] == 0.0 and a["profit_factor"] == 1.0 and a["max_dd_r"] == 2.0 and a["win_rate"] == pytest.approx(0.333)
    assert "too few" in ev["note"]
    assert tr.review(record=False)["evidence"]["valid_trades"] == 3


def test_notifications_are_local_and_cover_open_close(tmp_path):
    tr, de, br, db = opened(tmp_path)
    replay(tr, SPEC, bars(T0, 3, px=1985.0), 0.2)
    tr.do_reconcile()
    lines = [json.loads(x) for x in tr.notify_file.read_text(encoding="utf-8").splitlines()]
    assert [x["kind"] for x in lines] == ["opened", "closed"] and lines[1]["reason"] == "SL"
    assert str(tr.notify_file).startswith(str(tmp_path))
