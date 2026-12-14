"""Per-trade EXPECTED vs ACTUAL risk (research copy, read-only post-processing of a finished replay report).

For every trade:
  balance_at_entry        closed balance when the trade was opened (one position at a time -> start + earlier P/L)
  expected_risk_usd       what the risk POLICY intended to risk: balance x risk_pct (risk_pct sizing experiments)
  ref_1pct_risk_usd       reference budget 1 % of balance (the operator's "$5 on $500"), shown for every experiment
  stop_distance_price     |entry - stop| chosen by the agent's analysis (USD per oz)
  actual_risk_usd         loss if the stop is hit, price only: stop distance x 100 oz x lots
  actual_risk_with_costs  + spread + entry slippage 0.05 + stop slippage 0.10 (same model as the RiskSizer)
  actual_risk_pct         actual_risk_with_costs / balance_at_entry x 100
  risk_vs_expected        actual_risk_with_costs / expected (or / 1 % reference when the policy is a fixed lot)
  realised_loss_usd       the P/L of trades that actually closed at a loss (SL / expiry)
Outputs (in REPORT_DIR): risk_per_trade.csv, risk_per_trade_yearly.csv, risk_per_trade_summary.json

Usage: python scripts/next_risk_per_trade.py RUN_DIR REPORT_DIR"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

START_BAL = 500.0
ENTRY_SLIP, STOP_SLIP = 0.05, 0.10


def main(run: Path, rep: Path):
    exp = json.loads((run / "experiment.json").read_text()) if (run / "experiment.json").exists() else {}
    risk = exp.get("risk") or {}
    policy = risk.get("sizing", "fixed_min")
    pct = float(risk["risk_pct"]) if policy == "risk_pct" else None
    t = pd.read_csv(rep / "replay_trades.csv")
    if t.empty:
        res = {"policy": policy, "risk_pct": pct, "trades": 0}
        (rep / "risk_per_trade_summary.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
        return res
    t["entry_utc"] = pd.to_datetime(t.entry_utc, utc=True, format="mixed")
    t = t.sort_values("entry_utc").reset_index(drop=True)
    lots = t.lots.astype(float) if "lots" in t else pd.Series(0.01, index=t.index)   # E1 baseline: fixed 0.01
    bal = START_BAL + t.pnl_usd.cumsum().shift(1).fillna(0.0)
    dist = (t.entry - t.stop).abs()
    spread = t.entry_spread.astype(float).fillna(0.0)
    o = pd.DataFrame({
        "client_id": t.client_id, "strategy": t.strategy, "side": t.side, "entry_utc": t.entry_utc,
        "year": t.entry_utc.dt.year, "lots": lots, "balance_at_entry": bal.round(2),
        "policy": policy, "policy_risk_pct": pct,
        "expected_risk_usd": (bal * pct / 100).round(2) if pct else np.nan,
        "ref_1pct_risk_usd": (bal * 0.01).round(2),
        "entry": t.entry, "stop": t.stop, "stop_distance_price": dist.round(2),
        "actual_risk_usd": (dist * 100 * lots).round(2),
        "actual_risk_with_costs_usd": ((dist + spread + ENTRY_SLIP + STOP_SLIP) * 100 * lots).round(2),
    })
    o["actual_risk_pct"] = (o.actual_risk_with_costs_usd / o.balance_at_entry * 100).round(2)
    ref = o.expected_risk_usd if pct else o.ref_1pct_risk_usd
    o["risk_vs_expected"] = (o.actual_risk_with_costs_usd / ref).round(2)
    o["exit_reason"], o["pnl_usd"], o["r"] = t.reason, t.pnl_usd, t.r
    o["realised_loss_usd"] = np.where(t.pnl_usd < 0, t.pnl_usd, 0.0)
    o.to_csv(rep / "risk_per_trade.csv", index=False)

    def agg(g):
        sl = g[g.exit_reason == "SL"]
        return pd.Series({
            "Trades": len(g), "Start Balance": g.balance_at_entry.iloc[0],
            "Expected Risk avg $": round(float(g.expected_risk_usd.mean()), 2) if pct else None,
            "1% Ref avg $": round(float(g.ref_1pct_risk_usd.mean()), 2),
            "SL Distance avg $/oz": round(float(g.stop_distance_price.mean()), 2),
            "Actual Risk avg $": round(float(g.actual_risk_with_costs_usd.mean()), 2),
            "Actual Risk max $": round(float(g.actual_risk_with_costs_usd.max()), 2),
            "Actual Risk avg %": round(float(g.actual_risk_pct.mean()), 2),
            "Actual Risk max %": round(float(g.actual_risk_pct.max()), 2),
            "Trades > Expected": int((g.risk_vs_expected > 1.0).sum()),
            "Avg SL Loss $": round(float(sl.pnl_usd.mean()), 2) if len(sl) else None,
            "P/L": round(float(g.pnl_usd.sum()), 2)})
    yr = o.groupby("year").apply(agg, include_groups=False).reset_index()
    yr.to_csv(rep / "risk_per_trade_yearly.csv", index=False)
    q = o.actual_risk_with_costs_usd
    res = {"policy": policy, "risk_pct": pct, "trades": int(len(o)),
           "expected_basis": f"{pct}% of balance" if pct else "fixed 0.01 lot - no risk budget; compared with 1% reference",
           "actual_risk_usd": {"mean": round(float(q.mean()), 2), "median": round(float(q.median()), 2),
                               "p90": round(float(q.quantile(.9)), 2), "max": round(float(q.max()), 2), "min": round(float(q.min()), 2)},
           "actual_risk_pct_of_balance": {"mean": round(float(o.actual_risk_pct.mean()), 2),
                                          "median": round(float(o.actual_risk_pct.median()), 2),
                                          "max": round(float(o.actual_risk_pct.max()), 2)},
           "stop_distance_price": {"mean": round(float(o.stop_distance_price.mean()), 2),
                                   "median": round(float(o.stop_distance_price.median()), 2),
                                   "max": round(float(o.stop_distance_price.max()), 2)},
           "trades_above_expected": int((o.risk_vs_expected > 1.0).sum()),
           "trades_above_2x_expected": int((o.risk_vs_expected > 2.0).sum()),
           "trades_above_5pct_of_balance": int((o.actual_risk_pct > 5).sum()),
           "sl_exits": int((o.exit_reason == "SL").sum()),
           "avg_sl_loss_usd": round(float(o[o.exit_reason == "SL"].pnl_usd.mean()), 2) if (o.exit_reason == "SL").any() else None,
           "largest_single_loss_usd": round(float(o.pnl_usd.min()), 2)}
    (rep / "risk_per_trade_summary.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res


if __name__ == "__main__":
    r = main(Path(sys.argv[1]), Path(sys.argv[2]))
    print(json.dumps(r, indent=1))
    p = Path(sys.argv[2]) / "risk_per_trade_yearly.csv"
    if p.exists():
        print(pd.read_csv(p).to_string(index=False))
