"""Final quick checks on recorded lab trades (research only, 2026-12-09). No recomputation of strategies.
1. COST/STOP: exp R by stop-distance bucket (round-trip cost ~ $0.35/oz is a larger share of small stops).
2. NEWS: entries within +-2h of FOMC / NFP (data/context/calendar.parquet, UTC, DST-aware; rule-generated NFP dates
   can be off on holiday weeks) vs other entries.
3. HEAT CAP: PYRAMID_MAX3 / MAX3_ANY with total open stop risk <= X % of closed equity, X picked on TRAIN only
   (score = train net / train max DD), then validation / oos / forward reported unchanged.
Universes: E6_3 and ALL20. 0.01 lot = 1 oz, $500 start. Usage: python final_checks.py"""
import json
from pathlib import Path
import numpy as np
import pandas as pd
ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
E6 = ["ema_stack_pullback H4", "ema_pullback H4", "atr_breakout H4"]
lab = pd.read_csv(ROOT / "reports/next_improvement_phase/strategy_validation/lab_trades_with_asof_regime.csv")
for c in ("entry_utc", "exit_utc"):
    lab[c] = pd.to_datetime(lab[c], utc=True, format="mixed")
lab["stop_dist"] = (lab.entry - lab.stop).abs()
SPLITS = ["train", "validation", "oos", "forward"]


def er(t):
    return {s: (round(float(t[t.split == s].r.mean()), 3), int((t.split == s).sum())) for s in SPLITS}


res = {"cost_stop": {}, "news": {}, "heat": {}}
cal = pd.read_parquet(ROOT / "data/context/calendar.parquet")
ev = cal.time.astype("int64").to_numpy() // 60_000_000_000  # minutes? (us -> handled below)
ev = (cal.time.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy().astype("datetime64[m]").astype(np.int64))
evt = cal.event.to_numpy()
em = lab.entry_utc.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy().astype("datetime64[m]").astype(np.int64)
xm = lab.exit_utc.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy().astype("datetime64[m]").astype(np.int64)
idx = np.searchsorted(ev, em)
near = np.zeros(len(lab), bool); kind = np.array([""] * len(lab), dtype=object)
for k in (idx - 1, idx):
    ok = (k >= 0) & (k < len(ev))
    d = np.full(len(lab), 10 ** 9); d[ok] = np.abs(ev[k[ok]] - em[ok])
    hit = d <= 120
    near |= hit; kind[hit] = evt[k[hit]]
lab["near_news"] = near; lab["news_kind"] = kind
# event during the hold (entry before event, exit after)
j = np.searchsorted(ev, em, "right")
lab["event_in_hold"] = (j < len(ev)) & (ev[np.minimum(j, len(ev) - 1)] < xm)

for uni, t in (("E6_3", lab[lab.strategy.isin(E6)]), ("ALL20", lab)):
    b = pd.cut(t.stop_dist, [0, 5, 10, 20, 40, 1e9], labels=["<$5", "$5-10", "$10-20", "$20-40", ">$40"])
    res["cost_stop"][uni] = {str(k): er(g) for k, g in t.groupby(b, observed=True)}
    res["news"][uni] = {"entry_within_2h_FOMC": er(t[t.news_kind == "FOMC"]), "entry_within_2h_NFP": er(t[t.news_kind == "NFP"]),
                        "other_entries": er(t[~t.near_news]), "event_during_hold": er(t[t.event_in_hold]),
                        "no_event_during_hold": er(t[~t.event_in_hold])}


def sim(t, cap, heat_pct, pyramid):
    t = t.sort_values("entry_utc").reset_index(drop=True)
    e = t.entry_utc.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy().astype("datetime64[m]").astype(np.int64)
    x = t.exit_utc.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy().astype("datetime64[m]").astype(np.int64)
    closed, op, done = 500.0, [], []
    for i in range(len(t)):
        keep = []
        for p in sorted(op, key=lambda p: p["x"]):
            if p["x"] <= e[i]:
                closed += p["pnl"]; done.append(p)
            else:
                keep.append(p)
        op = keep
        if len(op) >= cap:
            continue
        side, en = int(t.direction[i]), float(t.entry[i])
        if pyramid and op and (any(p["s"] != side for p in op) or any((en - p["e"]) * side <= 0 for p in op)):
            continue
        risk = float(t.stop_dist[i]) + 0.25
        if heat_pct and op and sum(p["r"] for p in op) + risk > closed * heat_pct / 100:
            continue
        if closed - sum(p["m"] for p in op) < en / 100:
            continue
        op.append({"x": int(x[i]), "pnl": float(t.pnl_usd[i]), "s": side, "e": en, "r": risk, "m": en / 100, "split": t.split[i]})
    for p in sorted(op, key=lambda p: p["x"]):
        closed += p["pnl"]; done.append(p)
    d = pd.DataFrame(done).sort_values("x")
    eq = 500 + d.pnl.cumsum(); pk = eq.cummax().clip(lower=500)
    by = {}
    for s in SPLITS:
        g = d[d.split == s]
        if len(g):
            # split-local DD on the global equity path
            q = eq[d.split == s]; pq = pk[d.split == s]
            by[s] = {"net": round(float(g.pnl.sum()), 2), "maxdd%": round(float(((pq - q) / pq).max() * 100), 1), "n": int(len(g))}
    return {"final": round(float(eq.iloc[-1]), 2), "maxdd%": round(float(((pk - eq) / pk).max() * 100), 1),
            "lowest": round(float(eq.min()), 2), "trades": int(len(d)), "by_split": by}


for uni, t in (("E6_3", lab[lab.strategy.isin(E6)]), ("ALL20", lab)):
    res["heat"][uni] = {"ONE": sim(t, 1, None, False)}
    for name, cap, pyr in (("PYRAMID_MAX3", 3, True), ("MAX3_ANY", 3, False)):
        grid = {}
        for X in (None, 5, 8, 10, 15):
            grid[str(X)] = sim(t, cap, X, pyr)
        tr = {k: v["by_split"]["train"]["net"] / max(v["by_split"]["train"]["maxdd%"], 1) for k, v in grid.items() if k != "None"}
        best = max(tr, key=tr.get)
        res["heat"][uni][name] = {"grid": grid, "chosen_on_train": best}
(OUT / "final_checks_results.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
print(json.dumps(res["cost_stop"], indent=0)); print(json.dumps(res["news"], indent=0))
for uni, v in res["heat"].items():
    print("==", uni, "ONE", {k: v["ONE"][k] for k in ("final", "maxdd%", "lowest")}, v["ONE"]["by_split"])
    for name in ("PYRAMID_MAX3", "MAX3_ANY"):
        print(name, "chosen", v[name]["chosen_on_train"])
        for X, g in v[name]["grid"].items():
            print("  heat", X, {k: g[k] for k in ("final", "maxdd%", "lowest", "trades")}, {s: (b["net"], b["maxdd%"]) for s, b in g["by_split"].items()})
