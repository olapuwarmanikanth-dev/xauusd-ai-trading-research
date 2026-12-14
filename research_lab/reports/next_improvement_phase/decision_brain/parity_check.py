"""PARITY CHECK (research copy, 2026-12-09). Same inputs -> old DecisionEngine record vs apply_gates(record).
Pre-registered expectations: gates DISABLED -> 100 % identical records. Gates ENABLED -> may only turn BUY/SELL into
WAIT (never the reverse, never a changed plan). Timestamps: every 4th H4 close of 2024-07..2026-11 (OOS + forward),
mode="paper" (UNPROVEN candidates allowed, as in the paper trader), record=False, a throw-away SQLite DB (risk-engine events never reach the research DB). No orders anywhere."""
import json, sys, tempfile, time
from pathlib import Path
import pandas as pd
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from agents.decision_engine import DecisionEngine, AsOfStore   # noqa: E402
from xr import config                                          # noqa: E402
from xr.broker import load_spec                                # noqa: E402
from xr.data.store import Store                                # noqa: E402
from xr.db import DB                                           # noqa: E402
from xr.risk import RiskEngine, RiskState                      # noqa: E402
from xr.decision_gates import apply_gates, DecisionJournal     # noqa: E402

OUT = Path(__file__).parent
s = config.load()
assert (s.raw.get("safety") or {}).get("LIVE_TRADING") is False
tmp = Path(tempfile.mkdtemp()) / "parity.sqlite3"
db = DB(tmp)
store = Store(s.path("historical"))
spec = load_spec(s.root / "data" / "context" / "broker_spec.json")
risk = RiskEngine(s, spec, db, mode="paper", control_dir=Path(tempfile.mkdtemp()))
de = DecisionEngine(s, db, store, risk, None)
# Run 3: the temp DB has no RegimeLab candidates (they live in the research DB), so the E6 candidates are injected from
# the same frozen snapshot the shadow forward uses (fixed params, UNPROVEN status). Every H4 close is checked.
_snap = json.loads((ROOT / "reports/next_improvement_phase/experiments/E2_corrected_execution/run/"
                    "candidates_snapshot.json").read_text())
E6 = ["ema_stack_pullback H4", "ema_pullback H4", "atr_breakout H4"]
_cands = [{**c, "name": f"{c['family']} {c['tf']}", "status": "UNPROVEN"} for c in _snap if f"{c['family']} {c['tf']}" in E6]
de.eligible = lambda mode: [dict(c) for c in _cands]
h4 = store.read("H4", pd.Timestamp("2024-07-01", tz="UTC"), pd.Timestamp("2026-12-01", tz="UTC"))
stamps = list((h4.time + pd.Timedelta(hours=4) + pd.Timedelta(minutes=1)).iloc[::1])
if len(sys.argv) > 1:
    stamps = stamps[:int(sys.argv[1])]
j = DecisionJournal(OUT / "parity_journal.jsonl")
if (OUT / "parity_journal.jsonl").exists():
    (OUT / "parity_journal.jsonl").unlink()
def cal_exp_r(rec):
    """Same calibration the engine used to pick the strategy (train+validation, as-of regime cell)."""
    if rec["action"] not in ("BUY", "SELL"):
        return None
    reg = rec["evidence"].get("1_market_condition") or {}
    return de.calibrated(rec["plan"]["strategy"], f"{reg.get('direction')}/{reg.get('volatility')}").get("exp_r")


rows, t0 = [], time.time()
for now in stamps:
    st = RiskState(balance=2500, equity=2500, peak_equity=2500, day_start_equity=2500, week_start_equity=2500,
                   reconciled=True)
    try:
        rec = de.decide(now=now, mode="paper", risk_state=st, record=False)
    except Exception as e:                                          # noqa: BLE001
        rows.append({"ts": str(now), "error": repr(e)[:200]}); continue
    h1 = AsOfStore(store, now).read("H1", now - pd.Timedelta(days=30))
    off = apply_gates(rec, {"enabled": False})
    on = apply_gates(rec, {"enabled": True, "max_bar_age_min": 10 ** 6}, bars=h1, tf_minutes=60,
                     lab_exp_r=cal_exp_r(rec), live_spread=0.29, now=now)
    same_off = json.dumps(off, sort_keys=True, default=str) == json.dumps(json.loads(json.dumps(rec, default=str)), sort_keys=True)
    rows.append({"ts": str(now), "old": rec["action"], "gated": on["action"], "identical_when_off": same_off,
                 "illegal": rec["action"] == "WAIT" and on["action"] != "WAIT",
                 "gate_reasons": [w for w in on.get("wait", []) if w[:2] in ("G1", "G2", "G3")]})
    j.append({"ts": str(now), "old": rec["action"], "gated": on["action"], "old_wait": rec.get("wait"),
              "gates": on.get("gates")})
df = pd.DataFrame(rows)
df.to_csv(OUT / "parity_rows.csv", index=False)
ok = df.dropna(subset=["old"]) if "old" in df else df
res = {"n": int(len(df)), "errors": int(df.get("error", pd.Series(dtype=object)).notna().sum()),
       "identical_when_off": int(ok.identical_when_off.sum()), "illegal_wait_to_trade": int(ok.illegal.sum()),
       "old_actions": ok.old.value_counts().to_dict(), "gated_actions": ok.gated.value_counts().to_dict(),
       "journal_verify": DecisionJournal(OUT / "parity_journal.jsonl").verify(), "seconds": round(time.time() - t0)}
(OUT / "parity_result.json").write_text(json.dumps(res, indent=1, default=str))
print(json.dumps(res, indent=1, default=str))
