"""READ-ONLY parity probe: live PAPER path (temp DB) vs backtest trades for recent trades of several strategies."""
import sys, json, pathlib, tempfile
sys.path.insert(0, r"<HOME>/XAUUSD_AI_RESEARCH")
import pandas as pd
from tests.test_e2e_pipeline import build, open_at, S, LAB
from agents.trader_agent import replay
from agents.regime_lab import RegimeLab
from xr.db import DB
cands = {f"{c['family']} {c['tf']}": c for c in RegimeLab(S, DB(S.path("database"))).candidates()}
rows = []
for name in sys.argv[2:]:
    c = cands[name]; f, tf = name.split()
    t = pd.read_parquet(LAB / f"trades_{f}_{tf}.parquet")
    t = t[pd.to_datetime(t.entry_utc, utc=True) >= "2025-06-01"]
    rr = (t.target - t.entry).abs() / (t.entry - t.stop).abs()
    t = t.assign(kind=["SL" if r < -0.9 else ("TP" if r > q - 0.15 else "EXPIRE") for r, q in zip(t.r, rr)])
    pick = pd.concat([t[t.kind == "EXPIRE"].tail(6), t[t.kind != "EXPIRE"].tail(3)])
    for bt in pick.itertuples():
        tmp = pathlib.Path(tempfile.mkdtemp())
        tr, spec, store, db = build(tmp)
        tr.de.eligible = lambda mode, c=c, name=name: [{**c, "name": name, "status": "UNPROVEN"}]
        now, px, sp, out = open_at(tr, spec, store, str(pd.Timestamp(bt.entry_utc).tz_convert(None)))
        r = {"strategy": name, "entry_utc": str(bt.entry_utc)[:16], "bt_kind": bt.kind, "bt_exit_utc": str(bt.exit_utc)[:16],
             "bt_exit": round(float(bt.exit), 2) if hasattr(bt, "exit") else None, "bt_r": round(bt.r, 3),
             "live_action": out["decision"]["action"], "wait": (out["decision"].get("wait") or [])[:1]}
        if out.get("execution", {}).get("ok"):
            m1 = store.read("M1", now - pd.Timedelta(minutes=1))
            m1 = m1[(m1.time + pd.Timedelta(minutes=1) > now) & (m1.time <= pd.Timestamp(bt.exit_utc) + pd.Timedelta(days=3))]
            for i in range(0, len(m1), 240):
                replay(tr, spec, m1.iloc[i:i + 240], S["costs"]["spread_floor"])
                if not tr.broker.positions(): break
            tr.do_reconcile()
            j = tr.closed_trades()
            plan = json.loads(db.query("SELECT plan_json FROM decisions ORDER BY id DESC LIMIT 1")[0]["plan_json"])
            if len(j):
                r.update({"live_reason": j.reason.iat[0], "live_exit_utc": str(j.exit_utc.iat[0])[:16], "live_exit": j.exit.iat[0],
                          "live_r": round(float(j.r.iat[0]), 3), "expire": plan.get("expire", "")[:16]})
        rows.append(r); print(json.dumps(r))
json.dump(rows, open(sys.argv[1], "w"), indent=1)
