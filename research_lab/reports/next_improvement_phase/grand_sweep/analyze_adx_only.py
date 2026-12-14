"""ADX-only (no H4 direction) variant of the grand sweep (prereg PREREG_ADX_ONLY.md). RESEARCH ONLY."""
import json
import numpy as np, pandas as pd
import analyze as A

TFS = ["H1", "M30", "M15", "M5", "M1"]


def adx_table(tf, h):
    d = A.load(tf)
    a = A.adx(d.high.to_numpy(), d.low.to_numpy(), d.close.to_numpy())
    return pd.DataFrame({"avail": (d.time + pd.Timedelta(hours=h)).astype("datetime64[us, UTC]"),
                         "ok": a >= 20}).sort_values("avail")


def main():
    tabs = {"ADX_H1": adx_table("H1", 1), "ADX_H4": adx_table("H4", 4)}
    rows = []
    for tf in TFS:
        for f in A.FAMS:
            p = A.CACHE / f"{f}_{tf}.parquet"
            if not p.exists():
                continue
            t0 = pd.read_parquet(p)
            if "r_net" not in t0:
                continue
            t0 = t0[["entry_utc", "r_net"]].assign(entry_utc=lambda x: pd.to_datetime(x.entry_utc, utc=True))
            t0 = t0.sort_values("entry_utc")
            for v, tab in tabs.items():
                t = pd.merge_asof(t0, tab, left_on="entry_utc", right_on="avail")
                t = t[t.ok.fillna(False).astype(bool)]
                row = {"variant": v, "family": f, "tf": tf}
                for k in A.PER:
                    s = A.stats(A.per(t, k).r_net)
                    row.update({f"{k}_{m}": x for m, x in s.items()})
                row["A"] = bool(row["D_n"] >= 100 and (row["D_pf"] or 0) > 1.15 and (row["D_mean"] or 0) > 0
                                and (row["D_t"] or 0) >= 2.5)
                row["B"] = bool(row["A"] and (row["V_pf"] or 0) > 1.10 and (row["V_mean"] or 0) > 0)
                row["C"] = bool(row["B"] and (row["O_pf"] or 0) > 1.10 and (row["O_mean"] or 0) > 0)
                rows.append(row)
    df = pd.DataFrame(rows)
    hp = A.holm({f"{r.variant}|{r.family}|{r.tf}": r.D_p for r in df.itertuples()})
    df["holm_p"] = [hp[f"{r.variant}|{r.family}|{r.tf}"] for r in df.itertuples()]
    df.to_csv(A.OUT / "screen_adx_only.csv", index=False)
    main_s = pd.read_csv(A.OUT / "screen.csv")
    main_s = main_s[main_s.tf.isin(TFS)]
    summ = {"N": len(df), "per_variant": {v: {"A": int(g.A.sum()), "B": int(g.B.sum()), "C": int(g.C.sum()),
                                              "D_pf_gt1": int((g.D_pf > 1).sum()), "all3_pf_gt1":
                                              int(((g.D_pf > 1) & (g.V_pf > 1) & (g.O_pf > 1)).sum())}
                                          for v, g in df.groupby("variant")},
            "main_sweep_same_tfs": {"A": int(main_s.A.fillna(False).sum()), "B": int(main_s.B.fillna(False).sum()),
                                    "C": int(main_s.C.fillna(False).sum()), "D_pf_gt1": int((main_s.D_pf > 1).sum()),
                                    "all3_pf_gt1": int(((main_s.D_pf > 1) & (main_s.V_pf > 1) & (main_s.O_pf > 1)).sum())},
            "survivors_C": df[df.C][["variant", "family", "tf", "D_n", "D_pf", "D_t", "V_pf", "O_pf", "O_t", "holm_p"]
                                    ].to_dict("records")}
    (A.OUT / "summary_adx_only.json").write_text(json.dumps(summ, indent=1, default=str))
    print(json.dumps(summ, indent=1, default=str))
    print(df.sort_values("D_t", ascending=False)[["variant", "family", "tf", "D_n", "D_pf", "D_t", "V_pf", "O_pf"]].head(8).to_string())


if __name__ == "__main__":
    main()
