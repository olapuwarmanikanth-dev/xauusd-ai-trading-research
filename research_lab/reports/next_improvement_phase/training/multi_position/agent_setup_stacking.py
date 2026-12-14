"""Agent-confirmed setup stacking (READ-ONLY research, 2026-12-09). No recomputation of the agent analysis.

Operator's scenario: the agent confirms a BUY setup -> BUY 0.01 with the analysed SL/TP. Later it confirms another BUY
setup -> another BUY 0.01 with that setup's own SL/TP, and so on every time; the same for SELL. What happens?

Source of the agent's confirmed setups: the E4a replay (0.5 % risk) ran the full agent on every cycle and almost
never traded. A cycle whose ONLY wait reason is "C10 risk engine: below_min_lot_for_risk" is a setup the agent fully
confirmed (all conflict / discipline / RR / news / chase rules passed) and only position sizing refused. Plus the
one cycle E4a traded. Each unique setup (strategy, side, signal_close) is taken once, at the first confirming cycle.
Chosen signal = the same-side signal whose stop equals the recorded chosen_stop (C5 best-calibrated rule).
Entry = M1 close of the last closed minute (+ spread for BUY = ask), stop / target / expiry = the agent's plan.
Exit on M1: BUY on bid, SELL on ask (bid + max(spread, 0.15)); stop pays 0.10 slippage; stop and target in the same
minute -> stop. Swap per night held: long -0.126, short -0.046 USD at 0.01 (x3 on Wednesday nights; old-project values).
Limitation: the agent's own-trade discipline (max trades/day, cool-down after a loss) depends on its own trades and
is not re-applied; E4a's state had (almost) no trades, so those rules rarely fired there.
Portfolio variants ($500, 0.01 per position, margin 1:100):
  ONE         one position at a time (today)
  STACK_ALL   every confirmed setup is opened (BUY and SELL may be open together)      <- the operator's scenario
  STACK_SAME  every confirmed setup in the direction of the open positions; opposite setups skipped while open
  STACK_ALL_MAX3 / STACK_SAME_MAX3   same, at most 3 open (the 3-leg safety rule)
  PYRAMID_MAX3  same direction, added only while every open position is in profit
Usage: python agent_setup_stacking.py"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
PH = ROOT / "reports" / "next_improvement_phase"
OUT = Path(__file__).resolve().parent
SLIP, MIN_SPREAD = 0.10, 0.15
SWAP = {1: -0.126, -1: -0.046}


def confirmed_setups():
    import sqlite3
    con = sqlite3.connect(f"file:{PH / 'experiments' / 'E4a_risk_0p5' / 'run' / 'replay.sqlite'}?mode=ro", uri=True)
    rows = []
    for ts, action, ev in con.execute("SELECT ts_utc, action, evidence_json FROM decisions ORDER BY id"):
        e = json.loads(ev)
        waits = (e.get("11_acceptable") or {}).get("wait_reasons") or []
        ok = action in ("BUY", "SELL") or (waits and all("below_min_lot_for_risk" in w for w in waits))
        if not ok:
            continue
        stop = (e.get("9_invalidation") or {}).get("chosen_stop")
        sigs = (e.get("6_matching_strategies") or {}).get("signals_now") or []
        ch = [s for s in sigs if stop is not None and abs(float(s["stop"]) - float(stop)) < 1e-6]
        if not ch:
            continue
        s = ch[0]
        rows.append({"ts": ts, "strategy": s["strategy"], "side": int(s["side"]), "stop": float(s["stop"]),
                     "target": float(s["target"]) if s.get("target") is not None else np.nan,
                     "expire": s.get("expire"), "signal_close": s.get("signal_close")})
    d = pd.DataFrame(rows)
    d["ts"] = pd.to_datetime(d.ts, utc=True)
    d["expire"] = pd.to_datetime(d.expire, utc=True)
    return d.drop_duplicates(["strategy", "side", "signal_close"]).sort_values("ts").reset_index(drop=True)


def load_m1():
    d = pd.concat([pd.read_parquet(ROOT / "data" / "historical" / "M1" / f"year={y}",
                                   columns=["time", "high", "low", "close", "spread"]) for y in range(2014, 2027)],
                  ignore_index=True)
    t = d.time.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy().astype("datetime64[m]").astype(np.int64)
    return t, d.high.to_numpy(), d.low.to_numpy(), d.close.to_numpy(), np.maximum(d.spread.to_numpy() * 0.01, MIN_SPREAD)


def m(ts):
    return np.datetime64(ts.tz_convert("UTC").tz_localize(None), "m").astype(np.int64)


def nights(a_min, b_min):
    n, d = 0, a_min // 1440
    while d < b_min // 1440:
        n += 3 if pd.Timestamp(int(d) * 60, unit="s").weekday() == 2 else 1
        d += 1
    return n


def simulate_trades(s, M1):
    T, H, L, C, S = M1
    out = []
    for r in s.itertuples():
        i0 = int(np.searchsorted(T, m(r.ts), "right")) - 1
        if i0 < 0:
            continue
        side = r.side
        entry = C[i0] + (S[i0] if side == 1 else 0.0)
        if (side == 1 and not (r.stop < entry)) or (side == -1 and not (r.stop > entry)):
            continue
        tgt = r.target
        i_end = int(np.searchsorted(T, m(r.expire))) if pd.notna(r.expire) else min(i0 + 60 * 24 * 10, len(T))
        h, l, c, sp = H[i0 + 1:i_end], L[i0 + 1:i_end], C[i0 + 1:i_end], S[i0 + 1:i_end]
        if len(h) == 0:
            continue
        if side == 1:
            hs, ht = l <= r.stop, (h >= tgt) if np.isfinite(tgt) else np.zeros(len(h), bool)
        else:
            hs, ht = h + sp >= r.stop, (l + sp <= tgt) if np.isfinite(tgt) else np.zeros(len(h), bool)
        a = int(np.argmax(hs)) if hs.any() else None
        b = int(np.argmax(ht)) if ht.any() else None
        if a is not None and (b is None or a <= b):
            j, px, why = a, r.stop - SLIP * side, "SL"
        elif b is not None:
            j, px, why = b, tgt, "TP"
        else:
            j = len(h) - 1
            px, why = (c[j] if side == 1 else c[j] + sp[j]), "EXPIRE"
        x_min = int(T[i0 + 1 + j])
        pnl = (px - entry) * side + SWAP[side] * nights(int(T[i0]), x_min)
        out.append({"entry_min": int(T[i0]), "exit_min": x_min, "entry_utc": r.ts, "strategy": r.strategy,
                    "side": side, "entry": round(entry, 2), "stop": r.stop, "target": tgt, "reason": why,
                    "risk_usd": round(abs(entry - r.stop) + SLIP, 2), "pnl_usd": round(pnl, 2)})
    return pd.DataFrame(out)


def portfolio(t, variant):
    cap = 3 if variant.endswith("MAX3") else 1 if variant == "ONE" else 10 ** 9
    same = variant.startswith("STACK_SAME") or variant.startswith("PYRAMID")
    closed, peak, worst_dd, open_pos, done, max_open = 500.0, 500.0, 0.0, [], [], 0
    eod_open = []
    for r in t.itertuples():
        now = r.entry_min
        keep = []
        for p in sorted(open_pos, key=lambda p: p["x"]):
            if p["x"] <= now:
                closed += p["pnl"]
                done.append(p)
            else:
                keep.append(p)
        open_pos = keep
        if len(open_pos) >= cap:
            continue
        if same and open_pos and any(p["side"] != r.side for p in open_pos):
            continue
        if variant.startswith("PYRAMID") and open_pos and any((r.entry - p["e"]) * r.side <= 0 for p in open_pos):
            continue
        margin = r.entry / 100.0
        if closed - sum(p["m"] for p in open_pos) < margin:
            continue
        open_pos.append({"x": r.exit_min, "pnl": r.pnl_usd, "side": r.side, "e": r.entry, "m": margin,
                         "risk": r.risk_usd, "entry_min": now, "year": pd.Timestamp(r.entry_utc).year})
        max_open = max(max_open, len(open_pos))
        peak = max(peak, closed)
        w = closed - sum(p["risk"] for p in open_pos)
        worst_dd = max(worst_dd, (peak - w) / peak * 100)
    for p in sorted(open_pos, key=lambda p: p["x"]):
        closed += p["pnl"]
        done.append(p)
    d = pd.DataFrame(done).sort_values("x").reset_index(drop=True)
    d["exit_year"] = pd.to_datetime(d.x * 60, unit="s").dt.year
    eq = 500 + d.pnl.cumsum()
    pk = eq.cummax().clip(lower=500)
    g, ls = d.pnl[d.pnl > 0].sum(), -d.pnl[d.pnl < 0].sum()
    daily = d.groupby(d.x // 1440).pnl.sum()
    # open positions at the end of each trading day (count) - how many trades are still running overnight
    yrs = []
    bal = 500.0
    for y, g2 in d.groupby("exit_year"):
        e2 = bal + g2.pnl.cumsum()
        p2 = np.maximum.accumulate(np.concatenate([[bal], e2.to_numpy()]))[1:]
        yrs.append({"Year": int(y), "Start Balance": round(bal, 2), "P/L": round(float(g2.pnl.sum()), 2),
                    "Return %": round(float(g2.pnl.sum()) / bal * 100, 1) if bal > 0 else None,
                    "End Balance": round(bal + float(g2.pnl.sum()), 2), "Trades": int(len(g2)),
                    "Win %": round(float((g2.pnl > 0).mean() * 100), 1),
                    "Max DD %": round(float(((p2 - e2.to_numpy()) / p2).max() * 100), 1)})
        bal += float(g2.pnl.sum())
    res = {"trades": int(len(d)), "final": round(float(eq.iloc[-1]), 2), "pf": round(float(g / ls), 3) if ls else None,
           "win%": round(float((d.pnl > 0).mean() * 100), 1), "closed_max_dd%": round(float(((pk - eq) / pk).max() * 100), 1),
           "min_equity": round(float(eq.min()), 2), "dd_if_all_open_stops_hit%": round(worst_dd, 1),
           "max_open": max_open, "worst_day": round(float(daily.min()), 2), "best_day": round(float(daily.max()), 2),
           "years_positive": f"{sum(1 for y in yrs if y['P/L'] > 0)}/{len(yrs)}", "yearly": yrs}
    return res


def main():
    s = confirmed_setups()
    M1 = load_m1()
    t = simulate_trades(s, M1).sort_values("entry_min").reset_index(drop=True)
    t.to_csv(OUT / "agent_confirmed_setups_trades.csv", index=False)
    info = {"confirmed_setups": int(len(s)), "simulated_trades": int(len(t)),
            "by_side": t.side.value_counts().to_dict(), "reasons": t.reason.value_counts().to_dict(),
            "avg_risk_usd": round(float(t.risk_usd.mean()), 2), "sum_pnl_all_setups": round(float(t.pnl_usd.sum()), 2)}
    res = {"info": info}
    for v in ("ONE", "STACK_ALL", "STACK_SAME", "STACK_ALL_MAX3", "STACK_SAME_MAX3", "PYRAMID_MAX3"):
        res[v] = portfolio(t, v)
    (OUT / "agent_setup_stacking_results.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    print(json.dumps(info))
    for v, r in res.items():
        if v != "info":
            print(v, json.dumps({k: r[k] for k in r if k != "yearly"}))


if __name__ == "__main__":
    main()
