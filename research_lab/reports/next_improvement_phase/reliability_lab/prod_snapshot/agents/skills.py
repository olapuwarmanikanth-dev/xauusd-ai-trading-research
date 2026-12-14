"""AGENT 12 - Skills curriculum + coverage guard (bottom -> top).

SKILLS lists every trading skill from market basics to research science. Each skill points to WHERE the agent has
it (strategy families, analyst-method keys, modules). audit() checks every pointer really exists, how far each
family got (optimised / validated / verdict) and writes docs/TRADING_SKILLS.md + knowledge/skills.json.
ensure_coverage() makes sure nothing pending is ever forgotten: every family x RESEARCH_TFS has an optimise job,
every transcript is extracted, every video without a transcript has a (retrying) video job, methods are relearned
when new transcripts exist. Doctor calls it every 30 min; enqueue() de-duplicates, so it is safe to repeat."""

import importlib
import json
from datetime import datetime, timezone

from strategies import library
from xr.db import now

RESEARCH_TFS = ("H1", "M15", "H4")

# level, skill, what a professional must know, where the agent has it, gap (None = covered)
SKILLS = [
    (1, "Instrument & costs", "XAUUSD 100 oz/lot, $0.01 point, spread, slippage, swap, gaps, broker EET time",
     {"modules": ["xr.engine", "xr.clock"]}, None),
    (1, "Order types & fills", "market / stop / limit, fill on next tick, SL-first in an ambiguous bar",
     {"modules": ["xr.engine"]}, None),
    (1, "Sessions", "Asia / London / New York, overlaps, rollover, weekend gap",
     {"families": ["asian_range_breakout", "london_breakout", "ny_breakout", "orb_ny"],
      "methods": ["session_timing"]}, None),
    (2, "Candles & price action", "body / wick, rejection, engulfing, pin bar, inside bar, Heikin Ashi",
     {"families": ["candle_patterns", "hammer_reversal", "inside_bar", "heikin_ashi", "ema_ha_cross"],
      "methods": ["candlestick_confirmation"]}, None),
    (3, "Market structure", "swings, HH/HL - LH/LL, BOS, CHOCH, ranges",
     {"families": ["bos_choch", "bos_continuation"], "methods": ["market_structure", "bos_choch"],
      "modules": ["agents.playbook"]}, None),
    (3, "Trend", "trend definition, pullbacks, trend strength (ADX), trend following",
     {"families": ["ema_cross", "ema_pullback", "ema_stack_pullback", "trend_rider", "adx_dmi", "adx_momentum",
                   "donchian_breakout", "supertrend"], "methods": ["trend_direction"]}, None),
    (4, "Support & resistance", "horizontal S/R, zones, flips, supply / demand",
     {"families": ["sr_bounce", "sr_break_retest"], "methods": ["support_resistance", "supply_demand_zones"]}, None),
    (4, "Key levels", "PDH/PDL, weekly high/low, round numbers, pivots",
     {"families": ["round_numbers", "pivot_points", "topdown_confluence"],
      "methods": ["key_levels_prev_hl", "round_numbers", "pivot_points"]}, None),
    (4, "Fibonacci", "retracements 38.2-78.6, OTE, extensions",
     {"families": ["ote_fib"], "methods": ["fibonacci"]}, None),
    (4, "Trendlines & channels", "two-touch lines, channel breaks, retests",
     {"families": ["trendline_break", "donchian_breakout", "keltner_breakout"], "methods": ["trendline_channel"]},
     None),
    (5, "Chart patterns", "double top/bottom, H&S, triangles, flags",
     {"families": ["double_top_bottom", "head_shoulders", "triangle_breakout", "flag_breakout"],
      "methods": ["chart_patterns"]}, None),
    (6, "Moving averages", "EMA/SMA/HMA/KAMA, crosses, stacks, dynamic S/R",
     {"families": ["ema_cross", "hull_ma", "kama_cross", "multi_rsi"], "methods": ["moving_averages"]}, None),
    (6, "Momentum oscillators", "RSI, Stochastic, CCI, Williams %R, MFI, CMO, Fisher, RVI, DeMarker, divergence",
     {"families": ["rsi_reversion", "stochastic", "williams_r", "cmc_winner", "swing_cci_rsi", "fisher_transform",
                   "rvi", "demarker", "rsi_divergence", "connors_rsi2"], "methods": ["rsi_momentum"]}, None),
    (6, "Volatility tools", "ATR, Bollinger, Keltner, squeeze, z-score",
     {"families": ["atr_breakout", "bollinger_breakout", "bollinger_reversion", "squeeze_breakout",
                   "zscore_reversion", "keltner_breakout"]}, None),
    (6, "Volume", "tick volume, OBV, force index, volume spikes",
     {"families": ["obv_trend", "force_index", "vwap_bands", "vwap_bands_trend", "volume_profile",
                   "volume_profile_accept"], "methods": ["volume"]}, None),
    (7, "Smart money (ICT/SMC)", "liquidity pools, sweeps, FVG, order blocks, premium/discount, PO3, silver bullet",
     {"families": ["liquidity_sweep", "fvg_retest", "order_block", "power_of_3", "silver_bullet", "ote_fib"],
      "methods": ["liquidity", "fvg_imbalance", "order_block", "premium_discount"]}, None),
    (7, "Wyckoff", "accumulation / distribution, spring, upthrust",
     {"families": ["wyckoff_spring"]}, None),
    (8, "Multi-timeframe & confluence", "HTF bias -> LTF entry, confluence zones, top-down analysis",
     {"families": ["topdown_confluence"], "methods": ["higher_timeframe_bias", "lower_tf_entry"],
      "modules": ["agents.playbook", "agents.analyst_agent"]}, None),
    (9, "Macro & news", "Fed, CPI, NFP, DXY, real yields, risk-off flows",
     {"families": ["nfp_breakout"], "methods": ["fundamentals_news", "dollar_yields"],
      "modules": ["xr.data.context", "agents.regime_lab"]},
     "CPI release dates missing (bls.gov refuses automated clients); FOMC / NFP / yields / COT / DXY in place"),
    (9, "Seasonality", "day-of-week, Monday gap, month effects",
     {"families": ["dow_seasonal", "monday_gap_fade"]}, None),
    (10, "Risk management", "1 % risk, ATR / structure stops, RR, max drawdown, no martingale / averaging",
     {"modules": ["xr.engine", "xr.safety"], "methods": ["stop_loss_placement", "targets_rr", "risk_management"]},
     None),
    (11, "Trade management", "trailing stops, breakeven, partial exits, time exits",
     {"modules": ["xr.engine", "agents.manage_study"]}, None),
    (12, "Scenario planning", "if-then plans, invalidation, no-trade decisions",
     {"modules": ["agents.playbook"], "methods": ["scenario_planning"]}, None),
    (13, "Research science", "no look-ahead, costs, train/validation/OOS, walk-forward, Monte Carlo, stability",
     {"modules": ["agents.validation_agent", "agents.optimization_agent"]}, None),
    (13, "Regime awareness", "trend / range / volatility regimes, what works where",
     {"modules": ["agents.analyst_agent", "agents.regime_lab"]}, None),
    (13, "Lucky-winner control", "multiple testing: deflated Sharpe, random-entry benchmark, clean forward holdout",
     {"modules": ["agents.regime_lab"]}, None),
    (14, "Psychology & discipline", "patience, no revenge trading, rules over feelings",
     {"modules": ["xr.safety"], "methods": ["psychology"]}, None),
]


