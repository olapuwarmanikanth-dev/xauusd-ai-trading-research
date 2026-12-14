"""Phase-A analysis cache WITHOUT recomputation (golden rule: never redo finished work).

The E4a replay (0.5 % risk) decided on 24,901 of 24,902 cycles because it almost never had a position open, and every
decision row stores the FULL agent analysis (evidence_json: market condition, higher timeframe, liquidity, levels,
events, intermarket, every strategy signal with stop/target/calibration). This script copies that analysis into a flat
cache; cycles missing in E4a are taken from the other finished replays (same analysis code). Read-only on the replay
DBs. Output: data/processed/analysis_cache/cycles.parquet (one row per cycle) and signals.parquet (one row per signal).
Usage: python scripts/next_build_analysis_cache.py"""

import json
import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
EXP = ROOT / "reports" / "next_improvement_phase" / "experiments"
OUT = ROOT / "data" / "processed" / "analysis_cache"
SOURCES = ["E4a_risk_0p5", "E4b_risk_1p0", "E2_corrected_execution", "E5b_regime_cells", "E5a_regime_align",
           "E6_approved_selection"]


def rows(name):
    con = sqlite3.connect(f"file:{EXP / name / 'run' / 'replay.sqlite'}?mode=ro", uri=True)
    for ts, ev in con.execute("SELECT ts_utc, evidence_json FROM decisions ORDER BY id"):
        yield ts, ev
    con.close()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    seen, cyc, sig = set(), [], []
    for src in SOURCES:
        for ts, ev in rows(src):
            if ts in seen:
                continue
            e = json.loads(ev)
            mc, ht, lq = e.get("1_market_condition", {}), e.get("2_higher_timeframe", {}), e.get("3_liquidity", {})
            lv, evn, im = e.get("4_levels", {}), e.get("5_events", {}), e.get("5b_intermarket_info", {})
            ms = e.get("6_matching_strategies", {})
            sigs = ms.get("signals_now") or []
            if "6_matching_strategies" not in e:
                continue                                     # incomplete analysis (e.g. guard stop) - try other sources
            seen.add(ts)
            h1 = (lq.get("h1") or {})
            cyc.append({"ts_utc": ts, "source": src, "direction": mc.get("direction"), "volatility": mc.get("volatility"),
                        "vol_change": mc.get("vol_change"), "adx": mc.get("adx"), "efficiency": mc.get("efficiency"),
                        "abnormal": mc.get("abnormal"), "d1_vs_ema50": ht.get("d1_vs_ema50"), "h4_regime": ht.get("h4_regime"),
                        "playbook_bias": ht.get("playbook_bias"), "h1_zone": h1.get("zone"), "h1_range_hi": h1.get("range_hi"),
                        "h1_range_lo": h1.get("range_lo"), "m15_events": "|".join(lq.get("m15_events") or []),
                        "level_nearest": lv.get("nearest"), "level_touches": lv.get("touches"),
                        "levels_json": json.dumps({"above": lv.get("above"), "below": lv.get("below")}),
                        "events_next_24h": len(evn.get("next_24h") or []), "events_json": json.dumps(evn.get("next_24h") or []),
                        "dxy_chg_24h": (im.get("dxy") or {}).get("chg_24h_pct"), "real10y_chg_5d": (im.get("real10y") or {}).get("chg_5d"),
                        "cot_z": (im.get("cot_mm_net_pct") or {}).get("z"), "n_signals": len(sigs),
                        "eligible": "|".join(ms.get("eligible") or [])})
            for s in sigs:
                sig.append({"ts_utc": ts, **{k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in s.items()}})
    c = pd.DataFrame(cyc).sort_values("ts_utc").reset_index(drop=True)
    s = pd.DataFrame(sig)
    c.to_parquet(OUT / "cycles.parquet", index=False)
    s.to_parquet(OUT / "signals.parquet", index=False)
    meta = {"cycles": len(c), "signals": len(s), "by_source": c.source.value_counts().to_dict(),
            "first": c.ts_utc.iloc[0], "last": c.ts_utc.iloc[-1], "signal_columns": list(s.columns)}
    (OUT / "cache_meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
