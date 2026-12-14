"""RELIABILITY LAB - research capital scenarios A ($2,500) and B ($10,000) at 1 % (research only, 2026-12-10).

ROBUST4 lab trades (2004-2026), costs included: spread + slippage (validated engine resimulation, edge_power cache)
and broker SWAP (swap_impact method: -12.6 / -4.6 USD per lot per night, Wed x3). Account = the sha-locked
xr/portfolio_account.simulate (production risk rules: 1 position, 1 %, daily 3 %, weekly 6 %, 4-loss pause, 15 % hard
latch, lots FLOORED, below minimum lot -> skip). Per-trade audit: equity at entry, lots, risk USD, risk % of equity,
floor check (lots == floor(1 % x equity / stop value)), never rounded up. Production PAPER is not involved.
Usage: python lab_capital.py"""

import importlib.util
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

LAB = Path(__file__).resolve().parent
NEXT = LAB.parents[2]
sys.path.insert(0, str(NEXT))
from xr.config import load                          # noqa: E402
from xr.portfolio_account import simulate           # noqa: E402


def _mod(name, p):
    s = importlib.util.spec_from_file_location(name, p)
    m = importlib.util.module_from_spec(s)
    sys.modules[name] = m
    s.loader.exec_module(m)
    return m


ep = _mod("ep_cap", NEXT / "reports/next_improvement_phase/edge_power/edge_power_study.py")
sw = _mod("sw_cap", NEXT / "reports/next_improvement_phase/swap_impact/swap_study.py")


def trades():
    lab = ep.load_lab()
    sel = sorted(s for s, v in ep.train_sel(lab).items() if v["selected"])
    t = lab[lab.strategy.isin(sorted(set(ep.E6) | set(sel) | set(ep.ROBUST4)))].reset_index(drop=True)
    bd = ep.both_directions(t)
    ok = bd.notna().all(axis=1).to_numpy()
    t, bd = t[ok].reset_index(drop=True), bd[ok].reset_index(drop=True)
    side = np.where(t.direction.to_numpy() > 0, 1, -1)
    pnl = np.where(side > 0, bd.L_pnl, bd.S_pnl)
    dist = np.where(side > 0, bd.L_dist, bd.S_dist)
    ex = np.where(side > 0, bd.L_exit, bd.S_exit).astype(np.int64)
    ent = t.entry_utc.to_numpy("datetime64[ns]").view("int64")
    nights = sw.nights(ent, ex)
    swap001 = nights * np.where(side > 0, sw.SW_L, sw.SW_S)
    f = pd.DataFrame({"entry_utc": t.entry_utc, "exit_utc": pd.to_datetime(ex, utc=True), "strategy": t.strategy,
                      "stop": t.stop.to_numpy(float), "dist": dist, "side": side, "pnl_usd": pnl, "swap_001": swap001})
    f["entry"] = f.stop + f.side * f.dist                      # fill price: the stop distance the account sizes on
    return f[f.strategy.isin(ep.ROBUST4)].reset_index(drop=True)


def audit(sig, closed, capital, rp):
    s = sig[sig.taken].copy()
    c = closed.sort_values("exit_utc")[["exit_utc", "equity"]].rename(columns={"exit_utc": "t"})
    s["entry_utc"] = pd.to_datetime(s.entry_utc, utc=True).astype("datetime64[ns, UTC]")
    c["t"] = pd.to_datetime(c.t, utc=True).astype("datetime64[ns, UTC]")
    s = s.sort_values("entry_utc")
    s = pd.merge_asof(s, c, left_on="entry_utc", right_on="t", direction="backward", allow_exact_matches=True)
    s["equity_at_entry"] = s.equity.fillna(capital)
    s["risk_pct"] = s.risk_usd / s.equity_at_entry * 100
    s["max_lots"] = [math.floor(e * rp / 100 / (rk / l / 100) / 0.01 + 1e-9) * 0.01 if l > 0 else 0
                     for e, rk, l in zip(s.equity_at_entry, s.risk_usd, s.lots)]
    return s


def main():
    f = trades()
    lim = dict(load().raw["risk"])
    out = {"universe": ep.ROBUST4, "signals": int(len(f)), "limits": {k: lim[k] for k in (
        "risk_per_trade_pct", "daily_loss_pct", "weekly_loss_pct", "max_drawdown_pct", "max_open_positions",
        "max_total_risk_pct", "max_consecutive_losses")}, "scenarios": {}}
    for name, cap in (("A_2500", 2500.0), ("B_10000", 10000.0)):
        for per, (a, b) in (("FULL_2004_2026", (ep.P1[0], ep.P2[1])), ("Y2026", (pd.Timestamp("2026-01-01", tz="UTC"),
                                                                              ep.P2[1]))):
            g = f[(f.entry_utc >= a) & (f.entry_utc < b)]
            sig, summ, closed = simulate(g, cap, lim, "ONE", "NONE", priority=ep.ROBUST4)
            au = audit(sig, closed, cap, float(lim["risk_per_trade_pct"]))
            yr = []
            if len(closed):
                cl = closed.copy()
                cl["year"] = pd.to_datetime(cl.exit_utc, utc=True).dt.year
                start = cap
                for y, gg in cl.groupby("year"):
                    eqs = np.concatenate([[start], gg.equity.to_numpy()])
                    pk = np.maximum.accumulate(eqs)
                    end = float(gg.equity.iloc[-1])
                    yr.append({"Year": int(y), "Start Balance": round(start, 2), "P/L": round(end - start, 2),
                               "Return %": round((end - start) / start * 100, 1), "End Balance": round(end, 2),
                               "Trades": int(len(gg)), "Win %": round(float((gg.pnl > 0).mean() * 100), 1),
                               "Max DD %": round(float(((pk - eqs) / pk).max() * 100), 1)})
                    start = end
            out["scenarios"][f"{name}|{per}"] = {
                **{k: summ.get(k) for k in ("start", "balance", "net", "signals", "taken", "closed", "win_pct",
                                            "max_dd_pct", "dd_latch_utc", "skipped")},
                "audit": {"taken": int(len(au)),
                          "max_risk_pct": round(float(au.risk_pct.max()), 3) if len(au) else None,
                          "mean_risk_pct": round(float(au.risk_pct.mean()), 3) if len(au) else None,
                          "trades_over_1pct": int((au.risk_pct > 1.0 + 1e-6).sum()),
                          "lots_rounded_up": int((au.lots > au.max_lots + 1e-9).sum()),
                          "lot_range": [float(au.lots.min()), float(au.lots.max())] if len(au) else None},
                "years": yr}
            au.to_csv(LAB / f"capital_audit_{name}_{per}.csv", index=False)
            print(name, per, out["scenarios"][f"{name}|{per}"]["net"], summ.get("taken"), summ.get("max_dd_pct"),
                  summ.get("dd_latch_utc"), out["scenarios"][f"{name}|{per}"]["audit"], flush=True)
    (LAB / "capital_results.json").write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
