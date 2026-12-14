"""ATTRIBUTION (research, read-only): why did the production agent replay skip ESP H4 trades that the lab took?
Inputs: demo_replay/run_nq_off/replay.sqlite (current production rules, quarantine off, before the 2012-13 latch)
and signal_conflict/trades_full/ema_stack_pullback_H4.parquet (lab). Window 2005-01-01 .. latch."""
import json, sqlite3, sys
from collections import Counter, defaultdict
from pathlib import Path
import pandas as pd

OUT = Path(__file__).resolve().parent
P = OUT.parent
run = sys.argv[1] if len(sys.argv) > 1 else "run_nq_off"
c = sqlite3.connect(P / "demo_replay" / run / "replay.sqlite")
d = pd.read_sql("select ts_utc, action, evidence_json from decisions", c)
d["ts_utc"] = pd.to_datetime(d.ts_utc, utc=True)
rej = pd.read_sql("select ts_utc, detail_json from risk_events where rule='rejected' and detail_json like '%max_drawdown%'", c)
rej["ts_utc"] = pd.to_datetime(rej.ts_utc, utc=True)
latch = rej.ts_utc.min()
rows = []
for r in d.itertuples():
    e = json.loads(r.evidence_json or "{}")
    sig = [s for s in (e.get("6_matching_strategies") or {}).get("signals_now", []) if "ema_stack_pullback" in s["strategy"]]
    if not sig:
        continue
    acc = e.get("11_acceptable") or {}
    rows.append({"ts": r.ts_utc, "signal_close": pd.Timestamp(sig[0]["signal_close"]), "side": sig[0]["side"],
                 "action": r.action, "reasons": acc.get("wait_reasons") or []})
S = pd.DataFrame(rows)
L = pd.read_parquet(P / "signal_conflict/trades_full/ema_stack_pullback_H4.parquet")
L["entry_utc"] = pd.to_datetime(L.entry_utc, utc=True); L["exit_utc"] = pd.to_datetime(L.exit_utc, utc=True)
L = L[(L.entry_utc >= "2005-01-01") & (L.entry_utc < latch)].sort_values("entry_utc")
keep, last_exit = [], None          # lab ONE-position subset
for r in L.itertuples():
    if last_exit is None or r.entry_utc >= last_exit:
        keep.append(r.Index); last_exit = r.exit_utc
L = L.loc[keep]
R = "r_net" if "r_net" in L else "r"
out, cause_r, cause_n = [], defaultdict(float), Counter()
for r in L.itertuples():
    m = S[(S.signal_close - r.entry_utc).abs() <= pd.Timedelta(hours=2)]
    if (m.action != "WAIT").any():
        cause = "TAKEN"
    elif m.empty:
        cause = "no agent decision with this signal (agent in another position / signal differs / data)"
    else:
        rs = sorted({x.split(":")[0].split(" ")[0] + " " + x.split(":")[0].split(" ", 1)[1][:40] for rs in m.reasons for x in rs}) or ["WAIT (no reason text)"]
        cause = " + ".join(rs)
    cause_n[cause] += 1; cause_r[cause] += getattr(r, R)
    out.append({"entry_utc": r.entry_utc, "dir": r.direction, R: round(getattr(r, R), 3), "cause": cause})
pd.DataFrame(out).to_csv(OUT / f"lab_trades_{run}.csv", index=False)
res = sorted(({"cause": k, "lab_trades": cause_n[k], "sum_R": round(cause_r[k], 2), "mean_R": round(cause_r[k] / cause_n[k], 3)} for k in cause_n), key=lambda x: -x["lab_trades"])
(OUT / f"attribution_{run}.json").write_text(json.dumps({"window_end_latch": str(latch), "lab_trades": len(L), "by_cause": res}, indent=1))
print("latch", latch, "lab ONE trades", len(L), "R col", R)
for x in res: print(f"{x['lab_trades']:4d}  sumR {x['sum_R']:7.2f}  meanR {x['mean_R']:6.3f}  {x['cause']}")
