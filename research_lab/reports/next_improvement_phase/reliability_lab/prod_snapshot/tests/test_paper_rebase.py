"""Operator-approved paper account rebase (2026-12-09): only when flat, archived, loss streak kept, one-shot."""
import json

import pandas as pd

from tests.test_paper_continuous import PLAN, make
from tests.test_step11_trader import T0


def _request(tr, to=2500):
    tr.control.mkdir(parents=True, exist_ok=True)
    (tr.control / tr.REBASE_FILE).write_text(json.dumps({"to_balance": to}), encoding="utf-8")


def test_no_request_does_nothing(tmp_path):
    tr, de, br, db = make(tmp_path)
    assert tr.rebase_if_requested(T0) == {} and br.balance == 500.0


def test_waits_while_a_position_is_open_then_rebases_when_flat(tmp_path):
    tr, de, br, db = make(tmp_path)
    br.quote(T0, 2000.0, 0.2)
    de.next = (PLAN, [])
    assert tr.cycle(T0, price=2000.2)["execution"]["ok"]
    tr.update_state(consecutive_losses=3, peak_equity=520.0)
    _request(tr)
    r = tr.rebase_if_requested(T0)
    assert r == {"rebased": False, "reason": "waiting until flat"} and br.balance == 500.0
    assert (tr.control / tr.REBASE_FILE).exists()
    br.quote(T0 + pd.Timedelta(minutes=5), 1990.0, 0.2)     # stop hit -> flat
    tr.do_reconcile()
    assert not br.positions() and not tr.open_orders()
    bal_after_loss = br.balance
    r = tr.rebase_if_requested(T0)
    assert r["rebased"] and r["from_balance"] == bal_after_loss and br.balance == 2500.0
    st = tr._load()
    assert st["peak_equity"] == st["day_start_equity"] == st["capital_baseline"] == 2500.0
    assert st["consecutive_losses"] >= 3                     # the streak is never relaxed by a rebase
    assert not (tr.control / tr.REBASE_FILE).exists()        # one-shot
    assert list(tr.control.glob("PAPER_REBASE_archive_*.json")) and list(tr.control.glob("PAPER_REBASE_done_*.json"))
    assert tr.rebase_if_requested(T0) == {}                   # nothing more to do
    snap = json.loads(db.query("SELECT snapshot_json FROM paper_broker WHERE mode='paper'")[0]["snapshot_json"])
    assert snap["balance"] == 2500.0 and "xr-paper-1" in snap["seen"]   # client ids are never reused


def test_bad_request_is_refused(tmp_path):
    tr, de, br, db = make(tmp_path)
    tr.control.mkdir(parents=True, exist_ok=True)
    (tr.control / tr.REBASE_FILE).write_text('{"to_balance": -5}', encoding="utf-8")
    assert tr.rebase_if_requested(T0)["rebased"] is False and br.balance == 500.0


def test_rebased_account_sizes_0_01_within_1_percent(tmp_path):
    tr, de, br, db = make(tmp_path, evidence=False)           # real 1 % sizing PINNED (live settings are evidence
    assert tr.risk.evidence is False                          # mode again since the 2026-12-10 config A restore)
    tr.s.raw["trader"] = {"risk_capital_usd": 2500}
    _request(tr)
    assert tr.rebase_if_requested(T0)["rebased"]
    br.quote(T0, 2000.0, 0.2)
    wide = {**PLAN, "stop": 1980.2}                           # $20 stop -> $20 at 0.01 = 0.8 % of $2,500
    de.next = (wide, [])
    out = tr.cycle(T0, price=2000.2)
    assert out["execution"]["ok"] and out["execution"]["lots"] == 0.01
