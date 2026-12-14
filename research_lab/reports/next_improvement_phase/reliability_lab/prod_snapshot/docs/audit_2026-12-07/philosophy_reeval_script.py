"""READ-ONLY re-evaluation for TRADING_PHILOSOPHY_VALIDATION.md. Reads parquet + store; writes only to scratchpad."""
import json, sys
sys.path.insert(0, r"<HOME>/XAUUSD_AI_RESEARCH")
import numpy as np, pandas as pd
from xr import config, exits
from xr.data.store import Store
s = config.load(); st = Store(s.path("historical")); lab = s.root / "data/processed/regime_lab"
sp = {k: (pd.Timestamp(a, tz="UTC"), pd.Timestamp(b, tz="UTC")) for k, (a, b) in s.splits.items()}
h1 = st.read("H1", pd.Timestamp("2013-12-01", tz="UTC")); H = exits.prepare(h1)
m1 = st.read("M1", pd.Timestamp("2024-06-01", tz="UTC"))
rng = np.random.default_rng(7)
names = ["dual_thrust M15", "ema_stack_pullback H4", "triangle_breakout H1", "rsi_reversion H4", "bos_choch H4", "ichimoku H4"]
def split(t):
    e = pd.to_datetime(t.entry_utc, utc=True)
    return np.select([e < sp["validation"][0], e < sp["oos"][0], e < sp["forward"][0]], ["train", "validation", "oos"], "forward")
def boot(x, n=5000):
    if len(x) < 5: return [None, None]
    m = rng.choice(x, (n, len(x))).mean(1); return [round(float(np.percentile(m, 2.5)), 3), round(float(np.percentile(m, 97.5)), 3)]
out = {}
for nm in names:
    f, tf = nm.split()
    tr = pd.read_parquet(lab / f"trades_{f}_{tf}.parquet").reset_index(drop=True)
    tr["split"] = split(tr); tr["year"] = pd.to_datetime(tr.entry_utc, utc=True).dt.year
    risk = (tr.entry - tr.stop).abs()
    o = {"n": {k: int((tr.split == k).sum()) for k in ("train", "validation", "oos", "forward")}}
    o["base_exp"] = {k: round(float(tr.r[tr.split == k].mean()), 4) for k in ("train", "validation", "oos", "forward") if (tr.split == k).any()}
    o["base_ci_oos"] = boot(tr.r[tr.split == "oos"].to_numpy())
    o["base_ci_trainval"] = boot(tr.r[tr.split.isin(["train", "validation"])].to_numpy())
    for extra in (0.30, 0.60):   # spread stress: extra $ per round trip
        o[f"base_exp_oos_extra_{extra}"] = round(float((tr.r - extra / risk)[tr.split == "oos"].mean()), 4)
    inv = {}
    for cost in (0.30, 0.60, 1.00):
        r = exits.apply(tr, H, "invalidation", cost=cost)
        d = (r - tr.r)
        inv[cost] = {k: round(float(r[tr.split == k].mean()), 4) for k in ("train", "validation", "oos", "forward") if (tr.split == k).any()}
        if cost == 0.30:
            o["inv_fired_pct"] = round(float((d != 0).mean() * 100), 1)
            tv = tr.split.isin(["train", "validation"])
            o["inv_diff_trainval"] = round(float(d[tv].mean()), 4); o["inv_diff_ci_trainval"] = boot(d[tv].to_numpy())
            o["inv_diff_ci_oos"] = boot(d[tr.split == "oos"].to_numpy())
            yd = pd.DataFrame({"y": tr.year, "d": d}).groupby("y").d.agg(["mean", "size"])
            yd = yd[yd["size"] >= 5]
            o["inv_years_better"] = f"{int((yd['mean'] > 0).sum())}/{len(yd)}"
            # of trades that invalidation cut, how many would have WON (hit TP) if held
            cut = d != 0
            o["inv_cut_would_win_pct"] = round(float((tr.r[cut] > 0).mean() * 100), 1) if cut.any() else None
            o["inv_cut_saved_r"] = round(float(d[cut & (tr.r < 0)].sum()), 1); o["inv_cut_lost_r"] = round(float(d[cut & (tr.r > 0)].sum()), 1)
    o["inv_exp"] = inv
    # entry deviation: live decision ~1 min after the close at the M1 close (+spread for a BUY) vs backtest entry
    t2 = tr[pd.to_datetime(tr.entry_utc, utc=True) >= m1.time.iat[0] + pd.Timedelta(days=1)].tail(300)
    mm = m1.set_index("time")
    devs = []
    for t in t2.itertuples():
        k = pd.Timestamp(t.entry_utc)          # M1 bar starting at the close -> its close is the price ~1 min later
        if k not in mm.index: continue
        b = mm.loc[k]; px = float(b.close) + (max(float(b.spread) * 0.01, s["costs"]["spread_floor"]) if t.direction == 1 else 0)
        dev = (px - t.entry) * t.direction    # + = live entry worse than the backtest
        devs.append((dev, dev / abs(t.entry - t.stop)))
    if devs:
        a = np.array(devs)
        o["entry_dev"] = {"n": len(a), "median_usd": round(float(np.median(a[:, 0])), 2), "p90_abs_usd": round(float(np.percentile(np.abs(a[:, 0]), 90)), 2),
                          "median_r": round(float(np.median(a[:, 1])), 4), "p90_abs_r": round(float(np.percentile(np.abs(a[:, 1]), 90)), 4),
                          "mean_r": round(float(a[:, 1].mean()), 4)}
    o["median_stop_usd_last300"] = round(float((t2.entry - t2.stop).abs().median()), 2)
    o["median_hold_h"] = round(float(((pd.to_datetime(tr.exit_utc, utc=True) - pd.to_datetime(tr.entry_utc, utc=True)).dt.total_seconds() / 3600).median()), 1)
    out[nm] = o
    print(nm, json.dumps(o, default=str))
json.dump(out, open(sys.argv[1], "w"), indent=1, default=str)
