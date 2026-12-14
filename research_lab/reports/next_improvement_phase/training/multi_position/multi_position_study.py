"""Multi-position study (READ-ONLY research on recorded lab trades; 2026-12-09).

Operator: "today one 0.01 trade blocks every other trade. What if every BUY setup opens a BUY 0.01 and every SELL
setup a SELL 0.01 while others are open - what happens by the end of the day, and where should each trade close?"

Input: the fixed-parameter lab trades of the 20 strategies (strategy_validation/lab_trades_with_asof_regime.csv;
each trade = entry/exit/stop/target/P&L at 0.01 lot incl. costs). Universes: ALL 20 strategies and the E6 approved 3.
Variants (all 0.01 lot per position, $500 start, research only):
  ONE          one position at a time (today's rule)
  MAX3_ANY     up to 3 open positions, any direction (the safety rule allows at most 3 legs)
  MAX3_SAME    up to 3 open, new positions only in the SAME direction as the open ones (no hedge)
  UNLIMITED    every signal (INFORMATION ONLY - breaks the 3-leg safety rule)
  FLIP         one position; an opposite signal closes it at market and opens the new side; same-side signals ignored
  MAX3_EOD     MAX3_ANY, but every position is closed at 20:45 UTC of its day (flat each night)
  ONE_EOD      ONE, flat at 20:45 UTC
  SAME_UNLIMITED     every setup in the direction of the open positions (opposite setups skipped while open)
  PYRAMID_MAX3/UNL.  same direction, added ONLY while every open position is in profit (entry better than all)
  AVGDOWN_MAX3       same direction, added only while the open ones are in LOSS - INFORMATION ONLY (forbidden)
Margin: 1:100 -> 0.01 lot needs price/100 dollars; a position is refused when closed equity - open margin < its
margin. Worst-case equity = closed equity - sum of open stop risks (if every open stop were hit) -> "worst DD".
Exit at market (FLIP / EOD) = M1 bid close (+ spread for SELL) - 0.10 slippage. Lab trades were fitted on train, so
train numbers are in-sample. Usage: python multi_position_study.py"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
PH = ROOT / "reports" / "next_improvement_phase"
OUT = Path(__file__).resolve().parent
E6 = ["ema_stack_pullback H4", "ema_pullback H4", "atr_breakout H4"]
SLIP, MIN_SPREAD = 0.10, 0.15


def load_m1():
    d = pd.concat([pd.read_parquet(ROOT / "data" / "historical" / "M1" / f"year={y}", columns=["time", "close", "spread"])
                   for y in range(2014, 2027)], ignore_index=True)
    t = d.time.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy().astype("datetime64[m]").astype(np.int64)
    return t, d.close.to_numpy(), np.maximum(d.spread.to_numpy() * 0.01, MIN_SPREAD)


def mkt_exit(M1, ts_min, side, entry):
    T, C, S = M1
    i = max(int(np.searchsorted(T, ts_min, "right")) - 1, 0)
    px = C[i] if side == 1 else C[i] + S[i]
    return ((px - entry) if side == 1 else (entry - px)) - SLIP, int(T[i])


def tmin(s):
    return s.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy().astype("datetime64[m]").astype(np.int64)


def eod_min(entry_min):
    day = entry_min // 1440 * 1440
    e = day + 20 * 60 + 45
    return np.where(entry_min >= e, e + 1440, e)


def run(t, variant, M1):
    t = t.sort_values("entry_utc").reset_index(drop=True)
    em, xm = tmin(t.entry_utc), tmin(t.exit_utc)
    if variant.endswith("EOD"):
        eo = eod_min(em)
        new_x, new_p = xm.copy(), t.pnl_usd.to_numpy().copy()
        for i in np.where(xm > eo)[0]:
            new_p[i], new_x[i] = mkt_exit(M1, eo[i], t.direction[i], t.entry[i])
        xm, pnl = new_x, new_p
    else:
        pnl = t.pnl_usd.to_numpy().copy()
    cap = {"ONE": 1, "ONE_EOD": 1, "FLIP": 1, "MAX3_ANY": 3, "MAX3_SAME": 3, "MAX3_EOD": 3, "UNLIMITED": 10 ** 9, "SAME_UNLIMITED": 10 ** 9, "PYRAMID_MAX3": 3,
           "PYRAMID_UNLIMITED": 10 ** 9, "AVGDOWN_MAX3": 3}[variant]
    closed, open_pos, done = 500.0, [], []          # open: dict(exit, pnl, side, risk, margin, i)
    worst, peak, worst_dd = 500.0, 500.0, 0.0
    max_open = 0
    for i in range(len(t)):
        now = em[i]
        still = []
        for p in sorted(open_pos, key=lambda p: p["x"]):
            if p["x"] <= now:
                closed += p["pnl"]
                done.append(p)
            else:
                still.append(p)
        open_pos = still
        side = int(t.direction[i])
        if variant == "FLIP" and open_pos and open_pos[0]["side"] != side:
            p = open_pos[0]
            p["pnl"], p["x"] = mkt_exit(M1, now, p["side"], p["e"])
            p["flipped"] = True
            closed += p["pnl"]
            done.append(p)
            open_pos = []
        if len(open_pos) >= cap:
            continue
        if variant in ("MAX3_SAME", "SAME_UNLIMITED", "PYRAMID_MAX3", "PYRAMID_UNLIMITED", "AVGDOWN_MAX3") and open_pos                 and any(p["side"] != side for p in open_pos):
            continue
        e_new = float(t.entry[i])
        if variant.startswith("PYRAMID") and open_pos and any((e_new - p["e"]) * side <= 0 for p in open_pos):
            continue                                  # add only while every open position is in profit
        if variant == "AVGDOWN_MAX3" and open_pos and any((e_new - p["e"]) * side >= 0 for p in open_pos):
            continue                                  # INFORMATION ONLY: averaging down is forbidden by the safety rules
        margin = float(t.entry[i]) / 100.0
        if closed - sum(p["m"] for p in open_pos) < margin:
            continue
        risk = abs(float(t.entry[i]) - float(t.stop[i])) + 0.25
        open_pos.append({"x": int(xm[i]), "pnl": float(pnl[i]), "side": side, "r": risk, "m": margin, "e": float(t.entry[i]),
                         "i": i, "entry_min": int(now), "split": t.split[i], "year": int(t.year[i]), "strategy": t.strategy[i]})
        max_open = max(max_open, len(open_pos))
        peak = max(peak, closed)
        w = closed - sum(p["r"] for p in open_pos)
        worst = min(worst, w)
        worst_dd = max(worst_dd, (peak - w) / peak * 100)
    for p in sorted(open_pos, key=lambda p: p["x"]):
        closed += p["pnl"]
        done.append(p)
    d = pd.DataFrame(done).sort_values("x")
    eq = 500 + d.pnl.cumsum()
    pk = eq.cummax().clip(lower=500)
    g, ls = d.pnl[d.pnl > 0].sum(), -d.pnl[d.pnl < 0].sum()
    day = (d.x // 1440)
    daily = d.groupby(day).pnl.sum()
    yr = d.groupby("year").pnl.sum()
    res = {"trades": int(len(d)), "final": round(float(eq.iloc[-1]), 2), "net": round(float(d.pnl.sum()), 2),
           "pf": round(float(g / ls), 3) if ls else None, "win%": round(float((d.pnl > 0).mean() * 100), 1),
           "closed_max_dd%": round(float(((pk - eq) / pk).max() * 100), 1), "min_closed_equity": round(float(eq.min()), 2),
           "worst_case_dd%_all_open_stops": round(worst_dd, 1), "max_open_positions": max_open,
           "worst_day": round(float(daily.min()), 2), "best_day": round(float(daily.max()), 2),
           "years_positive": f"{int((yr > 0).sum())}/{len(yr)}",
           "by_split": {k: round(float(v), 2) for k, v in d.groupby("split").pnl.sum().items()},
           "flip_closes": int(d.get("flipped", pd.Series(dtype=bool)).fillna(False).sum()) if "flipped" in d else 0}
    res["pass_12y_rule"] = bool(int((yr > 0).sum()) >= 8 and (res["pf"] or 0) >= 1.15
                                and res["by_split"].get("train", -1) > 0)
    return res, d


VARIANTS = ("ONE", "MAX3_ANY", "MAX3_SAME", "UNLIMITED", "FLIP", "ONE_EOD", "MAX3_EOD", "SAME_UNLIMITED",
            "PYRAMID_MAX3", "PYRAMID_UNLIMITED", "AVGDOWN_MAX3")


def main():
    lab = pd.read_csv(PH / "strategy_validation" / "lab_trades_with_asof_regime.csv")
    for c in ("entry_utc", "exit_utc"):
        lab[c] = pd.to_datetime(lab[c], utc=True, format="mixed")
    M1 = load_m1()
    out = {}
    for uni, t in (("ALL20", lab), ("E6_3", lab[lab.strategy.isin(E6)])):
        out[uni] = {}
        for v in VARIANTS:
            r, d = run(t.copy(), v, M1)
            out[uni][v] = r
            d.to_csv(OUT / f"trades_{uni}_{v}.csv", index=False)
            print(uni, v, json.dumps(r))
    (OUT / "multi_position_results.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
