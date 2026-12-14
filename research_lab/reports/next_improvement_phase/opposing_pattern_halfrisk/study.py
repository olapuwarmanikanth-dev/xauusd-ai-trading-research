"""Half risk on opposing H4 pattern (pre-registered, PREREGISTRATION.md sha c7cbd9d5...). Research only."""
import importlib.util, json, math, sys, time
from pathlib import Path
import numpy as np, pandas as pd

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[2]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("ep", OUT.parent / "edge_power/edge_power_study.py")
ep = importlib.util.module_from_spec(spec); spec.loader.exec_module(ep)
from strategies.library2 import candle_patterns, double_top_bottom   # noqa
from strategies.library3 import head_shoulders                         # noqa

CAP, CONTRACT, VMIN, LIM = ep.CAP, ep.CONTRACT, ep.VMIN, ep.LIM
SEEDS = 1000


def h4_opposing_source():
    d = pd.concat([pd.read_parquet(f) for f in sorted((ROOT / "data/historical/H4").glob("year=*/part.parquet"))])
    d = d.sort_values("time").drop_duplicates("time").reset_index(drop=True)
    sigs = [candle_patterns(d, {"pattern": "engulfing", "n": 3})[0],
            candle_patterns(d, {"pattern": "pin", "n": 3})[0],
            double_top_bottom(d, {"k": 3, "tol_atr": 0.3, "lookback": 30})[0],
            head_shoulders(d, {"k": 3, "head_atr": 0.5, "sym_atr": 1.0, "life": 40})[0]]
    S = np.vstack([s.fillna(0).to_numpy() for s in sigs])        # 4 x bars
    bull, bear = (S > 0).any(axis=0), (S < 0).any(axis=0)
    avail = d.time.shift(-1).to_numpy("datetime64[ns]").view("int64")   # known at next bar open
    keep = ~np.isnan(d.time.shift(-1).to_numpy("datetime64[ns]").astype(float))
    keep = d.time.shift(-1).notna().to_numpy()
    return avail[keep], bull[keep], bear[keep], S.shape[1]


def flag_trades(ent, dirn, avail, bull, bear, nbars=3):
    j = np.searchsorted(avail, ent, side="right")             # bars with avail <= entry: [0, j)
    out = np.zeros(len(ent), bool)
    for i in range(len(ent)):
        lo = max(0, j[i] - nbars)
        opp = bear[lo:j[i]] if dirn[i] > 0 else bull[lo:j[i]]
        out[i] = opp.any()
    return out


def account(ent, ex, pnl, dist, rmul):
    eq = peak = CAP; day = wk = None; day_eq = wk_eq = CAP
    streak, pause, latched, max_dd, taken = 0, -1, False, 0.0, 0
    open_ = []
    for i in range(len(ent)):
        ts = ent[i]
        while open_ and open_[0][0] <= ts:
            x, p = open_.pop(0)
            eq += p; peak = max(peak, eq); max_dd = max(max_dd, (peak - eq) / peak * 100)
            streak = streak + 1 if p < 0 else 0
            if streak >= LIM["streak"]:
                pause, streak = x + LIM["pause_h"] * 3600 * 10 ** 9, 0
            if (peak - eq) / peak * 100 >= LIM["dd"]:
                latched = True
        d, w = ts // 86400_000_000_000, (ts // 86400_000_000_000 + 3) // 7
        if d != day: day, day_eq = d, eq
        if w != wk: wk, wk_eq = w, eq
        if latched or open_ or ts < pause:
            continue
        if (day_eq - eq) / day_eq * 100 >= LIM["daily"] or (wk_eq - eq) / wk_eq * 100 >= LIM["weekly"]:
            continue
        lots = np.floor(eq * ep.RISK * rmul[i] / 100 / (dist[i] * CONTRACT) / VMIN + 1e-9) * VMIN
        if lots < VMIN:
            continue
        open_.append((ex[i], pnl[i] * lots / 0.01)); taken += 1
    for x, p in open_:
        eq += p; peak = max(peak, eq); max_dd = max(max_dd, (peak - eq) / peak * 100)
        latched |= (peak - eq) / peak * 100 >= LIM["dd"]
    return {"net": round(eq - CAP, 2), "taken": taken, "max_dd_pct": round(max_dd, 2), "latched": bool(latched)}


def welch_one_sided(a, b):       # H1: mean(a) < mean(b); normal approx (no scipy)
    va, vb = a.var(ddof=1) / len(a), b.var(ddof=1) / len(b)
    t = (a.mean() - b.mean()) / math.sqrt(va + vb)
    return t, 0.5 * (1 + math.erf(t / math.sqrt(2)))


