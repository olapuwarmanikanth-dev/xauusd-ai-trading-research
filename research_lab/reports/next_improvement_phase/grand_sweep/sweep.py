"""GRAND SWEEP stage 0: trades of every library family on D1 / M30 / M5 / M1, 2004-2026, realistic costs.
Resumable cache trades/<family>_<tf>.parquet (+ .err for failures). Usage: python sweep.py [TF ...]"""

import pathlib
import sys
import tempfile
import time
import traceback

import pandas as pd

OUT = pathlib.Path(__file__).resolve().parent
ROOT = OUT.parents[2]
sys.path.insert(0, str(ROOT))
from strategies import library   # noqa: E402
from xr import config   # noqa: E402
from xr.db import DB   # noqa: E402
from xr.engine import Costs   # noqa: E402
from agents.backtest_agent import BacktestAgent   # noqa: E402

library.TF_MIN.setdefault("M30", 30)
TFS = sys.argv[1:] or ["D1", "M30", "M5", "M1"]
CACHE = OUT / "trades"
CACHE.mkdir(exist_ok=True)


def main():
    s = config.load()
    bt = BacktestAgent(s, DB(pathlib.Path(tempfile.gettempdir()) / "grand_sweep_tmp.sqlite"))
    r = s.raw["costs_realistic"]
    costs = Costs(0.15, 0.05, 0.10, 100, 0.0, ambiguity="conservative", delay_bars=int(r["delay_bars"]),
                  swap_long=r["swap_long_usd_per_lot"], swap_short=r["swap_short_usd_per_lot"],
                  triple_swap_weekday=r["triple_swap_weekday"])
    fams = list(library.FAMILIES)
    for tf in TFS:
        for fam in fams:
            f = CACHE / f"{fam}_{tf}.parquet"
            e = CACHE / f"{fam}_{tf}.err"
            if f.exists() or e.exists():
                continue
            t0 = time.time()
            try:
                t = bt.trades(fam, {}, tf, "2004-01-01", "2026-12-11", costs)
                t.to_parquet(f, index=False)
                print(f"{tf} {fam}: {len(t)} trades {time.time() - t0:.0f}s", flush=True)
            except Exception:
                e.write_text(traceback.format_exc())
                print(f"{tf} {fam}: ERROR {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
