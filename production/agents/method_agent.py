"""AGENT 10 - Analysis-method learner. Reads every stored transcript (YouTube XAUUSD analysis / live sessions, English
and Hindi auto-captions) and learns HOW traders analyse gold:
  - which methods they use (taxonomy below, English + Devanagari patterns), in what share of videos;
  - the usual ORDER of the workflow (median relative position of the first mention);
  - which methods appear together; short evidence sentences per method.
Writes knowledge/analysis_methods.json (used by the analyst playbook) and docs/ANALYSIS_METHODS.md.
Rule-based and offline; Ollama is optional and not needed."""

import json
import re
from collections import Counter
from datetime import datetime, timezone

import numpy as np

from xr.db import now

# method -> (stage, regex). Stages give the canonical top-down workflow order.
METHODS = {
    "higher_timeframe_bias": ("1 context", r"weekly chart|daily chart|daily time ?frame|higher time ?frame|monthly chart|"
                              r"4 ?h(our)? chart|four hour|h4|डेली|वीकली|फोर आवर|हायर टाइम"),
    "trend_direction": ("1 context", r"uptrend|downtrend|bullish trend|bearish trend|trend is|अपट्रेंड|डाउनट्रेंड|ट्रेंड"),
    "market_structure": ("1 context", r"higher high|higher low|lower high|lower low|market structure|structure|"
                         r"हायर हाई|हायर लो|लोअर हाई|लोअर लो|स्ट्रक्चर"),
    "bos_choch": ("1 context", r"break of structure|\bbos\b|change of character|choch|बीओएस|चोच"),
    "fundamentals_news": ("2 drivers", r"\bnews\b|\bfed\b|fomc|cpi|nfp|non.?farm|interest rate|inflation|powell|tariff|"
                          r"geopolit|\bwar\b|न्यूज़|न्यूज|फेड|इंटरेस्ट रेट"),
    "dollar_yields": ("2 drivers", r"dollar index|\bdxy\b|us dollar|yield|bond|डॉलर"),
    "support_resistance": ("3 levels", r"support|resistance|सपोर्ट|रेजिस्टेंस|रेसिस्टेंस"),
    "supply_demand_zones": ("3 levels", r"supply zone|demand zone|supply|demand|सप्लाई|डिमांड"),
    "key_levels_prev_hl": ("3 levels", r"previous (day|week)(.s)? (high|low)|yesterday.s (high|low)|day high|day low|"
                           r"weekly high|weekly low|all.time high|पिछले दिन"),
    "round_numbers": ("3 levels", r"psychological|round number|\b\d{2}00 level|\b\d{2}50 level"),
    "trendline_channel": ("3 levels", r"trend ?line|(price|ascending|descending|parallel|rising|falling) channel|channel (support|resistance|top|bottom|line|high|low)|ट्रेंड ?लाइन"),
    "fibonacci": ("3 levels", r"fib|retracement|61\.8|0\.618|golden (zone|ratio)|फिबो"),
    "pivot_points": ("3 levels", r"pivot|पिवट"),
    "liquidity": ("4 smart money", r"liquidity|stop hunt|stop loss hunt|sweep|grab|equal highs|equal lows|"
                  r"लिक्विडिटी|स्टॉप हंट"),
    "fvg_imbalance": ("4 smart money", r"fair value gap|\bfvg\b|imbalance|एफवीजी|इंबैलेंस"),
    "order_block": ("4 smart money", r"order block|\bob\b|ऑर्डर ब्लॉक"),
    "premium_discount": ("4 smart money", r"(premium|discount) (zone|area|level|side|region)|equilibrium|प्रीमियम ज़ोन|डिस्काउंट ज़ोन"),
    "chart_patterns": ("5 patterns", r"head and shoulder|double top|double bottom|triangle|wedge|flag|pennant|"
                       r"cup and handle|pattern|पैटर्न|हेड एंड शोल्डर|डबल टॉप|डबल बॉटम"),
    "candlestick_confirmation": ("5 patterns", r"engulfing|pin ?bar|doji|hammer|rejection|wick|candle close|"
                                 r"closing (above|below)|कैंडल|रिजेक्शन|विक"),
    "breakout_retest": ("5 patterns", r"breakout|break ?out|retest|re-test|ब्रेकआउट|रीटेस्ट"),
    "moving_averages": ("6 indicators", r"moving average|\bema\b|\bsma\b|200 ma|50 ma|मूविंग एवरेज"),
    "rsi_momentum": ("6 indicators", r"\brsi\b|overbought|oversold|divergence|momentum|आरएसआई|ओवरबॉट|ओवरसोल्ड"),
    "volume": ("6 indicators", r"volume|वॉल्यूम"),
    "session_timing": ("7 timing", r"london|new york|(asian|asia|us|european) session|market open|kill ?zone|लंदन|न्यूयॉर्क"),
    "lower_tf_entry": ("8 execution", r"\b(1|5|15) ?(min|minute)|\bm5\b|\bm15\b|lower time ?frame|entry|एंट्री|फाइव मिनट"),
    "scenario_planning": ("8 execution", r"if (the )?(price|market|gold) (breaks|holds|closes|comes)|scenario|"
                          r"otherwise|invalidat|अगर .{0,30}(ब्रेक|होल्ड)"),
    "stop_loss_placement": ("9 risk", r"stop ?loss|\bsl\b|स्टॉप ?लॉस"),
    "targets_rr": ("9 risk", r"target|take profit|\btp\b|risk.?reward|\brr\b|टारगेट"),
    "risk_management": ("9 risk", r"risk management|lot size|position size|1 ?percent|one percent|capital|"
                        r"रिस्क मैनेजमेंट|लॉट साइज"),
    "psychology": ("9 risk", r"patience|discipline|emotion|greed|fear|overtrad|revenge|धैर्य|डिसिप्लिन"),
}


