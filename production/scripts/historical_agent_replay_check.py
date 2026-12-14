"""Equivalence check for the replay prefilter (read-only). For random M15 cycles that the prefilter SKIPS, the real
as-of DecisionEngine.signals() must return no fresh signal; for random cycles it KEEPS, report how often the as-of
signals agree with the prefilter (information)."""
import json, sys, time
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.historical_agent_replay import (CachedStore, ReplayDE, frozen_candidates, load_lab, signal_closes,
                                             build_cycles)
from agents.decision_engine import AsOfStore
from agents.health_agent import HealthAgent
from xr import config
from xr.broker import load_spec
from xr.data.store import Store
from xr.db import DB
from xr.risk import RiskEngine
import tempfile

n_skip, n_keep, out = int(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3])
s = config.load(); cs = CachedStore(Store(s.path("historical")))
cands = frozen_candidates(s); lab = load_lab(s, cands)
tmp = Path(tempfile.mkdtemp()); db = DB(tmp / "c.sqlite"); spec = load_spec(s.root / "data/context/broker_spec.json")
de = ReplayDE(s, db, cs, RiskEngine(s, spec, db, control_dir=tmp, mode="paper"), HealthAgent(s, db), cands, lab)
start, end = pd.Timestamp("2014-01-01", tz="UTC"), pd.Timestamp("2026-12-07", tz="UTC")
m1 = cs.store.read("M1", start, end)
m1t = m1.time.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy().astype("datetime64[ns]")
keep = set(build_cycles(signal_closes(s, cs, cands, start), m1t))
blocks = m1.time.dt.floor("15min")
first = np.flatnonzero(blocks.ne(blocks.shift()).to_numpy())          # first M1 bar of every 15-min block
rng = np.random.default_rng(5)
skip_idx = rng.choice([i for i in first if i not in keep], n_skip, replace=False)
keep_idx = rng.choice(sorted(keep), n_keep, replace=False)
el = de.eligible("paper")
res = {"skipped_checked": 0, "skipped_with_fresh_signal": [], "kept_checked": 0, "kept_with_signal": 0}
t0 = time.time()
for i in skip_idx:
    T = m1.time.iat[i] + pd.Timedelta(minutes=1)
    sig = de.signals(AsOfStore(cs, T), el)
    res["skipped_checked"] += 1
    if sig:
        res["skipped_with_fresh_signal"].append({"T": str(T), "signals": sig})
for i in keep_idx:
    T = m1.time.iat[i] + pd.Timedelta(minutes=1)
    res["kept_checked"] += 1
    res["kept_with_signal"] += bool(de.signals(AsOfStore(cs, T), el))
res["seconds"] = round(time.time() - t0)
out.write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
print(json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in res.items()}))