class SkillAgent:
    name = "skills"

    def __init__(self, settings, db, scheduler=None):
        self.s, self.db = settings, db
        self.sch = scheduler

    def _family_status(self) -> dict:
        st = {}
        for r in self.db.query("SELECT payload_json, status FROM jobs WHERE kind='optimize'"):
            p = json.loads(r["payload_json"])
            if p.get("family") and p.get("tf"):
                st.setdefault(p["family"], {})[p["tf"]] = r["status"]
        val = {}
        for r in self.db.query("SELECT json_extract(detail_json,'$.family') f, json_extract(detail_json,'$.tf') t, "
                               "MIN(passed) ok FROM validations WHERE json_extract(detail_json,'$.vid') IS NOT NULL "
                               "GROUP BY json_extract(detail_json,'$.vid')"):
            k = (r["f"], r["t"])
            val[k] = val.get(k, False) or bool(r["ok"])
        for r in self.db.query("SELECT detail_json FROM failed_strategies"):       # older runs (before the vid)
            d = json.loads(r["detail_json"] or "{}")
            if d.get("family"):
                val.setdefault((d["family"], d.get("tf")), False)
        return {"optimize": st, "validated": val}

    def audit(self) -> dict:
        from agents.method_agent import METHODS
        fs = self._family_status()
        out = []
        for lvl, name, what, refs, gap in SKILLS:
            missing = [f for f in refs.get("families", []) if f not in library.FAMILIES]
            missing += [m for m in refs.get("methods", []) if m not in METHODS]
            for mod in refs.get("modules", []):
                try:
                    importlib.import_module(mod)
                except Exception:  # noqa: BLE001
                    missing.append(mod)
            fams = refs.get("families", [])
            done = sum(1 for f in fams for tf in RESEARCH_TFS if fs["optimize"].get(f, {}).get(tf) == "done")
            passed = sorted({f"{f} {tf}" for (f, tf), ok in fs["validated"].items() if ok and f in fams})
            tested = sorted({f for (f, tf) in fs["validated"] if f in fams})
            out.append({"level": lvl, "skill": name, "what": what, "families": fams, "missing": missing,
                        "optimised_cells": f"{done}/{len(fams) * len(RESEARCH_TFS)}" if fams else "-",
                        "validated_families": len(tested), "passed": passed, "gap": gap,
                        "status": "BROKEN REF" if missing else "GAP" if gap else
                        "LEARNED (edge found)" if passed else "LEARNED (tested, no edge yet)" if tested else
                        "BUILT (testing queued)" if fams else "BUILT"})
        self._write(out)
        return {"skills": out, "gaps": [x for x in out if x["gap"] or x["missing"]]}

    def ensure_coverage(self) -> dict:
        """Queue every missing piece of work (de-duplicated by the scheduler)."""
        from agents.scheduler import Scheduler
        sch = self.sch or Scheduler(self.s, self.db)
        before = self.db.query("SELECT COUNT(*) n FROM jobs")[0]["n"]
        for tf in RESEARCH_TFS:
            for fam in library.FAMILIES:
                sch.enqueue("optimize", {"family": fam, "tf": tf})
        for r in self.db.query("SELECT v.video_id FROM videos v WHERE v.status='transcribed'"):
            sch.enqueue("extract", {"video_id": r["video_id"]})
        for r in self.db.query("SELECT v.id FROM strategy_versions v JOIN strategies s ON s.id=v.strategy_id "
                               "WHERE s.origin='video'"):
            sch.enqueue("develop", {"strategy_version_id": r["id"]})
        for r in self.db.query("SELECT video_id, url FROM videos WHERE status IN ('pending_transcript')"):
            sch.enqueue("video", {"url": r["url"] or f"https://youtu.be/{r['video_id']}"})
        for r in self.db.query("SELECT payload_json FROM jobs WHERE kind='validate' AND status='done'"):
            q = json.loads(r["payload_json"])
            sch.enqueue("manage", {"family": q["family"], "tf": q["tf"], "params": q["params"]})
        n_tr = self.db.query("SELECT COUNT(DISTINCT video_id) n FROM transcripts")[0]["n"]
        kp = self.s.root / "knowledge" / "analysis_methods.json"
        learned = json.loads(kp.read_text(encoding="utf-8")).get("videos", 0) if kp.exists() else 0
        if n_tr > learned + 2:
            sch.enqueue("methods", {"transcripts": n_tr})
        added = self.db.query("SELECT COUNT(*) n FROM jobs")[0]["n"] - before
        if added:
            self.db.log(self.name, f"coverage: {added} missing job(s) queued")
        return {"queued": added}

    def _write(self, out):
        ts = datetime.now(timezone.utc)
        L = [f"# Trading skills - bottom to top ({ts:%Y-%m-%d %H:%M} UTC)", "",
             "Status: LEARNED (edge found) = passed 12-y validation; LEARNED (tested, no edge yet) = the agent knows "
             "it and has the evidence that it does not pay on gold alone; BUILT = coded, tests queued; GAP = still "
             "to build.", "", "| Lvl | Skill | Status | Optimised (fam x TF) | Validated fams | Passed | Gap |",
             "|---|---|---|---|---|---|---|"]
        L += [f"| {x['level']} | {x['skill']} | {x['status']} | {x['optimised_cells']} | {x['validated_families']} | "
              f"{', '.join(x['passed']) or '-'} | {x['gap'] or '-'} |" for x in out]
        L += ["", "## What each skill covers", ""] + [f"- **{x['skill']}**: {x['what']}" for x in out]
        (self.s.root / "docs").mkdir(exist_ok=True)
        (self.s.root / "docs" / "TRADING_SKILLS.md").write_text("\n".join(L), encoding="utf-8")
        kd = self.s.root / "knowledge"
        kd.mkdir(exist_ok=True)
        (kd / "skills.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
