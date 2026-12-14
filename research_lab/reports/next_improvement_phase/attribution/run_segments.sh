#!/bin/bash
# OOS replay 2013-01-01..2026-12-11 in latch segments (prereg 3202cf0f). Research only.
cd "$(dirname "$0")/../demo_replay"
start="2013-01-01"; i=1
while :; do
  out="run_oos_seg$i"
  python demo_replay.py --start "$start" --gate on --no-quarantine --out "$out" > "$out.log" 2>&1
  nxt=$(python -c "
import sqlite3,pandas as pd
c=sqlite3.connect('$out/replay.sqlite')
r=c.execute(\"select min(ts_utc) from risk_events where rule='rejected' and detail_json like '%max_drawdown%'\").fetchone()[0]
print('' if r is None else str(pd.Timestamp(r).date()))")
  echo "seg$i start=$start latch=${nxt:-none}"
  [ -z "$nxt" ] && break
  start="$nxt"; i=$((i+1))
  [ $i -gt 6 ] && break
done
echo ALL_DONE