def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?।])\s+|\s{2,}", text) if 25 < len(s.strip()) < 260]


def analyse_text(text: str) -> dict:
    t = text.lower()
    n = max(len(t), 1)
    out = {}
    for m, (_, pat) in METHODS.items():
        hits = [x.start() for x in re.finditer(pat, t)]
        if hits:
            out[m] = {"count": len(hits), "first_pos": round(hits[0] / n, 3)}
    return out


class MethodAgent:
    name = "methods"

    def __init__(self, settings, db):
        self.s, self.db = settings, db

    def learn(self) -> dict:
        rows = self.db.query("SELECT v.video_id, v.title, v.channel, v.language, t.text FROM transcripts t JOIN videos v "
                             "ON v.video_id=t.video_id GROUP BY v.video_id")
        per, ev, co = {}, {m: [] for m in METHODS}, Counter()
        for r in rows:
            a = analyse_text(r["text"] or "")
            if not a:
                continue
            per[r["video_id"]] = {"title": r["title"], "channel": r["channel"], "methods": a}
            ms = sorted(a)
            co.update((x, y) for i, x in enumerate(ms) for y in ms[i + 1:])
            for s in sentences(r["text"] or ""):
                for m in ms:
                    if len(ev[m]) < 3 and re.search(METHODS[m][1], s.lower()) and re.search(r"\d", s):
                        ev[m].append(f"{s} ({r['channel']})")
        nv = max(len(per), 1)
        stats = []
        for m, (stage, _) in METHODS.items():
            used = [v["methods"][m] for v in per.values() if m in v["methods"]]
            stats.append({"method": m, "stage": stage, "videos_pct": round(100 * len(used) / nv, 1),
                          "mentions": sum(u["count"] for u in used),
                          "typical_position": round(float(np.median([u["first_pos"] for u in used])), 2) if used else None,
                          "evidence": ev[m]})
        stats.sort(key=lambda x: -x["videos_pct"])
        workflow = [x["method"] for x in sorted((x for x in stats if x["videos_pct"] >= 30),
                                                key=lambda x: (x["stage"], x["typical_position"]))]
        res = {"videos": nv, "channels": len({v["channel"] for v in per.values()}), "methods": stats,
               "workflow": workflow, "pairs": [f"{a} + {b}: {c}" for (a, b), c in co.most_common(12)],
               "updated_utc": now()}
        kd = self.s.root / "knowledge"
        kd.mkdir(exist_ok=True)
        (kd / "analysis_methods.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
        self._doc(res)
        self.db.log(self.name, f"learned methods from {nv} videos / {res['channels']} channels")
        return res

    def _doc(self, res):
        L = [f"# How traders analyse XAUUSD (learned from {res['videos']} videos, {res['channels']} channels)",
             f"Updated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC. Popularity is NOT proof of edge - the "
             "playbook levels are checked against 12 years of data in the analyst report.", "",
             "## Typical workflow (methods used in >= 30 % of videos, in stage order)", ""]
        L += [f"{i + 1}. {m}" for i, m in enumerate(res["workflow"])]
        L += ["", "## Method usage", "", "| Method | Stage | % of videos | Mentions | Typical position (0=start) |",
              "|---|---|---|---|---|"]
        L += [f"| {x['method']} | {x['stage']} | {x['videos_pct']} | {x['mentions']} | {x['typical_position']} |"
              for x in res["methods"]]
        L += ["", "## Methods used together most often", ""] + [f"- {p}" for p in res["pairs"]]
        L += ["", "## Evidence (short quotes)", ""]
        for x in res["methods"]:
            if x["evidence"]:
                L.append(f"**{x['method']}**")
                L += [f"- {e[:240]}" for e in x["evidence"]]
        p = self.s.root / "docs" / "ANALYSIS_METHODS.md"
        p.parent.mkdir(exist_ok=True)
        p.write_text("\n".join(L), encoding="utf-8")
        return str(p)
