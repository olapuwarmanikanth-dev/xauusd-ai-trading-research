"""EDGE POWER study (research copy only; pre-registered in PREREGISTRATION.md, sha256 d6c8e55a...).
Step A: re-simulate every lab trade of the needed strategies in BOTH directions with the validated engine (cached).
Step B: production-rule $10,000 @ 1 % account (ONE / SPLIT3, quarantine NONE / STREAK8) for E6_3, TRAIN_SEL,
ROBUST4 over P1 (2004-13), P2 (2014-26), FULL; random-direction benchmark (1,000 seeds, same rules); Holm.
Nothing here touches production or sends an order. Usage: python edge_power_study.py"""

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from xr.engine import Costs, Order, simulate   # noqa: E402

E6 = ["ema_stack_pullback H4", "ema_pullback H4", "atr_breakout H4"]
ROBUST4 = ["ema_stack_pullback H4", "simple_momentum H4", "bos_choch H4", "ichimoku H4"]
TF_MIN = {"M15": 15, "H1": 60, "H4": 240}
CAP, RISK, CONTRACT, VMIN = 10000.0, 1.0, 100.0, 0.01
LIM = {"daily": 3.0, "weekly": 6.0, "streak": 4, "pause_h": 24, "dd": 15.0, "total_risk": 1.0}
SEEDS = 1000
P1 = (pd.Timestamp("2004-07-01", tz="UTC"), pd.Timestamp("2014-01-01", tz="UTC"))
P2 = (pd.Timestamp("2014-01-01", tz="UTC"), pd.Timestamp("2027-01-01", tz="UTC"))


def load_lab():
    rows = []
    for f in sorted((ROOT / "data/processed/never_seen_2004_2013").glob("trades_*.parquet")):
        t = pd.read_parquet(f)
        fam, tf = f.stem.replace("trades_", "").rsplit("_", 1)
        t["strategy"], t["split"] = f"{fam} {tf}", "never_seen"
        rows.append(t)
    new = pd.read_csv(ROOT / "reports/next_improvement_phase/strategy_validation/lab_trades_with_asof_regime.csv")
    rows.append(new[["entry_utc", "exit_utc", "direction", "entry", "stop", "target", "r", "pnl_usd", "strategy", "split"]])
    t = pd.concat(rows, ignore_index=True)
    for c in ("entry_utc", "exit_utc"):
        t[c] = pd.to_datetime(t[c], utc=True, format="mixed")
    return t.sort_values(["entry_utc", "strategy"]).reset_index(drop=True)


def train_sel(t):
    out = {}
    for s, g in t[t.split == "train"].groupby("strategy"):
        r = g.r.to_numpy(float)
        tt = r.mean() / (r.std(ddof=1) / np.sqrt(len(r)))
        out[s] = {"n": len(r), "mean_r": round(float(r.mean()), 3), "t": round(float(tt), 2),
                  "selected": bool(r.mean() >= 0.10 and tt >= 2.0)}
    return out


def both_directions(t):
    """-> frame per trade: for d in (L, S): exit_ns, pnl001 (USD per 0.01 lot), dist (fill-to-stop)."""
    cache = OUT / "both_directions.parquet"
    if cache.exists():
        c = pd.read_parquet(cache)
        if len(c) == len(t):
            return c
    snap = json.loads((ROOT / "reports/next_improvement_phase/experiments/E2_corrected_execution/run/"
                       "candidates_snapshot.json").read_text())
    mh = {f"{x['family']} {x['tf']}": int(x["params"].get("max_hold", 48)) for x in snap}
    res = np.full((len(t), 2, 3), np.nan)          # [trade, dir(0=L,1=S), (exit_ns, pnl001, dist)]
    costs = Costs()
    t0 = time.time()
    for y in sorted(t.entry_utc.dt.year.unique()):
        idx = np.where(t.entry_utc.dt.year == y)[0]
        m1 = pd.concat([pd.read_parquet(ROOT / "data/historical/M1" / f"year={k}")
                        for k in (y, y + 1) if (ROOT / "data/historical/M1" / f"year={k}").exists()], ignore_index=True)
        m1 = m1.sort_values("time").reset_index(drop=True)
        mt = m1.time.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy("datetime64[ns]")
        orders = []
        for k in idx:
            r = t.iloc[k]
            et = r.entry_utc.tz_convert("UTC").tz_localize(None).to_datetime64()
            i = min(int(np.searchsorted(mt, et)), len(m1) - 1)
            ref = float(m1.open.iat[i])
            sd, td = abs(r.entry - r.stop), abs(r.target - r.entry)
            tf = r.strategy.split()[-1]
            ex = r.entry_utc + pd.Timedelta(minutes=TF_MIN[tf] * mh.get(r.strategy, 48))
            for j, d in enumerate((1, -1)):
                orders.append(Order(r.entry_utc, d, ref - d * sd, ref + d * td, ex, tag=f"{k}|{j}"))
        for tr in simulate(orders, m1, costs):
            k, j = (int(x) for x in tr.order.tag.split("|"))
            d = tr.order.direction
            res[k, j] = (pd.Timestamp(tr.exit_time).value, (tr.exit - tr.entry) * d, abs(tr.entry - tr.order.stop))
        print(f"{y}: {len(idx)} trades, {time.time() - t0:.0f}s", flush=True)
    c = pd.DataFrame({"L_exit": res[:, 0, 0], "L_pnl": res[:, 0, 1], "L_dist": res[:, 0, 2],
                      "S_exit": res[:, 1, 0], "S_pnl": res[:, 1, 1], "S_dist": res[:, 1, 2]})
    c.to_parquet(cache, index=False)
    return c


