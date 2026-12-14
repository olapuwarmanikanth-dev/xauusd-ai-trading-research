"""CYCLE-2 AS-OF REPLAY (research copy). Runs xr/cycle2_pipeline exactly as the live shadow would, once per week
(Sunday 23:00 UTC cursor) from 2026-01-01, using only bars closed at each cursor. Answers the operator's question:
"did the agent improve itself?" - i.e. did continuous investigation find a repeated, statistically meaningful,
preventable failure pattern, register research, and did any solution survive the pre-registered criteria?
Output: cycle2_replay_2026/ (separate from the live shadow folder). No orders.
Usage: python cycle2_replay.py [END_DATE] [--no-decisions]"""
import json, sys, time
from pathlib import Path
import pandas as pd
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from xr import config                       # noqa: E402
from xr.data.store import Store             # noqa: E402
from xr import cycle2_pipeline as pipe      # noqa: E402
OUT = Path(__file__).parent / "cycle2_replay_2026"
END = pd.Timestamp(next((a for a in sys.argv[1:] if not a.startswith("--")), "2026-12-01"), tz="UTC")
s = config.load()
assert (s.raw.get("safety") or {}).get("LIVE_TRADING") is False
store = Store(s.path("historical"))
start = pd.Timestamp("2026-01-01", tz="UTC")
cursors = [c + pd.Timedelta(hours=23) for c in pd.date_range(pd.Timestamp("2026-01-04", tz="UTC"), END, freq="W-SUN")] + [END]
log = []
for cur in cursors:
    t0 = time.time()
    st = pipe.run(settings=s, store=store, store_root=s.path("historical"), out_dir=OUT, start=start, now=cur,
                  hist_dir=Path(__file__).parent, decisions="--no-decisions" not in sys.argv)
    row = {"cursor": str(cur), "closed": st.get("trades", {}).get("closed"),
           "B_balance": st.get("scenarios", {}).get("B_10000", {}).get("balance"),
           "A_balance": st.get("scenarios", {}).get("A_2500", {}).get("balance"),
           "patterns_sig": [k for k, v in st.get("patterns", {}).items() if v == "SIGNIFICANT"],
           "patterns_watch": [k for k, v in st.get("patterns", {}).items() if v == "WATCH"],
           "research": [(r.get("pattern"), {k: v["status"] for k, v in r.get("solutions", {}).items()})
                        for r in st.get("prevention_research_this_run", [])],
           "safety_blocked": st.get("safety", {}).get("blocked_new_entries"), "errors": st.get("errors"),
           "sec": round(time.time() - t0)}
    log.append(row)
    print(json.dumps(row, default=str), flush=True)
(OUT / "replay_log.json").write_text(json.dumps(log, indent=1, default=str))
