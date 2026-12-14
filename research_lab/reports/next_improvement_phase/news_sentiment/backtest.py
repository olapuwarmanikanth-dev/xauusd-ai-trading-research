"""News sentiment backtest (prereg 743fc0fd). RESEARCH ONLY."""
import json, math
from pathlib import Path
import numpy as np, pandas as pd

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[2]
DATA = ROOT / "data/external/gold_news_sinha"
PER = {"D": (2000, 2010), "V": (2011, 2014), "O": (2015, 2019)}
COST = 0.15 + 2 * 0.05


def d1():
    ps = sorted((ROOT / "data/historical/D1").glob("year=*/part.parquet"))
    d = pd.concat([pd.read_parquet(p, columns=["time", "open", "high", "low", "close"]) for p in ps], ignore_index=True)
    d["date"] = pd.to_datetime(d.time, utc=True).dt.tz_convert(None).dt.normalize()
    d = d.sort_values("date").drop_duplicates("date").reset_index(drop=True)
    tr = np.maximum(d.high - d.low, np.maximum((d.high - d.close.shift()).abs(), (d.low - d.close.shift()).abs()))
    d["atr"] = tr.rolling(14).mean()
    return d


def daily_score(h, col, bull, bear):
    g = h.assign(s=np.where(h[col] == bull, 1, np.where(h[col] == bear, -1, 0))).groupby("date").s
    return (g.sum() / g.size()).rename("S")


def trades(S, px, lag):
    """signal on headline date D -> trade the lag-th D1 bar strictly after D, open to close, R = move / ATR known at D."""
    dates = px.date.to_numpy()
    rows = []
    for D, s in S.items():
        if s == 0:
            continue
        k = np.searchsorted(dates, np.datetime64(D), side="right")   # first bar after D
        j = k + lag - 1
        if j >= len(px) or k == 0 or np.isnan(px.atr.iloc[k - 1]):
            continue
        b, atr = px.iloc[j], px.atr.iloc[k - 1]
        mv = b.close - b.open
        rows.append({"D": D, "year": D.year, "side": int(np.sign(s)), "r": (np.sign(s) * mv - COST) / atr,
                     "long_r": (mv - COST) / atr})
    return pd.DataFrame(rows)


def st(x):
    x = np.asarray(x, float); n = len(x)
    if n < 2:
        return {"n": n}
    t = x.mean() / x.std(ddof=1) * math.sqrt(n)
    return {"n": n, "mean": round(float(x.mean()), 4), "sum": round(float(x.sum()), 2), "t": round(float(t), 2),
            "win": round(float((x > 0).mean() * 100), 1)}


def evaluate(t):
    return {k: {**st(t[(t.year >= a) & (t.year <= b)].r), "always_long_mean":
                st(t[(t.year >= a) & (t.year <= b)].long_r).get("mean")} for k, (a, b) in PER.items()}


def main():
    h = pd.concat([pd.read_parquet(DATA / "train.parquet"), pd.read_parquet(DATA / "test.parquet")], ignore_index=True)
    h["hid"] = range(len(h))
    lab = pd.read_csv(OUT / "labels.csv").drop_duplicates("hid", keep="last")
    h = h.merge(lab, on="hid", how="inner")
    h["date"] = pd.to_datetime(h.Dates, dayfirst=True, errors="coerce")
    h = h.dropna(subset=["date"])
    h["llm3"] = h.llm.str.replace("NEUTRAL_MISSING", "NEUTRAL")
    px = d1()
    res = {"n_headlines": int(len(h)), "missing_llm": int((h.llm == "NEUTRAL_MISSING").sum()),
           "agreement": pd.crosstab(h["Price Sentiment"], h.llm3).to_dict()}
    S_llm = daily_score(h, "llm3", "BULLISH", "BEARISH")
    S_hum = daily_score(h, "Price Sentiment", "positive", "negative")
    for name, S in (("LLM", S_llm), ("HUMAN", S_hum)):
        for lag in (1, 2):
            res[f"{name}_lag{lag}"] = evaluate(trades(S, px, lag))
    # same-day sanity (NOT tradable): bar of date D itself
    same = px.set_index("date")
    sd = S_llm[S_llm != 0].to_frame().join(same[["open", "close", "atr"]], how="inner")
    res["sanity_same_day_corr"] = round(float(np.corrcoef(sd.S, (sd.close - sd.open) / sd.atr)[0, 1]), 3)
    # random placebo on OOS lag 1: shuffle LLM labels across headlines
    rng = np.random.default_rng(11)
    oos = lambda t: t[(t.year >= 2015) & (t.year <= 2019)].r.sum()
    real = oos(trades(S_llm, px, 1))
    rnd = []
    for _ in range(200):
        hh = h.assign(llm3=rng.permutation(h.llm3.to_numpy()))
        rnd.append(oos(trades(daily_score(hh, "llm3", "BULLISH", "BEARISH"), px, 1)))
    res["placebo_oos_sumR"] = {"real": round(float(real), 2), "random_p95": round(float(np.percentile(rnd, 95)), 2)}
    o, v = res["LLM_lag1"]["O"], res["LLM_lag1"]["V"]
    res["verdict"] = "USEFUL" if (v.get("mean", 0) > 0 and o.get("mean", 0) > 0 and o.get("t", 0) >= 2.0
                                  and real > res["placebo_oos_sumR"]["random_p95"]
                                  and o["mean"] > (o.get("always_long_mean") or 0)) else "REJECTED"
    (OUT / "results.json").write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps({k: v for k, v in res.items() if k != "agreement"}, indent=1, default=str))


if __name__ == "__main__":
    main()
