"""ESP + indicator conditions (pre-registered). Research only."""
import json, math, sys
from pathlib import Path
import numpy as np, pandas as pd
OUT = Path(__file__).resolve().parent
PROD = Path(r"<HOME>/XAUUSD_AI_RESEARCH")
sys.path.insert(0, str(PROD))
from xr import indicators as ind  # noqa: E402

def load(tf):
    d = pd.concat([pd.read_parquet(f) for f in sorted((PROD / f"data/historical/{tf}").glob("year=*/part.parquet"))])
    return d.sort_values("time").drop_duplicates("time").reset_index(drop=True)
h4, d1 = load("H4"), load("D1")

def adx(df, n=14):
    up, dn = df.high.diff(), -df.low.diff()
    pdm = np.where((up > dn) & (up > 0), up, 0.0); mdm = np.where((dn > up) & (dn > 0), dn, 0.0)
    tr = pd.concat([df.high - df.low, (df.high - df.close.shift()).abs(), (df.low - df.close.shift()).abs()], axis=1).max(axis=1)
    a = tr.ewm(alpha=1 / n, adjust=False).mean()
    pdi = 100 * pd.Series(pdm).ewm(alpha=1 / n, adjust=False).mean() / a
    mdi = 100 * pd.Series(mdm).ewm(alpha=1 / n, adjust=False).mean() / a
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return dx.ewm(alpha=1 / n, adjust=False).mean()

c = h4.close
a14 = ind.atr(h4)
F = pd.DataFrame({"time": h4.time})
F["ADX14"] = adx(h4)
F["RSI14"] = ind.rsi(c)
F["ATR_pct"] = a14.rolling(500).rank(pct=True)
F["dist_EMA50"] = (c - ind.ema(c, 50)) / a14
e200 = ind.ema(c, 200)
F["EMA200_slope"] = (e200 - e200.shift(20)) / a14
m = ind.macd(c)
hist = m[0] - m[1]                      # MACD line - signal line
F["MACD_hist"] = hist / a14
bb = ind.bollinger(c)
_, up, lo = bb                          # (mid, upper, lower)
F["BB_width_pct"] = ((up - lo) / c).rolling(500).rank(pct=True)
close_t = (h4.time + pd.Timedelta(hours=4)).dt.tz_convert("UTC").dt.tz_localize(None).to_numpy("datetime64[ns]")
d1e = ind.ema(d1.close, 50)
d1_close_t = (d1.time + pd.Timedelta(days=1)).dt.tz_convert("UTC").dt.tz_localize(None).to_numpy("datetime64[ns]")
d1_tr = np.sign((d1.close - d1e).to_numpy())

A = pd.read_parquet(OUT.parent / "signal_conflict/trades_full/ema_stack_pullback_H4.parquet")
A["entry_utc"] = pd.to_datetime(A.entry_utc, utc=True).dt.tz_localize(None).astype("datetime64[ns]")
j = np.searchsorted(close_t, A.entry_utc.to_numpy(), "right") - 1
X = F.iloc[j].reset_index(drop=True)
dr = A.direction.to_numpy()
X["RSI14"] = np.where(dr > 0, X.RSI14, 100 - X.RSI14)
for k in ("dist_EMA50", "EMA200_slope", "MACD_hist"):
    X[k] = X[k] * dr
k1 = np.searchsorted(d1_close_t, A.entry_utc.to_numpy(), "right") - 1
X["D1_trend_agree"] = np.where(d1_tr[k1] * dr > 0, "agree", "against")
hr = A.entry_utc.dt.hour
X["session"] = np.select([hr < 7, hr < 13, hr < 21], ["Asia", "London", "NY"], "Late")
X["weekday"] = A.entry_utc.dt.day_name().str[:3]
X["r"] = A.r.to_numpy()
X["per"] = np.where(A.entry_utc < pd.Timestamp("2015-01-01"), "D", np.where(A.entry_utc < pd.Timestamp("2020-01-01"), "V", "O"))
NUM = ["ADX14", "RSI14", "ATR_pct", "dist_EMA50", "EMA200_slope", "MACD_hist", "BB_width_pct"]
CAT = ["D1_trend_agree", "session", "weekday"]
for k in NUM:
    q = X.loc[X.per == "D", k].quantile([1 / 3, 2 / 3]).to_numpy()
    X[k + "_g"] = np.select([X[k] <= q[0], X[k] <= q[1]], [f"low(<={q[0]:.2f})", f"mid"], f"high(>{q[1]:.2f})")
    X.loc[X[k].isna(), k + "_g"] = "na"
for k in CAT:
    X[k + "_g"] = X[k]

def welch(x, y):
    se = math.sqrt(x.var(ddof=1) / len(x) + y.var(ddof=1) / len(y)); z = (x.mean() - y.mean()) / se
    return z, math.erfc(abs(z) / math.sqrt(2))
rows, tables = [], {}
for k in NUM + CAT:
    g = X[X[k + "_g"] != "na"]
    t = g.pivot_table(index=k + "_g", columns="per", values="r", aggfunc=["mean", "count"])
    tables[k] = t
    dmean = g[g.per == "D"].groupby(k + "_g").r.mean()
    best, worst = dmean.idxmax(), dmean.idxmin()
    vm = g[g.per == "V"].groupby(k + "_g").r.mean(); om = g[g.per == "O"].groupby(k + "_g").r.mean()
    later = g[g.per != "D"]
    z, p = welch(later[later[k + "_g"] == best].r, later[later[k + "_g"] == worst].r)
    rows.append({"indicator": k, "best_on_D": best, "worst_on_D": worst, "D_diff": round(dmean[best] - dmean[worst], 3),
                 "V_diff": round(vm.get(best, np.nan) - vm.get(worst, np.nan), 3), "O_diff": round(om.get(best, np.nan) - om.get(worst, np.nan), 3),
                 "n_best_all": int((g[k + "_g"] == best).sum()), "p_2015_26": p})
R = pd.DataFrame(rows).sort_values("p_2015_26").reset_index(drop=True)
run, holm = 0.0, []
for i, p in enumerate(R.p_2015_26):
    run = max(run, min(1.0, (len(R) - i) * p)); holm.append(run)
R["holm"] = holm
R["USEFUL"] = (R.V_diff > 0) & (R.O_diff > 0) & (R.holm < 0.05) & (R.n_best_all >= 100)
R.to_csv(OUT / "results.csv", index=False)
pd.set_option("display.width", 250)
print(R.round(4).to_string(index=False))
with open(OUT / "group_tables.txt", "w") as fh:
    for k, t in tables.items():
        fh.write(f"\n== {k}\n{t.round(3).to_string()}\n")
print(open(OUT / "group_tables.txt").read())
