"""Combination match (operator 2026-12-10): for every ESP (ema_stack_pullback H4) trade that hit SL, which strategies
took the OPPOSITE side during its life and how did those trades end; for every ESP TP, which took the SAME side and how
did they end. A trade of another strategy counts if its entry (fill) time is in [ESP entry, ESP exit)."""
import glob, numpy as np, pandas as pd
ANCH = "ema_stack_pullback_H4"
T = {}
for f in glob.glob("trades_full/*.parquet"):
    n = f.replace("\\", "/").split("/")[-1][:-8]
    t = pd.read_parquet(f)
    for c in ("entry_utc", "exit_utc"):
        t[c] = pd.to_datetime(t[c], utc=True).dt.tz_localize(None).astype("datetime64[ns]")
    T[n] = t.sort_values("entry_utc").reset_index(drop=True)
A = T.pop(ANCH)
rows = []
for name, B in T.items():
    bt = B.entry_utc.to_numpy()
    for a in A.itertuples():
        if a.reason not in ("SL", "TP"):
            continue
        lo, hi = np.searchsorted(bt, np.datetime64(a.entry_utc), "left"), np.searchsorted(bt, np.datetime64(a.exit_utc), "left")
        for j in range(lo, hi):
            b = B.iloc[j]
            rel = "same" if b.direction == a.direction else "opposite"
            rows.append({"strategy": name, "esp_entry": a.entry_utc, "esp_result": a.reason, "rel": rel,
                         "b_reason": b.reason, "b_r": b.r, "oos": a.entry_utc >= pd.Timestamp("2019-01-01")})
D = pd.DataFrame(rows)
D.to_csv("combo_events.csv", index=False)
def summ(g):
    n = len(g); tp = (g.b_reason == "TP").sum(); sl = (g.b_reason == "SL").sum()
    return pd.Series({"esp_trades_with_it": g.esp_entry.nunique(), "its_trades": n, "TP": tp, "SL": sl,
                      "win%": round(100 * (g.b_r > 0).mean(), 1), "avg_R": round(g.b_r.mean(), 2), "sum_R": round(g.b_r.sum(), 1),
                      "oos_avg_R": round(g[g.oos].b_r.mean(), 2) if g.oos.any() else np.nan})
pd.set_option("display.width", 250)
nsl, ntp = (A.reason == "SL").sum(), (A.reason == "TP").sum()
print(f"ESP trades 2004-2026: {len(A)}  SL {nsl}  TP {ntp}")
print("\n=== ESP SL hit -> OPPOSITE-side trades of other strategies (did they win?)")
x = D[(D.esp_result == "SL") & (D.rel == "opposite")].groupby("strategy").apply(summ, include_groups=False)
x["share_of_ESP_SL%"] = (100 * x.esp_trades_with_it / nsl).round(1)
print(x.sort_values("sum_R", ascending=False).to_string())
print("\n=== ESP TP hit -> SAME-side trades of other strategies (did they win too?)")
y = D[(D.esp_result == "TP") & (D.rel == "same")].groupby("strategy").apply(summ, include_groups=False)
y["share_of_ESP_TP%"] = (100 * y.esp_trades_with_it / ntp).round(1)
print(y.sort_values("sum_R", ascending=False).to_string())
# combination: when strategy X agrees (same side) with an open ESP trade, ESP win rate; when X opposes, ESP win rate
print("\n=== Combination: ESP outcome when X agreed vs opposed during the trade (ESP SL/TP trades only)")
base = round(100 * ntp / (nsl + ntp), 1)
out = []
for name in T:
    g = D[D.strategy == name]
    ag = g[g.rel == "same"].drop_duplicates("esp_entry"); op = g[g.rel == "opposite"].drop_duplicates("esp_entry")
    out.append({"strategy": name, "ESP_tp%_when_X_same": round(100 * (ag.esp_result == "TP").mean(), 1) if len(ag) else np.nan, "n_same": len(ag),
                "ESP_tp%_when_X_opposite": round(100 * (op.esp_result == "TP").mean(), 1) if len(op) else np.nan, "n_opp": len(op)})
print(f"ESP baseline TP% {base}")
print(pd.DataFrame(out).sort_values("ESP_tp%_when_X_same", ascending=False).to_string(index=False))
