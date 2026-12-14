"""Knowledge base for the operator's 5 focus concepts: search YouTube (no API key), store transcripts tagged
`concept:<name>`, extract rule evidence. Idempotent (already transcribed videos are skipped).
    python scripts/learn_concepts.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from agents.extraction_agent import ExtractionAgent  # noqa: E402
from agents.video_agent import VideoAgent  # noqa: E402
from xr import config  # noqa: E402
from xr.db import DB  # noqa: E402

CONCEPTS = {
    "bos_continuation": ["ICT break of structure BOS continuation entry rules", "smart money BOS pullback entry XAUUSD"],
    "ema_stack_pullback": ["EMA 9 21 50 200 trend pullback strategy rules", "EMA ribbon pullback gold scalping strategy"],
    "vwap_rsi": ["VWAP RSI strategy rules intraday", "VWAP mean reversion RSI confirmation gold"],
    "sr_break_retest": ["break and retest strategy support resistance rules", "breakout retest entry stop loss rules gold"],
    "mtf_trend_confirmation": ["multi timeframe trend confirmation strategy rules", "top down analysis H4 H1 M15 entry gold"],
}
CONCEPTS2 = {
    "silver_bullet": ["ICT silver bullet strategy rules"], "power_of_3": ["ICT power of 3 AMD judas swing rules"],
    "ote_fib": ["ICT optimal trade entry OTE fibonacci rules"], "orb_ny": ["opening range breakout strategy rules"],
    "supertrend": ["supertrend strategy rules gold"], "ichimoku": ["ichimoku cloud trading strategy rules"],
    "psar": ["parabolic SAR strategy rules"], "adx_dmi": ["ADX DMI trading strategy rules"],
    "stochastic": ["stochastic oscillator strategy rules"], "squeeze_breakout": ["TTM squeeze strategy rules"],
    "pivot_points": ["pivot point trading strategy rules"], "round_numbers": ["round number psychological levels gold"],
    "inside_bar": ["inside bar NR7 breakout strategy"], "candle_patterns": ["engulfing pin bar strategy rules"],
    "double_top_bottom": ["double top double bottom trading rules"], "wyckoff_spring": ["wyckoff spring upthrust rules"],
    "heikin_ashi": ["heikin ashi trading strategy rules"], "seasonality": ["gold seasonality day of week"],
    "nfp_breakout": ["trading NFP gold strategy"],
}
if "--batch2" in sys.argv:
    CONCEPTS = CONCEPTS2


def main():
    s = config.load()
    db = DB(s.path("database"))
    va, ex = VideoAgent(s, db), ExtractionAgent(s, db)
    out = []
    for concept, queries in CONCEPTS.items():
        for r in va.learn_concept(concept, queries, n=2 if CONCEPTS is not CONCEPTS2 else 1):
            if r.get("video_id") and r.get("words"):
                r["extract"] = ex.run(r["video_id"], use_ai=True)
            out.append({k: r.get(k) for k in ("concept", "video_id", "words", "family", "error", "skipped")})
    db.log("learn_concepts", f"{len(out)} videos processed")
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
