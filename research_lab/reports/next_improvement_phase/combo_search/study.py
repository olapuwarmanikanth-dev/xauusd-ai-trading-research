"""Strategy-combination search (pre-registered, PREREGISTRATION.md sha f42a45b9...). Research only."""
import glob, json
from pathlib import Path
import numpy as np, pandas as pd
OUT = Path(__file__).resolve().parent
SRC = OUT.parent / "signal_conflict/trades_full"
W = np.timedelta64(8, "h")
D1, D2 = pd.Timestamp("2015-01-01"), pd.Timestamp("2020-01-01")
T = {}
for f in sorted(glob.glob(str(SRC / "*.parquet"))):
    n = Path(f).stem
    t = pd.read_parquet(f)[["entry_utc", "direction", "r"]].copy()
    t["entry_utc"] = pd.to_datetime(t.entry_utc, utc=True).dt.tz_localize(None).astype("datetime64[ns]")
    t = t.sort_values("entry_utc").reset_index(drop=True)
    t["per"] = np.where(t.entry_utc < D1, "D", np.where(t.entry_utc < D2, "V", "O"))
    T[n] = t
names = list(T)

def agree_mask(A, bt, bd):
    e = A.entry_utc.to_numpy()
    lo, hi = np.searchsorted(bt, e - W, "left"), np.searchsorted(bt, e, "right")
    ad = A.direction.to_numpy()
    return np.array([(bd[l:h] == d).any() for l, h, d in zip(lo, hi, ad)])

def c1(rng=None):
    rows = []
    for a in names:
        A = T[a]
        for b in names:
            if a == b:
                continue
            B = T[b]
            bd = B.direction.to_numpy() if rng is None else rng.choice([-1, 1], len(B))
            m = agree_mask(A, B.entry_utc.to_numpy(), bd)
            row = {"A": a, "B": b}
            for p in "DVO":
                sel = (A.per == p).to_numpy()
                row[f"{p}_n"] = int((m & sel).sum())
                row[f"{p}_R_combo"] = float(A.r[m & sel].mean()) if (m & sel).any() else np.nan
                row[f"{p}_R_A"] = float(A.r[sel].mean())
            rows.append(row)
    R = pd.DataFrame(rows)
    R["disc_ok"] = (R.D_n >= 30) & (R.D_R_combo > R.D_R_A) & (R.D_R_combo > 0)
    R["kept"] = R.disc_ok & (R.V_n >= 15) & (R.V_R_combo > R.V_R_A)
    return R

R = c1()
R.to_csv(OUT / "c1_pairs.csv", index=False)
K = R[R.kept].sort_values("D_R_combo", ascending=False)
rng = np.random.default_rng(20261210)
plac = [int(c1(rng).kept.sum()) for _ in range(200)]
p95 = float(np.percentile(plac, 95))
# C2 consensus
allt = []
for a in names:
    A = T[a]
    votes = np.zeros(len(A), int)
    for b in names:
        if b != a:
            votes += agree_mask(A, T[b].entry_utc.to_numpy(), T[b].direction.to_numpy())
    allt.append(A.assign(strategy=a, votes=votes))
X = pd.concat(allt, ignore_index=True)
c2 = []
for k in range(0, 9):
    row = {"k": k}
    for p in "DVO":
        g = X[(X.per == p) & (X.votes >= k)]
        row[f"{p}_n"], row[f"{p}_R"] = len(g), round(float(g.r.mean()), 4) if len(g) else np.nan
    c2.append(row)
C2 = pd.DataFrame(c2)
cand = C2[(C2.k >= 1) & (C2.D_n >= 100)]
kbest = int(cand.sort_values("D_R", ascending=False).k.iat[0])
summary = {"c1_pairs": len(R), "c1_disc_ok": int(R.disc_ok.sum()), "c1_kept": int(R.kept.sum()),
           "placebo_kept_mean": float(np.mean(plac)), "placebo_kept_p95": p95,
           "c1_beats_placebo": bool(R.kept.sum() > p95),
           "c1_kept_oos_better": int(((K.O_R_combo > K.O_R_A) & (K.O_R_combo > 0)).sum()),
           "c2_k_best_discovery": kbest, "c2_table": C2.to_dict("records")}
(OUT / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
pd.set_option("display.width", 260); pd.set_option("display.max_rows", 80)
print(json.dumps({k: v for k, v in summary.items() if k != "c2_table"}, indent=1))
print("\nC1 kept pairs (top 25 by DISCOVERY), OOS shown unchanged:")
print(K[["A","B","D_n","D_R_combo","D_R_A","V_n","V_R_combo","V_R_A","O_n","O_R_combo","O_R_A"]].round(3).head(25).to_string(index=False))
print("\nC2 consensus (all strategies' trades, votes = other strategies agreeing):")
print(C2.to_string(index=False))