def account(ent, ex, pnl, dist, strat, variant, quar, years):
    """Production-rule account. Arrays sorted by entry. -> dict (+ per-trade rows when years is not None)."""
    n_max, rp = (1, RISK) if variant == "ONE" else (3, RISK / 3)
    eq = peak = CAP
    day = wk = None
    day_eq = wk_eq = CAP
    streak, pause, latched = 0, -1, False
    qstreak, quarantined = {}, set()
    open_ = []                                   # (exit_ns, pnl_usd, risk_usd, strat)
    rows, taken = [], 0
    max_dd = 0.0

    def close_until(ts):
        nonlocal eq, peak, streak, pause, latched, max_dd
        open_.sort(key=lambda p: p[0])
        while open_ and open_[0][0] <= ts:
            x, p, _, s = open_.pop(0)
            eq += p
            peak = max(peak, eq)
            max_dd = max(max_dd, (peak - eq) / peak * 100)
            streak = streak + 1 if p < 0 else 0
            if streak >= LIM["streak"]:
                pause, streak = x + LIM["pause_h"] * 3600 * 10 ** 9, 0
            qstreak[s] = qstreak.get(s, 0) + 1 if p < 0 else 0
            if quar == "STREAK8" and qstreak[s] >= 8:
                quarantined.add(s)
            if (peak - eq) / peak * 100 >= LIM["dd"]:
                latched = True
            if years is not None:
                rows.append((x, p, eq))

    for i in range(len(ent)):
        ts = ent[i]
        close_until(ts)
        d, w = ts // 86400_000_000_000, (ts // 86400_000_000_000 + 3) // 7
        if d != day:
            day, day_eq = d, eq
        if w != wk:
            wk, wk_eq = w, eq
        if latched or len(open_) >= n_max or strat[i] in quarantined or ts < pause:
            continue
        if (day_eq - eq) / day_eq * 100 >= LIM["daily"] or (wk_eq - eq) / wk_eq * 100 >= LIM["weekly"]:
            continue
        lots = np.floor(eq * rp / 100 / (dist[i] * CONTRACT) / VMIN + 1e-9) * VMIN
        if lots < VMIN:
            continue
        risk = lots * dist[i] * CONTRACT
        if (sum(p[2] for p in open_) + risk) / eq * 100 > LIM["total_risk"] + 1e-9:
            continue
        open_.append((ex[i], pnl[i] * lots / 0.01, risk, strat[i]))
        taken += 1
    close_until(np.iinfo(np.int64).max)
    out = {"net": round(eq - CAP, 2), "final": round(eq, 2), "taken": taken, "max_dd_pct": round(max_dd, 1),
           "latched": latched}
    if years is not None:
        out["rows"] = rows
    return out


def year_table(rows):
    if not rows:
        return []
    d = pd.DataFrame(rows, columns=["x", "p", "eq"])
    d["year"] = pd.to_datetime(d.x, utc=True).dt.year
    tab, start = [], CAP
    for y, g in d.groupby("year"):
        eqs = np.concatenate([[start], g["eq"].to_numpy()])
        pk = np.maximum.accumulate(eqs)
        end = float(g["eq"].iloc[-1])
        tab.append({"Year": int(y), "Start Balance": round(start, 2), "P/L": round(end - start, 2),
                    "Return %": round((end - start) / start * 100, 1), "End Balance": round(end, 2),
                    "Trades": int(len(g)), "Win %": round(float((g["p"] > 0).mean() * 100), 1),
                    "Max DD %": round(float(((pk - eqs) / pk).max() * 100), 1)})
        start = end
    return tab


def holm(ps):
    order = sorted(range(len(ps)), key=lambda i: ps[i])
    adj, run = [0.0] * len(ps), 0.0
    for rank, i in enumerate(order):
        run = max(run, min(1.0, ps[i] * (len(ps) - rank)))
        adj[i] = run
    return adj


