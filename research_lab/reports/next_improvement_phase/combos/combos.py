"""Pairwise combos A|B per TF from the grand-sweep trade files (see PREREGISTRATION.md). Writes combos.csv."""
import sys
from pathlib import Path
import numpy as np
import pandas as pd

TR = Path("../grand_sweep/trades")
rows = []
for tf in sys.argv[1:] or ["D1", "H4", "H1", "M30", "M15", "M5", "M1"]:
    fam = {}
    for f in sorted(TR.glob(f"*_{tf}.parquet")):
        name = f.stem[: -len(tf) - 1]
        x = pd.read_parquet(f)
        if not len(x) or "r_net" not in x:          # zero-trade family (same handling as analyze.py)
            continue
        x = x[["entry_utc", "exit_utc", "direction", "r_net"]]
        x = x.sort_values("entry_utc")
        e = x.entry_utc.astype("int64").to_numpy(); xx = x.exit_utc.astype("int64").to_numpy()
        yr = x.entry_utc.dt.year.to_numpy()
        per = np.where(yr <= 2014, 0, np.where(yr <= 2019, 1, 2))
        fam[name] = (e, xx, x.direction.to_numpy(), x.r_net.to_numpy(), per, np.maximum.accumulate(xx))
    names = list(fam)
    for a in names:
        ea, _, da, ra, pa, _ = fam[a]
        for b in names:
            if a == b:
                continue
            eb, xb, db, _, _, _ = fam[b]
            i = np.searchsorted(eb, ea, side="right") - 1
            ok = i >= 0
            j = np.where(ok, i, 0)
            ok &= (xb[j] > ea) & (db[j] == da)
            r, p = ra[ok], pa[ok]
            rec = {"tf": tf, "A": a, "B": b, "n": int(ok.sum()), "R": float(r.sum())}
            for k, lab in enumerate("DVO"):
                rr = r[p == k]
                rec[lab + "_n"], rec[lab + "_R"] = len(rr), float(rr.sum())
                rec[lab + "_mean"] = float(rr.mean()) if len(rr) else 0.0
                rec[lab + "_t"] = float(rr.mean() / (rr.std(ddof=1) / np.sqrt(len(rr)))) if len(rr) > 2 and rr.std() > 0 else 0.0
            rows.append(rec)
    print(tf, len(names), "families", flush=True)
pd.DataFrame(rows).to_csv("combos.csv", index=False)
print("rows", len(rows))
