"""Fair (no-hindsight) combination tests for ESP (ema_stack_pullback H4):
 F1 entry agreement: another strategy's same-side signal with fill time in [ESP entry - 8 h, ESP entry] (known at ESP entry)
    -> ESP win% / avg R with vs without that agreement; IS 2004-2018 vs OOS 2019-2026.
 F2 opposite trades while ESP is open (ESP outcome NOT known yet): avg R of the other strategy's opposite trades
    vs that strategy's own average R overall."""
import glob, numpy as np, pandas as pd
T = {}
for f in glob.glob("trades_full/*.parquet"):
    n = f.replace("\\", "/").split("/")[-1][:-8]
    t = pd.read_parquet(f)
    for c in ("entry_utc", "exit_utc"):
        t[c] = pd.to_datetime(t[c], utc=True).dt.tz_localize(None).astype("datetime64[ns]")
    T[n] = t.sort_values("entry_utc").reset_index(drop=True)
A = T.pop("ema_stack_pullback_H4")
A["oos"] = A.entry_utc >= pd.Timestamp("2019-01-01")
W = np.timedelta64(8, "h")
pd.set_option("display.width", 250)
r1 = []
for name, B in T.items():
    bt, bd = B.entry_utc.to_numpy(), B.direction.to_numpy()
    agree = []
    for a in A.itertuples():
        e = np.datetime64(a.entry_utc)
        lo, hi = np.searchsorted(bt, e - W, "left"), np.searchsorted(bt, e, "right")
        agree.append(bool((bd[lo:hi] == a.direction).any()))
    A["ag"] = agree
    row = {"strategy": name}
    for lab, g in (("ALL", A), ("IS", A[~A.oos]), ("OOS", A[A.oos])):
        y, n_ = g[g.ag], g[~g.ag]
        row[f"{lab}_n_agree"] = len(y)
        row[f"{lab}_R_agree"] = round(y.r.mean(), 3) if len(y) else np.nan
        row[f"{lab}_R_alone"] = round(n_.r.mean(), 3) if len(n_) else np.nan
        if lab == "ALL":
            row["win%_agree"] = round(100 * (y.r > 0).mean(), 1) if len(y) else np.nan
            row["win%_alone"] = round(100 * (n_.r > 0).mean(), 1)
    r1.append(row)
F1 = pd.DataFrame(r1)
F1["holds_IS_OOS"] = (F1.IS_R_agree > F1.IS_R_alone) & (F1.OOS_R_agree > F1.OOS_R_alone)
print(f"ESP all trades {len(A)}  avg R {A.r.mean():.3f}  win% {100*(A.r>0).mean():.1f}   IS avg {A[~A.oos].r.mean():.3f}  OOS avg {A[A.oos].r.mean():.3f}")
print("\n=== F1: ESP with vs without a same-side signal from X at entry (known at entry)")
print(F1[["strategy","ALL_n_agree","win%_agree","win%_alone","ALL_R_agree","ALL_R_alone","IS_R_agree","IS_R_alone","OOS_n_agree","OOS_R_agree","OOS_R_alone","holds_IS_OOS"]]
      .sort_values("ALL_R_agree", ascending=False).to_string(index=False))
F1.to_csv("combo_F1_entry_agreement.csv", index=False)
r2 = []
at, ax = A.entry_utc.to_numpy(), A.exit_utc.to_numpy()
for name, B in T.items():
    flags = []
    for b in B.itertuples():
        e = np.datetime64(b.entry_utc)
        i = np.searchsorted(at, e, "right") - 1          # latest ESP entry at or before b
        k = i
        hit = False
        while k >= 0 and k >= i - 30:
            if at[k] <= e < ax[k] and A.direction.iat[k] == -b.direction:
                hit = True; break
            k -= 1
        flags.append(hit)
    B = B.assign(opp=flags, oos=B.entry_utc >= pd.Timestamp("2019-01-01"))
    o, rest = B[B.opp], B[~B.opp]
    r2.append({"strategy": name, "n_opp_trades": len(o), "R_opp": round(o.r.mean(), 3) if len(o) else np.nan,
               "R_other_times": round(rest.r.mean(), 3), "IS_R_opp": round(o[~o.oos].r.mean(), 3) if (~o.oos).any() else np.nan,
               "OOS_R_opp": round(o[o.oos].r.mean(), 3) if o.oos.any() else np.nan,
               "IS_R_rest": round(rest[~rest.oos].r.mean(), 3), "OOS_R_rest": round(rest[rest.oos].r.mean(), 3)})
F2 = pd.DataFrame(r2)
F2["holds_IS_OOS"] = (F2.IS_R_opp > F2.IS_R_rest) & (F2.OOS_R_opp > F2.OOS_R_rest)
print("\n=== F2: X's trades taken OPPOSITE to an open ESP trade (ESP result unknown) vs X's other trades")
print(F2.sort_values("R_opp", ascending=False).to_string(index=False))
F2.to_csv("combo_F2_opposite_while_open.csv", index=False)
