"""ESP + candlestick confirmation (pre-registered, PREREGISTRATION.md sha 46c79b09...). Research only."""
import json, math, sys
from pathlib import Path
import numpy as np, pandas as pd
OUT = Path(__file__).resolve().parent
PROD = Path(r"<HOME>/XAUUSD_AI_RESEARCH")
sys.path.insert(0, str(PROD))
from strategies.library2 import candle_patterns  # noqa: E402

d = pd.concat([pd.read_parquet(f) for f in sorted((PROD / "data/historical/H4").glob("year=*/part.parquet"))])
d = d.sort_values("time").drop_duplicates("time").reset_index(drop=True)
o, c, h, l = d.open, d.close, d.high, d.low
rng = (h - l).replace(0, np.nan)
body = (c - o)
P = {}
P["P1_engulf_ctx"] = candle_patterns(d, {"pattern": "engulfing", "n": 3})[0]
P["P2_pin_ctx"] = candle_patterns(d, {"pattern": "pin", "n": 3})[0]
bull_e = (c > o) & (c.shift(1) < o.shift(1)) & (c >= o.shift(1)) & (o <= c.shift(1))
bear_e = (c < o) & (c.shift(1) > o.shift(1)) & (c <= o.shift(1)) & (o >= c.shift(1))
P["P3_engulf"] = bull_e.astype(int) - bear_e.astype(int)
lw, uw = (d[["open", "close"]].min(axis=1) - l) / rng, (h - d[["open", "close"]].max(axis=1)) / rng
P["P4_pin"] = ((lw >= 0.6) & ~(uw >= 0.6)).astype(int) - ((uw >= 0.6) & ~(lw >= 0.6)).astype(int)
P["P5_strong"] = ((body / rng >= 0.6)).astype(int) - ((-body / rng >= 0.6)).astype(int)
doji = (body.abs() / rng <= 0.1).fillna(False)
close_t = (d.time + pd.Timedelta(hours=4)).dt.tz_convert("UTC").dt.tz_localize(None).to_numpy("datetime64[ns]")

A = pd.read_parquet(OUT.parent / "signal_conflict/trades_full/ema_stack_pullback_H4.parquet")
A["entry_utc"] = pd.to_datetime(A.entry_utc, utc=True).dt.tz_localize(None).astype("datetime64[ns]")
A["oos"] = A.entry_utc >= pd.Timestamp("2019-01-01")
j = np.searchsorted(close_t, A.entry_utc.to_numpy(), "right")     # bars closed at or before the fill: [0, j)
idx = [list(range(max(0, k - 2), k)) for k in j]

def welch(x, y):
    se = math.sqrt(x.var(ddof=1) / len(x) + y.var(ddof=1) / len(y))
    z = (x.mean() - y.mean()) / se
    return z, math.erfc(abs(z) / math.sqrt(2))

tests = []
for name, s in P.items():
    v = s.fillna(0).to_numpy()
    for rel in ("same", "opposite"):
        flag = np.array([any((v[i] == (dr if rel == "same" else -dr)) for i in ii) for ii, dr in zip(idx, A.direction)])
        tests.append((f"{name}_{rel}", flag))
dv = doji.to_numpy()
tests.append(("P6_doji", np.array([any(dv[i] for i in ii) for ii in idx])))
rows = []
for name, f in tests:
    w, wo = A.r[f], A.r[~f]
    z, p = welch(w, wo) if len(w) > 2 else (np.nan, np.nan)
    ri = (A.r[f & ~A.oos].mean() - A.r[~f & ~A.oos].mean())
    ro = (A.r[f & A.oos].mean() - A.r[~f & A.oos].mean())
    rows.append({"test": name, "n_with": int(f.sum()), "R_with": round(w.mean(), 3), "R_without": round(wo.mean(), 3),
                 "win%_with": round(100 * (w > 0).mean(), 1), "win%_without": round(100 * (wo > 0).mean(), 1),
                 "diff": round(w.mean() - wo.mean(), 3), "IS_diff": round(ri, 3), "OOS_diff": round(ro, 3),
                 "n_OOS_with": int((f & A.oos).sum()), "z": round(z, 2), "p": p})
R = pd.DataFrame(rows).sort_values("p").reset_index(drop=True)
m, run, holm = len(R), 0.0, []
for k, p in enumerate(R.p.fillna(1)):
    run = max(run, min(1.0, (m - k) * p)); holm.append(run)
R["holm"] = holm
R["VALID"] = (R.holm < 0.05) & (np.sign(R.IS_diff) == np.sign(R.OOS_diff)) & (R.n_with >= 50)
R.to_csv(OUT / "results.csv", index=False)
(OUT / "results.json").write_text(json.dumps({"esp_trades": len(A), "esp_mean_R": round(A.r.mean(), 3),
                                              "valid": R[R.VALID].test.tolist(), "rows": R.to_dict("records")}, indent=1, default=str))
pd.set_option("display.width", 250)
print(f"ESP trades {len(A)} mean R {A.r.mean():.3f} win% {100*(A.r>0).mean():.1f}")
print(R.to_string(index=False))
