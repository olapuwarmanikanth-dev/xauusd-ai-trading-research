"""RELIABILITY LAB - paper trade lifecycle on REAL M1 data (research copy only, 2026-12-10).

Runs the STAGED production code (prod_snapshot/ = production + 2026-12-10 change set; hashes in
SNAPSHOT_SHA256SUMS.txt) in a disposable temp root: temp SQLite DB, temp bar store filled with real NEXT M1/H1 bars.
The paper loop's own per-bar functions are used in the loop's order (trader_agent.replay -> rebase_if_requested ->
TraderAgent.cycle once per new M15). The decision engine is SCRIPTED (offers one recorded plan at its decision slot)
because the lifecycle - not strategy selection - is under test. Production files, DB and processes are never touched.

Cases (from NEXT E2q_lifecycle/report/replay_trades.csv): SL, TP, EXPIRE; EXPIRE again with a mid-trade restart and the
same plan offered again after the restart (duplicate prevention). Checks per case: one position opened (0.01 lot,
config A evidence mode), exit reason / time / price vs the reference replay, broker balance = start + journaled P/L
(swap included), orders / trades rows, decision journal, research post-mortem (NEXT xr.investigation if present).
Usage: python lab_lifecycle.py"""

import json
import shutil
import sys
import tempfile
import traceback
from pathlib import Path

import pandas as pd

LAB = Path(__file__).resolve().parent
NEXT = LAB.parents[2]
SNAP = LAB / "prod_snapshot"
sys.path.insert(0, str(SNAP))                       # staged production code first

from agents import trader_agent as ta               # noqa: E402
from agents.trader_agent import TraderAgent, paper_broker   # noqa: E402
from xr import config                               # noqa: E402
from xr.data.store import Store                     # noqa: E402
from xr.db import DB                                # noqa: E402
from xr.risk import RiskEngine                      # noqa: E402

import importlib.util                               # noqa: E402
_fi = importlib.util.spec_from_file_location("next_failure_intel", NEXT / "xr" / "failure_intel.py")
FI = importlib.util.module_from_spec(_fi)
sys.modules["next_failure_intel"] = FI
_fi.loader.exec_module(FI)                           # NEXT research module (not part of production)

REF = NEXT / "reports/next_improvement_phase/experiments/E2q_lifecycle/report/replay_trades.csv"
CASES = {"SL": "xr-paper-5065", "TP": "xr-paper-4511", "EXPIRE": "xr-paper-5132"}
SPEC = json.loads((NEXT / "data/context/broker_spec.json").read_text(encoding="utf-8"))


class ScriptedDE:
    """Offers the recorded plan at its decision M15 slot (and again after a restart when asked); the RiskEngine stays
    the final authority (approve -> lots)."""
    def __init__(self, db, risk, plan, slot, offer_again_after=None):
        self.db, self.risk, self.plan, self.slot, self.again = db, risk, plan, slot, offer_again_after
        self.offers = []

    def decide(self, now, mode, risk_state, price, spread):
        m15 = pd.Timestamp(now).floor("15min")
        plan = None
        if m15 == self.slot or (self.again is not None and m15 == self.again):
            a = self.risk.approve(self.plan, risk_state)
            self.offers.append({"m15": str(m15), "approved": a.ok, "reasons": list(a.reasons)})
            plan = {**self.plan, "lots": a.lots} if a.ok else None
        action = ("BUY" if plan["side"] == 1 else "SELL") if plan else "WAIT"
        i = self.db.insert("decisions", ts_utc=str(now), mode=mode, action=action, confidence=0.6,
                           strategy=(plan or {}).get("strategy"), plan_json=plan, evidence_json={}, added_utc=str(now))
        return {"id": i, "action": action, "plan": plan, "wait": [] if plan else ["C3 scripted wait"],
                "confidence": 0.6, "evidence": {"1_market_condition": {"label": "lab"},
                                                "6_matching_strategies": {"signals_now": []}}}


def settings_for(root):
    s = config.load()                                # snapshot config = staged Configuration A
    raw = json.loads(json.dumps(s.raw))
    raw["paths"] = {**raw["paths"], "historical": str(root / "hist"), "database": str(root / "lab.sqlite"),
                    "logs": str(root / "logs"), "reports": str(root / "reports")}
    return config.Settings(raw, root)


def bars(tf, a, b):
    src = Store(NEXT / "data/historical")
    return src.read(tf, a, b)


def build(root, plan, slot, again=None, db=None):
    s = settings_for(root)
    db = db or DB(root / "lab.sqlite")
    store = Store(root / "hist")
    risk = RiskEngine(s, SPEC, db, control_dir=root / "control", mode="paper")
    br = paper_broker(s, SPEC)
    de = ScriptedDE(db, risk, plan, slot, again)
    tr = TraderAgent(s, db, store, de, risk, br, None, "paper")
    tr.reconciled = True
    return tr, de, db, s