def main():
    t0 = time.time()
    lab = ep.load_lab()
    sel = sorted(s for s, v in ep.train_sel(lab).items() if v["selected"])
    need = sorted(set(ep.E6) | set(sel) | set(ep.ROBUST4))
    t = lab[lab.strategy.isin(need)].reset_index(drop=True)
    bd = ep.both_directions(t)                                 # cache only
    ok = bd.notna().all(axis=1).to_numpy()
    t, bd = t[ok].reset_index(drop=True), bd[ok].reset_index(drop=True)
    AL = t.direction.to_numpy() > 0
    pnl = np.where(AL, bd.L_pnl, bd.S_pnl); dist = np.where(AL, bd.L_dist, bd.S_dist)
    ex = np.where(AL, bd.L_exit, bd.S_exit).astype(np.int64); R = pnl / dist
    ent = t.entry_utc.to_numpy("datetime64[ns]").view("int64")
    avail, bull, bear, nb = h4_opposing_source()
    flag = flag_trades(ent, t.direction.to_numpy(), avail, bull, bear)
    print(f"H4 bars {nb}, trades {len(t)}, flagged {flag.mean()*100:.1f}% ({time.time()-t0:.0f}s)", flush=True)
    rng = np.random.default_rng(20261209)
    res = {"prereg_sha256": (OUT / "PREREGISTRATION.sha256").read_text().split()[0], "universes": {}}
    for uname, ulist in (("ROBUST4", ep.ROBUST4), ("E6", ep.E6)):
        mu = t.strategy.isin(ulist).to_numpy(); U = {}
        for pname, (a, b) in (("P1", ep.P1), ("P2", ep.P2), ("FULL", (ep.P1[0], ep.P2[1]))):
            m = mu & (t.entry_utc >= a).to_numpy() & (t.entry_utc < b).to_numpy()
            idx = np.where(m)[0]; f = flag[idx]; r = R[idx]
            tt, p = welch_one_sided(r[f], r[~f])
            base = account(ent[idx], ex[idx], pnl[idx], dist[idx], np.ones(len(idx)))
            half = account(ent[idx], ex[idx], pnl[idx], dist[idx], np.where(f, 0.5, 1.0))
            cell = {"n": int(len(idx)), "flagged": int(f.sum()), "flagged_pct": round(float(f.mean()*100), 1),
                    "mean_r_flagged": round(float(r[f].mean()), 4), "mean_r_unflagged": round(float(r[~f].mean()), 4),
                    "welch_t": round(tt, 2), "p_one_sided": round(p, 4), "BASE": base, "HALF": half}
            if pname == "FULL":
                k = int(f.sum()); pl = []
                for _ in range(SEEDS):
                    rm = np.ones(len(idx)); rm[rng.choice(len(idx), k, replace=False)] = 0.5
                    pl.append(account(ent[idx], ex[idx], pnl[idx], dist[idx], rm)["net"])
                pl = np.array(pl)
                cell["placebo_p95_net"] = round(float(np.percentile(pl, 95)), 2)
                cell["placebo_mean_net"] = round(float(pl.mean()), 2)
                cell["p_vs_placebo"] = round(float(((pl >= half["net"]).sum() + 1) / (SEEDS + 1)), 4)
            U[pname] = cell
            print(uname, pname, {k: v for k, v in cell.items()}, f"({time.time()-t0:.0f}s)", flush=True)
        P1, P2, F = U["P1"], U["P2"], U["FULL"]
        t1 = P1["mean_r_flagged"] < P1["mean_r_unflagged"] and P2["mean_r_flagged"] < P2["mean_r_unflagged"] \
            and F["p_one_sided"] < 0.05
        t2 = all(U[k]["HALF"]["net"] >= U[k]["BASE"]["net"] and U[k]["HALF"]["max_dd_pct"] <= U[k]["BASE"]["max_dd_pct"]
                 and not U[k]["HALF"]["latched"] for k in ("P1", "P2")) and F["HALF"]["net"] > F["placebo_p95_net"]
        U["verdict"] = {"test1": bool(t1), "test2": bool(t2), "PASS": bool(t1 and t2)}
        res["universes"][uname] = U
        print(uname, U["verdict"], flush=True)
    res["DECISION"] = "CANDIDATE (forward shadow only)" if res["universes"]["ROBUST4"]["verdict"]["PASS"] else "REJECTED"
    res["seconds"] = round(time.time() - t0)
    (OUT / "results.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    print("DECISION:", res["DECISION"])


if __name__ == "__main__":
    main()
