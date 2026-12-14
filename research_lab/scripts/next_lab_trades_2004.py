"""Never-seen period lab trades 2004-07 .. 2013-12 for the 20 agent candidates (same fixed parameters, same lab
backtest engine and costs as data/processed/regime_lab/trades_*.parquet, which start in 2014). Research copy only.
Resumable: a strategy whose output file exists is skipped. Nothing is fitted; parameters come from the E2 snapshot.
Usage: python scripts/next_lab_trades_2004.py [family_tf ...]"""

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from agents.backtest_agent import BacktestAgent   # noqa: E402
from xr import config                             # noqa: E402
from xr.data.store import Store                   # noqa: E402
from xr.db import DB                              # noqa: E402

OUT = ROOT / "data" / "processed" / "never_seen_2004_2013"
START, END = "2004-07-01", "2013-12-31"


def main(only):
    s = config.load()
    db = DB(ROOT / "database" / "research.sqlite3")
    bt = BacktestAgent(s, db, Store(s.path("historical")))
    cands = json.loads((ROOT / "reports/next_improvement_phase/experiments/E2_corrected_execution/run/"
                        "candidates_snapshot.json").read_text())
    OUT.mkdir(parents=True, exist_ok=True)
    for c in cands:
        name = f"{c['family'].replace(':', '_')}_{c['tf']}"
        if only and name not in only:
            continue
        f = OUT / f"trades_{name}.parquet"
        if f.exists():
            continue
        t0 = time.time()
        tr = bt.trades(c["family"], c["params"], c["tf"], START, END)
        tr = tr[["entry_utc", "exit_utc", "direction", "entry", "stop", "target", "r", "pnl_usd"]].copy()
        tr.to_parquet(f, index=False)
        print(f"{name}: {len(tr)} trades in {time.time() - t0:.0f}s", flush=True)
    (OUT / "DONE").write_text("ok")


if __name__ == "__main__":
    main(set(sys.argv[1:]))