def run_window(tr, m1, start_i, end_i, state):
    """The loop body for M1 rows [start_i, end_i): replay -> rebase -> cycle at each new M15."""
    c = tr.s.raw["costs"]
    i = start_i
    while i < end_i:
        j = min(end_i, i + 15)                       # feed in 15-minute chunks like a 1-min loop would accumulate
        new = m1.iloc[i:j]
        ta.replay(tr, SPEC, new, c["spread_floor"])
        state["last_m1"] = new.time.iat[-1]
        tr.persist()
        now = state["last_m1"] + pd.Timedelta(minutes=1, seconds=5)
        tr.rebase_if_requested(now)
        m15 = str(state["last_m1"].floor("15min"))
        if m15 != state.get("last_m15"):
            tr.cycle(now, price=float(new.close.iat[-1]),
                     spread=max(float(new.spread.iat[-1]) * SPEC["point"], c["spread_floor"]))
            state["last_m15"] = m15
        i = j


def one_case(name, ref, restart=False):
    root = Path(tempfile.mkdtemp(prefix=f"lab_{name}_"))
    try:
        ent, ext = pd.Timestamp(ref.entry_utc), pd.Timestamp(ref.exit_utc)
        a, b = ent.floor("D") - pd.Timedelta(days=6), ext + pd.Timedelta(days=1)
        m1, h1 = bars("M1", a, b), bars("H1", a - pd.Timedelta(days=5), b)
        st = Store(root / "hist")
        for tf, df in (("M1", m1), ("H1", h1)):
            for y, g in df.groupby(df.time.dt.year):
                st.write_year(tf, int(y), g.reset_index(drop=True))
        side = 1 if ref.side == "BUY" else -1
        plan = {"side": side, "entry": float(ref.planned_entry), "stop": float(ref.stop), "target": float(ref.target),
                "strategy": ref.strategy, "expire": str(pd.Timestamp(ref.expire)), "tf": ref.tf,
                "max_hold": int(ref.max_hold)}
        slot = (ent - pd.Timedelta(minutes=1)).floor("15min")
        m1 = st.read("M1", a, b)
        # the live loop decides at now = last_m1 + 1 min: feed from slot - 15 min so the first cycle runs at slot + 5 s
        k0 = int((m1.time < slot - pd.Timedelta(minutes=15)).sum())
        mid = int((m1.time < ent + (ext - ent) / 2).sum())
        again = None
        tr, de, db, s = build(root, plan, slot)
        start_bal = tr.broker.account()["balance"]
        state = {}
        if restart:
            run_window(tr, m1, k0, mid, state)
            open_before = [(p.client_id, p.entry, p.stop, p.target, p.lots) for p in tr.broker.positions()]
            del tr, de                                   # "crash": objects gone, only the DB survives
            again = state["last_m1"].floor("15min") + pd.Timedelta(minutes=15)
            tr, de, db, s = build(root, plan, slot, again=again, db=db)
            restored = tr.restore_broker()
            open_after = [(p.client_id, p.entry, p.stop, p.target, p.lots) for p in tr.broker.positions()]
            run_window(tr, m1, mid, len(m1), state)
            restart_info = {"restored": restored, "open_before": open_before, "open_after": open_after,
                            "same_position": open_before == open_after, "offers_after_restart": de.offers}
        else:
            run_window(tr, m1, k0, len(m1), state)
            restart_info = None
        jr = db.query("SELECT ref, outcome_json FROM trade_journal WHERE kind='closed'")
        outs = [dict(json.loads(r["outcome_json"]), client_id=r["ref"]) for r in jr]
        orders = db.query("SELECT client_id, status, lots FROM orders")
        acc = tr.broker.account()
        out = {"case": name, "ref_client_id": ref.client_id, "strategy": ref.strategy, "side": ref.side,
               "orders": orders, "positions_open_at_end": len(tr.broker.positions()),
               "start_balance": start_bal, "end_balance": acc["balance"],
               "decisions": db.query("SELECT COUNT(*) n, SUM(action != 'WAIT') entries FROM decisions")[0],
               "journal": outs[-1] if outs else None, "n_closed_journaled": len(outs),
               "reference": {"entry_utc": str(ref.entry_utc), "exit_utc": str(ref.exit_utc), "entry": ref.entry,
                             "exit": ref.exit, "reason": ref.reason, "pnl_usd": ref.pnl_usd, "swap_usd": ref.swap_usd}}
        j = outs[-1] if outs else {}
        pnl_sum = sum(o["pnl_usd"] for o in outs) if outs else None
        out["checks"] = {
            "one_order_only": len(orders) == 1,
            "closed_flat_and_journaled": out["positions_open_at_end"] == 0 and len(outs) == 1
                                          and orders and orders[0]["status"] == "closed",
            "reason_matches": str(j.get("reason")) == ref.reason,
            "exit_time_matches": j.get("exit_utc") is not None and
                                 pd.Timestamp(j["exit_utc"]) == pd.Timestamp(ref.exit_utc),
            "exit_price_matches": j.get("exit") is not None and abs(float(j["exit"]) - float(ref.exit)) <= 0.02,
            # the paper loop fills at the decision time (last M1 close + costs), the reference replay one bar later:
            # the P/L difference must be EXACTLY that entry-price difference (exits / swap identical)
            "pnl_diff_equals_entry_fill_diff": bool(j) and abs((pnl_sum - float(ref.pnl_usd)) - (
                (float(ref.entry) - float(j["entry"])) * (1 if ref.side == "BUY" else -1) * 0.01 * 100)) <= 0.02,
            "balance_reconciles": pnl_sum is not None and abs(acc["balance"] - (start_bal + pnl_sum)) <= 0.01,
            "lots_0_01": bool(orders) and abs(float(orders[0]["lots"]) - 0.01) < 1e-9,
        }
        out["info"] = {"pnl_minus_reference": round(pnl_sum - float(ref.pnl_usd), 2) if pnl_sum is not None else None,
                       "entry_fill_lab_vs_ref": [j.get("entry"), float(ref.entry)],
                       "fill_time_lab_vs_ref": [j.get("entry_utc"), str(ref.entry_utc)]}
        if j:                                        # step 12: research post-mortem (NEXT failure_intel)
            e_t, x_t = pd.Timestamp(j["entry_utc"]), pd.Timestamp(j["exit_utc"])
            path = m1[(m1.time >= e_t.floor("min")) & (m1.time <= x_t)]
            sd = abs(float(j["entry"]) - float(j["stop"]))
            sgn = 1 if j["side"] == 1 else -1
            fav = (path.high.max() - float(j["entry"])) if sgn == 1 else (float(j["entry"]) - path.low.min())
            adv = (float(j["entry"]) - path.low.min()) if sgn == 1 else (path.high.max() - float(j["entry"]))
            dec = db.query("SELECT id, ts_utc, action, strategy FROM decisions WHERE action != 'WAIT' ORDER BY id LIMIT 1")
            t = {"side": j["side"], "r": j["r"], "reason": j["reason"], "entry": j["entry"], "stop": j["stop"],
                 "entry_utc": j["entry_utc"], "strategy": ref.strategy, "mfe_r": round(fav / sd, 3),
                 "mae_r": round(adv / sd, 3), "minutes": round((x_t - e_t).total_seconds() / 60),
                 "target_r": round(abs(float(j["target"]) - float(j["entry"])) / sd, 3),
                 # ADVERSE slippage only (a better fill is not slippage): (fill - planned) x side, floored at 0
                 "slippage": round(max(0.0, (float(j["entry"]) - float(j["planned_entry"] or j["entry"])) * sgn), 2),
                 "restart_during_trade": bool(restart_info), "decision": dec[0] if dec else None,
                 "gap_through_stop": bool(j.get("gap"))}
            d = FI.diagnose(t, trade_id=j["client_id"]).to_dict()
            out["post_mortem"] = {k: d[k] for k in ("outcome", "r", "decision_quality", "factor_codes", "not_assessed",
                                                    "rca")}
            out["checks"]["post_mortem_produced"] = bool(d.get("decision_quality"))
        if restart_info:
            out["restart"] = restart_info
            out["checks"]["restart_same_position"] = restart_info["same_position"] and restart_info["restored"]
            out["checks"]["no_duplicate_after_restart"] = len(orders) == 1
        out["PASS"] = all(out["checks"].values())
        return out
    except Exception as e:  # noqa: BLE001
        return {"case": name, "ERROR": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:],
                "PASS": False}
    finally:
        shutil.rmtree(root, ignore_errors=True)


def main():
    ref = pd.read_csv(REF).set_index("client_id")
    res = []
    for name, cid in CASES.items():
        res.append(one_case(name, _row(ref, cid)))
    res.append(one_case("EXPIRE_with_restart", _row(ref, CASES["EXPIRE"]), restart=True))
    (LAB / "lifecycle_results.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    for r in res:
        print(r["case"], "PASS" if r["PASS"] else "FAIL", r.get("checks") or r.get("ERROR"))


def _row(ref, cid):
    r = ref.loc[cid].copy()
    r["client_id"] = cid
    return r


if __name__ == "__main__":
    main()