def main():
    t0 = time.time()
    lab = load_lab()
    ts = train_sel(lab)
    sel = sorted(s for s, v in ts.items() if v["selected"])
    unis = {"E6_3": E6, "TRAIN_SEL": sel, "ROBUST4": ROBUST4}
    need = sorted(set(E6) | set(sel) | set(ROBUST4))
    t = lab[lab.strategy.isin(need)].reset_index(drop=True)
    print("TRAIN_SEL:", sel, "| trades to simulate:", len(t), flush=True)
    bd = both_directions(t)
    ok = bd.notna().all(axis=1).to_numpy()
    t, bd = t[ok].reset_index(drop=True), bd[ok].reset_index(drop=True)
    act_long = (t.direction.to_numpy() > 0)
    lab_r = t.r.to_numpy(float)
    act_pnl = np.where(act_long, bd.L_pnl, bd.S_pnl)
    act_dist = np.where(act_long, bd.L_dist, bd.S_dist)
    recon = {"simulated": int(len(t)), "dropped_no_fill": int((~ok).sum()),
             "sign_agreement_vs_lab_pct": round(float((np.sign(act_pnl) == np.sign(lab_r)).mean() * 100), 1),
             "mean_r_resim": round(float((act_pnl / act_dist).mean()), 4), "mean_r_lab": round(float(lab_r.mean()), 4)}
    print("recon:", recon, flush=True)
    ent = t.entry_utc.to_numpy("datetime64[ns]").view("int64")
    rng = np.random.default_rng(20261209)
    results, ex_ante = {}, []
    for uname, ulist in unis.items():
        m_u = t.strategy.isin(ulist).to_numpy()
        for pname, (a, b) in (("P1", P1), ("P2", P2), ("FULL", (P1[0], P2[1]))):
            m = m_u & (t.entry_utc >= a).to_numpy() & (t.entry_utc < b).to_numpy()
            idx = np.where(m)[0]
            E, S = ent[idx], t.strategy.to_numpy()[idx]
            L = {k: bd[k].to_numpy()[idx] for k in bd.columns}
            AL = act_long[idx]
            r_act = np.where(AL, L["L_pnl"] / L["L_dist"], L["S_pnl"] / L["S_dist"]).sum()
            dirs = rng.random((SEEDS, len(idx))) < 0.5            # True = long, shared by every config of this cell
            r_rand = np.where(dirs, L["L_pnl"] / L["L_dist"], L["S_pnl"] / L["S_dist"]).sum(axis=1)
            results.setdefault(uname, {})[pname] = {"signals": int(len(idx)), "sum_r_actual": round(float(r_act), 1),
                                                    "sum_r_random_mean": round(float(r_rand.mean()), 1),
                                                    "p_sum_r": round(float(((r_rand >= r_act).sum() + 1) / (SEEDS + 1)), 4),
                                                    "configs": {}}
            for var in ("ONE", "SPLIT3"):
                for q in ("NONE", "STREAK8"):
                    def run(longmask, keep=False):
                        return account(E, np.where(longmask, L["L_exit"], L["S_exit"]).astype(np.int64),
                                       np.where(longmask, L["L_pnl"], L["S_pnl"]),
                                       np.where(longmask, L["L_dist"], L["S_dist"]), S, var, q, [] if keep else None)
                    act = run(AL, keep=True)
                    rand = np.array([run(dirs[k])["net"] for k in range(SEEDS)])
                    p = float(((rand >= act["net"]).sum() + 1) / (SEEDS + 1))
                    rows = act.pop("rows")
                    yt = year_table(rows)
                    cfg = {**act, "random_mean_net": round(float(rand.mean()), 2),
                           "random_p95_net": round(float(np.percentile(rand, 95)), 2), "p_account": round(p, 4),
                           "years_pos": f"{sum(1 for y in yt if y['P/L'] > 0)}/{len(yt)}", "year_table": yt}
                    results[uname][pname]["configs"][f"{var}|{q}"] = cfg
                    print(f"{uname} {pname} {var}|{q}: net {act['net']} taken {act['taken']} DD {act['max_dd_pct']} "
                          f"latch {act['latched']} p {p:.4f} ({time.time() - t0:.0f}s)", flush=True)
                    if pname == "FULL" and uname != "ROBUST4":
                        ex_ante.append((uname, f"{var}|{q}", p))
    adj = holm([x[2] for x in ex_ante])
    verdicts = []
    for (u, c, p), pa in zip(ex_ante, adj):
        f, p1, p2 = (results[u][k]["configs"][c] for k in ("FULL", "P1", "P2"))
        yp, yn = (int(x) for x in f["years_pos"].split("/"))
        ok = pa <= 0.05 and p1["net"] > 0 and p2["net"] > 0 and not (f["latched"] or p1["latched"] or p2["latched"]) \
            and yn and yp / yn >= 0.60
        verdicts.append({"universe": u, "config": c, "p_full": p, "p_holm": round(pa, 4), "net_P1": p1["net"],
                         "net_P2": p2["net"], "latch_any": f["latched"] or p1["latched"] or p2["latched"],
                         "years_pos_full": f["years_pos"], "PASS": bool(ok)})
    res = {"prereg_sha256": (OUT / "PREREGISTRATION.sha256").read_text().split()[0], "train_selection": ts,
           "universes": unis, "reconciliation": recon, "results": results, "verdicts": verdicts,
           "seconds": round(time.time() - t0)}
    (OUT / "edge_power_results.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    print(pd.DataFrame(verdicts).to_string())


if __name__ == "__main__":
    main()
