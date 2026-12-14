"""ATTRIBUTION (research, read-only): why did the production agent replay skip ESP H4 trades that the lab took?
Inputs: demo_replay/run_nq_off/replay.sqlite (current production rules, quarantine off, before the 2012-13 latch)
and signal_conflict/trades_full/ema_stack_pullback_H4.parquet (lab). Window 2005-01-01 .. latch."""
import json, sqlite3, sys
from collections import Counter, defaultdict
from pathlib import Path
import pandas as pd

OUT = Path(__file__).resolve().parent
P = OUT.parent
# usage: attribution.py <tag> <window_start> <window_end> <run_dir> [<run_dir> ...]
tag, w0, w1, runs = sys.argv[1], pd.Timestamp(sys.argv[2], tz="UTC"), pd.Timestamp(sys.argv[3], tz="UTC"), sys.argv[4:]
parts, latches = [], []
for run in runs:
    c = sqlite3.connect(P / "demo_replay" / run / "replay.sqlite")
    dd = pd.read_sql("select ts_utc, action, evidence_json from decisions", c)
    dd["ts_utc"] = pd.to_datetime(dd.ts_utc, utc=True)
    lt = c.execute("select min(ts_utc) from risk_events where rule='rejected' and detail_json like '%max_drawdown%'").fetchone()[0]
    if lt is not None:
        dd = dd[dd.ts_utc < pd.Timestamp(lt)]
        latches.append(lt)
    parts.append(dd)
d = pd.concat(parts).drop_duplicates("ts_utc", keep="last")
latch = w1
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
L = L[(L.entry_utc >= w0) & (L.entry_utc < latch)].sort_values("entry_utc")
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
pd.DataFrame(out).to_csv(OUT / f"lab_trades_{tag}.csv", index=False)
res = sorted(({"cause": k, "lab_trades": cause_n[k], "sum_R": round(cause_r[k], 2), "mean_R": round(cause_r[k] / cause_n[k], 3)} for k in cause_n), key=lambda x: -x["lab_trades"])
(OUT / f"attribution_{tag}.json").write_text(json.dumps({"window": [str(w0), str(w1)], "segment_latches": latches, "lab_trades": len(L), "by_cause": res}, indent=1))
print("latch", latch, "lab ONE trades", len(L), "R col", R)
for x in res: print(f"{x['lab_trades']:4d}  sumR {x['sum_R']:7.2f}  meanR {x['mean_R']:6.3f}  {x['cause']}")

import math
from xr_holm import holm_simple
tr = pd.DataFrame(out)
def alone(rule):
    x = tr[tr.cause == rule][R].to_numpy()
    n = len(x); m = float(x.mean()) if n else 0.0
    sd = float(x.std(ddof=1)) if n > 1 else 0.0
    t = m / sd * math.sqrt(n) if sd > 0 else 0.0
    return {"n": n, "mean": round(m, 3), "sum": round(float(x.sum()), 2), "t": round(t, 2), "p": 0.5 * math.erfc(t / math.sqrt(2))}
H = {"C2": alone("C2 choppy regime"), "C9": alone("C9 discipline")}
hp = holm_simple({k: v["p"] for k, v in H.items()})
for k in H:
    v = H[k]; v["holm_p"] = hp[k]; v["confirmed"] = bool(v["n"] >= 15 and v["mean"] > 0 and v["t"] >= 1.65 and hp[k] < 0.05)
ctrl = tr[tr.cause.str.startswith("C1 news") & tr.cause.str.contains("C9") & ~tr.cause.str.contains("C2")][R]
res_j = json.loads((OUT / f"attribution_{tag}.json").read_text())
res_j.update({"hypotheses": H, "control_C1_C9": {"n": int(len(ctrl)), "mean": round(float(ctrl.mean()), 3) if len(ctrl) else None}})
(OUT / f"attribution_{tag}.json").write_text(json.dumps(res_j, indent=1))
print(json.dumps({"hypotheses": H, "control_C1_C9": res_j["control_C1_C9"]}, indent=1))
