"""Skill 3 - trade post-mortem (research only, 2026-12-09). Every E6_3 lab trade 2014-2026 (the same trades as all
E6 studies) is replayed on M1 to measure its path: MFE (max favourable excursion, in R) before the exit and the time
to the exit. Losses are classified (fixed definitions, no tuning):
  WRONG_FROM_START   SL with MFE < 0.3 R            (thesis / entry wrong)
  SMALL_DIP          SL with 0.3 <= MFE < 1.0 R      (worked a little, then failed)
  RIGHT_THEN_WRONG   SL with MFE >= 1.0 R            (was right; the exit gave it back)
  FAST_STOP          subset: SL within 4 h of entry (noise / timing)
Learning check (pre-stated): a loss type is "predictable" only if its share differs between as-of conditions (vol
label, session, side) by >= 10 points in TRAIN 2014-21 AND the same direction holds in 2022-26.
Usage: python s3_post_mortem.py"""
import json
from pathlib import Path
import numpy as np
import pandas as pd
ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
E6 = ["ema_stack_pullback H4", "ema_pullback H4", "atr_breakout H4"]
t = pd.read_csv(ROOT / "reports/next_improvement_phase/strategy_validation/lab_trades_with_asof_regime.csv")
t = t[t.strategy.isin(E6)].copy()
for c in ("entry_utc", "exit_utc"):
    t[c] = pd.to_datetime(t[c], utc=True, format="mixed")
m1 = pd.concat([pd.read_parquet(ROOT / "data/historical/M1" / f"year={y}", columns=["time", "high", "low"])
                for y in range(2014, 2027)], ignore_index=True)
T = m1.time.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy().astype("datetime64[m]").astype(np.int64)
H, L = m1.high.to_numpy(), m1.low.to_numpy()
mn = lambda s: s.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy().astype("datetime64[m]").astype(np.int64)
e, x = mn(t.entry_utc), mn(t.exit_utc)
mfe = []
for i in range(len(t)):
    a, b = np.searchsorted(T, e[i], "right"), np.searchsorted(T, x[i], "left")
    risk = abs(t.entry.iat[i] - t.stop.iat[i])
    if b <= a or risk <= 0:
        mfe.append(0.0); continue
    fav = (H[a:b].max() - t.entry.iat[i]) if t.direction.iat[i] > 0 else (t.entry.iat[i] - L[a:b].min())
    mfe.append(max(fav, 0) / risk)
t["mfe_r"] = mfe
t["hold_h"] = (t.exit_utc - t.entry_utc).dt.total_seconds() / 3600
t["sl"] = t.r <= -0.9
t["kind"] = np.where(~t.sl, "NOT_SL", np.where(t.mfe_r < 0.3, "WRONG_FROM_START", np.where(t.mfe_r < 1.0, "SMALL_DIP", "RIGHT_THEN_WRONG")))
t["fast"] = t.sl & (t.hold_h < 4)
h = t.entry_utc.dt.hour
t["session"] = np.select([h < 7, h < 13], ["Asia", "London"], "NewYork")
t["period"] = np.where(t.split == "train", "train", "2022_26")
t.to_csv(OUT / "s3_post_mortem_trades.csv", index=False)
sl = t[t.sl]
res = {"trades": int(len(t)), "sl": int(len(sl)), "sl_share_by_kind": sl.kind.value_counts(normalize=True).round(3).to_dict(),
       "fast_stop_share_of_sl": round(float(sl.fast.mean()), 3),
       "mean_R_by_kind_all": t.groupby("kind").r.mean().round(3).to_dict(),
       "winners_mfe_median": round(float(t[~t.sl].mfe_r.median()), 2), "by_period": {}}
for p, g in sl.groupby("period"):
    res["by_period"][p] = g.kind.value_counts(normalize=True).round(3).to_dict()
pred = []
for feat in ("vol", "session", "side"):
    for kind in ("WRONG_FROM_START", "RIGHT_THEN_WRONG"):
        tr = sl[sl.period == "train"].groupby(feat).kind.apply(lambda s: (s == kind).mean())
        te = sl[sl.period == "2022_26"].groupby(feat).kind.apply(lambda s: (s == kind).mean())
        if len(tr) < 2:
            continue
        hi, lo = tr.idxmax(), tr.idxmin()
        gap_tr = tr[hi] - tr[lo]
        gap_te = te.get(hi, np.nan) - te.get(lo, np.nan)
        pred.append({"feature": feat, "kind": kind, "train_high": hi, "train_low": lo, "train_gap_pts": round(gap_tr * 100, 1),
                     "later_gap_pts": round(gap_te * 100, 1), "predictable": bool(gap_tr >= 0.10 and gap_te > 0)})
res["predictability"] = pred
(OUT / "s3_post_mortem.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
print(json.dumps(res, indent=1))
