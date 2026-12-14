"""Entry-precision study (READ-ONLY research, 2026-12-08). Changes nothing in code, config or databases.

Question (operator): at SL hits / risk rejections, could the agent have entered at a better 'pin-point' price
with a smaller stop, so fewer SL losses and fewer below_min_lot rejections?

For each recorded trade of a finished replay (default E2, plus E5a) using M1 bid bars (+ recorded spread for ask):
  1. MAE / MFE in units of the agent's stop distance D (|entry - stop|), until the recorded exit.
  2. Limit-entry simulation: instead of a market entry, a limit order f*D better than the market entry
     (BUY: entry - f*D), valid W hours; SAME stop and target levels (so risk shrinks to (1-f)*D and R grows).
     Fill -> walk M1 to stop / target / original expiry. Same bar touching stop and target -> stop (conservative).
     Unfilled -> trade missed (its original P/L is lost, good or bad).
This is a skip-based approximation: in a real replay a different entry changes later trades (path dependence).
Usage: python entry_precision_study.py EXP_NAME [EXP_NAME ...]"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
EXP = ROOT / "reports" / "next_improvement_phase" / "experiments"
OUT = Path(__file__).resolve().parent
FRACS = [0.25, 0.5]
WINDOWS_H = [4, 24]


def load_m1(years):
    parts = []
    for y in years:
        d = pd.read_parquet(ROOT / "data" / "historical" / "M1" / f"year={y}", columns=["time", "high", "low", "close", "spread"])
        parts.append(d)
    d = pd.concat(parts, ignore_index=True)
    t = d.time.dt.tz_convert("UTC").dt.tz_localize(None).values.astype("datetime64[m]").astype(np.int64)
    return t, d.high.values, d.low.values, d.close.values, d.spread.values * 0.01


def idx(T, ts):
    return int(np.searchsorted(T, np.datetime64(ts.tz_localize(None), "m").astype(np.int64)))


def walk(H, L, S, i0, i1, buy, stop, target):
    """first exit after fill bar i0 (inclusive) up to i1 (exclusive). returns (exit_price, reason, i)"""
    h, l, s = H[i0:i1], L[i0:i1], S[i0:i1]
    if buy:
        hs, ht = l <= stop, h >= target
    else:
        hs, ht = h + s >= stop, l + s <= target
    a = np.argmax(hs) if hs.any() else None
    b = np.argmax(ht) if ht.any() else None
    if a is not None and (b is None or a <= b):
        return stop, "SL", i0 + a
    if b is not None:
        return target, "TP", i0 + b
    return None, "EXPIRE", i1 - 1


def study(name, T, H, L, C, S):
    t = pd.read_csv(EXP / name / "report" / "replay_trades.csv")
    for c in ("entry_utc", "exit_utc", "expire"):
        t[c] = pd.to_datetime(t[c], utc=True, format="mixed")
    rows = []
    for r in t.itertuples():
        buy = r.side == "BUY"
        D = abs(r.entry - r.stop)
        i0, i1 = idx(T, r.entry_utc), idx(T, r.exit_utc) + 1
        h, l, s = H[i0:i1], L[i0:i1], S[i0:i1]
        if len(h) == 0 or D <= 0:
            continue
        if buy:
            mae, mfe = r.entry - l.min(), h.max() - r.entry
        else:
            mae, mfe = (h + s).max() - r.entry, r.entry - (l + s).min()
        row = {"strategy": r.strategy, "tf": r.tf, "side": r.side, "entry_utc": r.entry_utc, "reason": r.reason,
               "pnl_usd": r.pnl_usd, "D": round(D, 2), "mae_D": round(mae / D, 3), "mfe_D": round(mfe / D, 3),
               "minutes_to_exit": int((r.exit_utc - r.entry_utc).total_seconds() // 60), "split": r.split}
        ie = idx(T, r.expire) if pd.notna(r.expire) else i1
        for f in FRACS:
            lim = r.entry - f * D if buy else r.entry + f * D
            for w in WINDOWS_H:
                iw = min(idx(T, r.entry_utc + pd.Timedelta(hours=w)), ie)
                hh, ll, ss = H[i0:iw], L[i0:iw], S[i0:iw]
                if len(hh) == 0:
                    row[f"f{f}_w{w}_pnl"], row[f"f{f}_w{w}_res"] = 0.0, "MISS"
                    continue
                fill = (ll + ss <= lim) if buy else (hh >= lim)       # BUY limit fills on ask, SELL on bid
                if not fill.any():
                    row[f"f{f}_w{w}_pnl"], row[f"f{f}_w{w}_res"] = 0.0, "MISS"
                    continue
                k = i0 + int(np.argmax(fill))
                px, why, j = walk(H, L, S, k, max(ie, k + 1), buy, r.stop, r.target)
                if px is None:
                    px = C[j] + (S[j] if not buy else 0.0)
                pnl = ((px - lim) if buy else (lim - px)) * 100 * float(r.lots) - 0.15 * 100 * float(r.lots)
                row[f"f{f}_w{w}_pnl"], row[f"f{f}_w{w}_res"] = round(pnl, 2), why
        rows.append(row)
    o = pd.DataFrame(rows)
    o.to_csv(OUT / f"{name}_entry_precision_trades.csv", index=False)
    res = {"experiment": name, "trades": len(o), "original_pnl": round(o.pnl_usd.sum(), 2)}
    for g, d in o.groupby("reason"):
        res[f"{g}_count"] = len(d)
        res[f"{g}_mae_D_median"] = round(float(d.mae_D.median()), 3)
        res[f"{g}_mfe_D_median"] = round(float(d.mfe_D.median()), 3)
    tp = o[o.reason == "TP"]
    sl = o[o.reason == "SL"]
    res["TP_winners_mae_below_25pct_D"] = round(float((tp.mae_D < 0.25).mean()), 3) if len(tp) else None
    res["TP_winners_mae_below_50pct_D"] = round(float((tp.mae_D < 0.5).mean()), 3) if len(tp) else None
    res["SL_losers_mfe_above_1R_first"] = round(float((sl.mfe_D >= 1.0).mean()), 3) if len(sl) else None
    res["SL_losers_mfe_below_0p25R"] = round(float((sl.mfe_D < 0.25).mean()), 3) if len(sl) else None
    res["SL_hit_within_4h"] = round(float((sl.minutes_to_exit <= 240).mean()), 3) if len(sl) else None
    res["stop_distance_median"] = round(float(o.D.median()), 2)
    res["stop_distance_le_4p35"] = int((o.D <= 4.35).sum())
    sims = {}
    for f in FRACS:
        for w in WINDOWS_H:
            k = f"f{f}_w{w}"
            filled = o[o[f"{k}_res"] != "MISS"]
            missed = o[o[f"{k}_res"] == "MISS"]
            sims[k] = {"filled": len(filled), "missed": len(missed),
                       "missed_original_TP": int((missed.reason == "TP").sum()),
                       "missed_original_SL": int((missed.reason == "SL").sum()),
                       "sim_SL": int((filled[f"{k}_res"] == "SL").sum()), "sim_TP": int((filled[f"{k}_res"] == "TP").sum()),
                       "sim_pnl": round(float(filled[f"{k}_pnl"].sum()), 2),
                       "sim_pnl_by_split": {s: round(float(v), 2) for s, v in filled.groupby("split")[f"{k}_pnl"].sum().items()},
                       "orig_pnl_by_split": {s: round(float(v), 2) for s, v in o.groupby("split").pnl_usd.sum().items()},
                       "new_risk_median_usd_at_0.01": round(float(((1 - f) * o.D).median()), 2)}
    res["limit_entry_sim"] = sims
    return res


if __name__ == "__main__":
    names = sys.argv[1:] or ["E2_corrected_execution"]
    T, H, L, C, S = load_m1(range(2014, 2027))
    allr = [study(n, T, H, L, C, S) for n in names]
    (OUT / "entry_precision_summary.json").write_text(json.dumps(allr, indent=1, default=str), encoding="utf-8")
    print(json.dumps(allr, indent=1, default=str))
