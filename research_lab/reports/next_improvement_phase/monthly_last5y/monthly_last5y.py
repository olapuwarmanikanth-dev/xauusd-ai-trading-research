"""Monthly P/L, last 5 years (2022-01 .. latest), 0.01 lot, ONE position, $500 start (research only, 2026-12-09).
Sets: E6_3 (ex-ante approved, main) and ema_stack_pullback+atr_breakout H4 (exploratory, selection bias).
Lab trades incl. costs; not the full agent. Usage: python monthly_last5y.py"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "reports/next_improvement_phase/training/multi_position"))
from multi_position_study import run  # noqa: E402
SETS = {"E6_3": ["ema_stack_pullback H4", "ema_pullback H4", "atr_breakout H4"],
        "PAIR_exploratory": ["ema_stack_pullback H4", "atr_breakout H4"]}
lab = pd.read_csv(ROOT / "reports/next_improvement_phase/strategy_validation/lab_trades_with_asof_regime.csv")
for c in ("entry_utc", "exit_utc"):
    lab[c] = pd.to_datetime(lab[c], utc=True, format="mixed")
lab = lab[lab.entry_utc >= "2022-01-01"]
for name, s in SETS.items():
    r, d = run(lab[lab.strategy.isin(s)].copy(), "ONE", None)
    d["month"] = pd.to_datetime(d.x * 60, unit="s").dt.to_period("M")
    bal, rows = 500.0, []
    for mth, g in d.groupby("month"):
        e = bal + g.pnl.cumsum().to_numpy(); pk = np.maximum.accumulate(np.r_[bal, e])[1:]
        p = float(g.pnl.sum())
        rows.append({"Month": str(mth), "Start Balance": round(bal, 2), "P/L": round(p, 2), "Return %": round(p / bal * 100, 1),
                     "End Balance": round(bal + p, 2), "Trades": len(g), "Win %": round((g.pnl > 0).mean() * 100, 1),
                     "Max DD %": round(float(((pk - e) / pk).max() * 100), 1)})
        bal += p
    t = pd.DataFrame(rows); t.to_csv(OUT / f"monthly_{name}.csv", index=False)
    print(f"== {name}: trades {r['trades']} final {r['final']} pf {r['pf']} maxDD {r['closed_max_dd%']} lowest {r['min_closed_equity']} "
          f"months+ {(t['P/L'] > 0).sum()}/{len(t)}")
    print(t.to_string(index=False))
