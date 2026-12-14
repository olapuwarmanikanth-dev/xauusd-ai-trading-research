"""Swap impact (METHOD.md). Research only."""
import importlib.util, json, sys
from pathlib import Path
import numpy as np, pandas as pd
OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[2]
sys.path.insert(0, str(ROOT))
def _mod(name, p):
    s = importlib.util.spec_from_file_location(name, p); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
ep = _mod("ep", OUT.parent / "edge_power/edge_power_study.py")
op = _mod("op", OUT.parent / "opposing_pattern_halfrisk/study.py")
from xr.clock import eu_dst_bounds_utc   # noqa
SW_L, SW_S, TRIPLE = -12.6 / 100, -4.6 / 100, 2      # USD per 0.01 lot per night


def nights(entry_ns, exit_ns):
    """Swap-night multipliers between entry and exit (server-midnight rollovers, Mon-Fri, Wed x3)."""
    out = np.zeros(len(entry_ns))
    bounds = {}
    def off(ts):
        y = ts.year
        if y not in bounds: bounds[y] = eu_dst_bounds_utc(y)
        a, b = bounds[y]
        return 3 if pd.Timestamp(a) <= ts.tz_localize(None) < pd.Timestamp(b) else 2
    for i, (e, x) in enumerate(zip(entry_ns, exit_ns)):
        te, tx = pd.Timestamp(int(e), tz="UTC"), pd.Timestamp(int(x), tz="UTC")
        de = (te + pd.Timedelta(hours=off(te))).normalize()
        dx = (tx + pd.Timedelta(hours=off(tx))).normalize()
        n = 0
        for d in pd.date_range(de, dx - pd.Timedelta(days=1), freq="D"):   # rollover at the end of server day d
            if d.weekday() < 5:
                n += 3 if d.weekday() == TRIPLE else 1
        out[i] = n
    return out


def main():
    lab = ep.load_lab()
    sel = sorted(s for s, v in ep.train_sel(lab).items() if v["selected"])
    t = lab[lab.strategy.isin(sorted(set(ep.E6) | set(sel) | set(ep.ROBUST4)))].reset_index(drop=True)
    bd = ep.both_directions(t)
    ok = bd.notna().all(axis=1).to_numpy()
    t, bd = t[ok].reset_index(drop=True), bd[ok].reset_index(drop=True)
    AL = t.direction.to_numpy() > 0
    pnl = np.where(AL, bd.L_pnl, bd.S_pnl); dist = np.where(AL, bd.L_dist, bd.S_dist)
    ex = np.where(AL, bd.L_exit, bd.S_exit).astype(np.int64)
    ent = t.entry_utc.to_numpy("datetime64[ns]").view("int64")
    nn = nights(ent, ex)
    sw = nn * np.where(AL, SW_L, SW_S)                     # USD per 0.01 lot (negative)
    pnl_sw = pnl + sw
    res = {"nights_mean": round(float(nn.mean()), 2), "universes": {}}
    for uname, ul in (("ROBUST4", ep.ROBUST4), ("E6", ep.E6)):
        mu = t.strategy.isin(ul).to_numpy(); U = {}
        for pname, (a, b) in (("P1", ep.P1), ("P2", ep.P2), ("FULL", (ep.P1[0], ep.P2[1]))):
            idx = np.where(mu & (t.entry_utc >= a).to_numpy() & (t.entry_utc < b).to_numpy())[0]
            one = np.ones(len(idx))
            base = op.account(ent[idx], ex[idx], pnl[idx], dist[idx], one)
            withsw = op.account(ent[idx], ex[idx], pnl_sw[idx], dist[idx], one)
            r0, r1 = pnl[idx] / dist[idx], pnl_sw[idx] / dist[idx]
            U[pname] = {"n": int(len(idx)), "mean_nights": round(float(nn[idx].mean()), 2),
                        "mean_r_no_swap": round(float(r0.mean()), 4), "mean_r_swap": round(float(r1.mean()), 4),
                        "NO_SWAP": base, "WITH_SWAP": withsw}
            print(uname, pname, U[pname], flush=True)
        # yearly with swap (FULL)
        idx = np.where(mu)[0]
        U["years_with_swap"] = yearly(ent[idx], ex[idx], pnl_sw[idx], dist[idx])
        res["universes"][uname] = U
    (OUT / "swap_results.json").write_text(json.dumps(res, indent=1, default=float), encoding="utf-8")


def yearly(ent, ex, pnl, dist):
    """Per-year returns: account restarted at $10k each year (same rules) -> mean/median/worst/negative years."""
    ys = pd.to_datetime(ent, utc=True).year
    out = {}
    for y in sorted(set(ys)):
        m = ys == y
        r = op.account(ent[m], ex[m], pnl[m], dist[m], np.ones(m.sum()))
        out[int(y)] = round(r["net"] / ep.CAP * 100, 1)
    v = np.array(list(out.values()))
    return {"by_year_pct": out, "mean": round(float(v.mean()), 1), "median": round(float(np.median(v)), 1),
            "worst": round(float(v.min()), 1), "negative_years": f"{int((v < 0).sum())}/{len(v)}"}


if __name__ == "__main__":
    main()
