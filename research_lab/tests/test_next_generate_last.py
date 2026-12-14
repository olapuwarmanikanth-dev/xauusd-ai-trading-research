"""generate_last() must equal the last-bar orders of generate() for every production candidate (random as-of windows)."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from strategies import library
from xr import config
from xr.data.store import Store

ROOT = Path(__file__).resolve().parents[1]
CANDS = ROOT / "reports/next_improvement_phase/experiments/E2_corrected_execution/run/candidates_snapshot.json"


@pytest.mark.skipif(not CANDS.exists(), reason="candidate snapshot not present")
def test_generate_last_equals_generate_on_the_last_bar():
    s = config.load()
    store = Store(s.path("historical"))
    cands = json.loads(CANDS.read_text())
    rng = np.random.default_rng(11)
    checked = with_signal = 0
    frames = {}
    for c in cands:
        tf = c["tf"]
        if tf not in frames:
            frames[tf] = store.read(tf, pd.Timestamp("2015-01-01", tz="UTC"), pd.Timestamp("2026-12-01", tz="UTC")).reset_index(drop=True)
        full = frames[tf]
        p = {**library.DEFAULTS.get(c["family"].split(":")[-1].split("+")[0], library.COMMON), **c["params"]}
        n = 3000 if tf in ("H4", "D1") else 2000
        sig, _ = library.signals(full, c["family"], p, tf)
        hits = np.flatnonzero(sig.to_numpy() != 0)
        ends = list(rng.choice(np.arange(n, len(full)), 6, replace=False)) + \
            list(rng.choice(hits[hits > n], 6, replace=False))          # include bars that do carry a signal
        for e in ends:
            df = full.iloc[e - n:e + 1].reset_index(drop=True)
            last_close = df.time.iat[-1] + pd.Timedelta(minutes=library.TF_MIN[tf])
            a = [o for o in library.generate(df, c["family"], p, tf) if pd.Timestamp(o.time) == last_close]
            b = library.generate_last(df, c["family"], p, tf)
            assert [(o.time, o.direction, o.stop, o.target, o.expire) for o in a] == \
                   [(o.time, o.direction, o.stop, o.target, o.expire) for o in b], (c["family"], tf, e)
            checked += 1
            with_signal += bool(a)
    assert checked == 12 * len(cands) and with_signal >= len(cands)


def test_price_action_summary_tail_equals_full_features():
    from xr import price_action
    s = config.load()
    h1 = Store(s.path("historical")).read("H1", pd.Timestamp("2020-01-01", tz="UTC"), pd.Timestamp("2021-06-01", tz="UTC"))
    rng = np.random.default_rng(3)
    for e in rng.integers(600, len(h1), 15):
        df = h1.iloc[e - 500:e].reset_index(drop=True)
        full = price_action.features(df).tail(3)
        fast = price_action.features(df, touch_tail=3).tail(3)
        pd.testing.assert_frame_equal(full, fast)
