"""AGENT 2 - Strategy extraction: transcript -> structured spec. Rule-based (always available); an optional local
LLM (Ollama) may add a draft summary, but only rules with evidence sentences enter the spec. Missing rules stay
missing (listed in `missing`), never assumed."""

import json
import re

from xr import local_ai
from xr.db import now

FIELDS = {
    "entry": r"\b(entry|enter|buy|sell|go long|go short|take (the )?trade)\b",
    "exit": r"\b(exit|close (the|your) trade|book|take profit|tp\b|target)\b",
    "stop_loss": r"\b(stop ?loss|sl\b|stop)\b",
    "take_profit": r"\b(take profit|tp\b|target)\b",
    "risk_reward": r"\b(\d+ ?: ?\d+|risk.?reward|rr\b|r:r)\b",
    "timeframe": r"\b(\d+ ?(minute|min|m|hour|h|hr)s?\b|daily|weekly|h1|h4|m1|m5|m15|m30)\b",
    "session": r"\b(asian|london|new york|ny|session|12:30|midnight|\d{1,2} ?(am|pm))\b",
    "trend": r"\b(trend|bias|direction|uptrend|downtrend|higher high|lower low)\b",
    "management": r"\b(break ?even|cost.to.cost|trail|partial|50 ?%|scale)\b",
    "confirmation": r"\b(confirm|confirmation|rejection|engulfing|close (above|below|inside)|sweep)\b",
}
INDICATORS = {"EMA": r"\bema\b", "SMA": r"\bsma\b", "RSI": r"\brsi\b", "MACD": r"\bmacd\b",
              "Bollinger": r"\bbollinger\b", "VWAP": r"\bvwap\b", "ATR": r"\batr\b", "Fibonacci/AOX": r"\b(fib|aox|ax)\b",
              "Standard deviation": r"standard deviation", "Order block": r"order ?block",
              "FVG": r"\b(fvg|fair value gap)\b", "Liquidity": r"\bliquidity\b", "CRT": r"\bcrt\b"}
FAMILY_MAP = [("order_block", r"order ?block"), ("fvg_retest", r"\bfvg|fair value"), ("liquidity_sweep", r"sweep|liquidity"),
              ("bos_choch", r"\b(bos|choch|mss|structure shift)"), ("rsi_reversion", r"\brsi\b"),
              ("macd_cross", r"\bmacd\b"), ("ema_pullback", r"\bema\b.*pullback|pullback.*\bema\b"),
              ("ema_cross", r"\bema\b.*cross|cross.*\bema\b"), ("bollinger_reversion", r"bollinger"),
              ("vwap_reversion", r"\bvwap\b"), ("london_breakout", r"london.*breakout"),
              ("ny_breakout", r"new york.*breakout"), ("asian_range_breakout", r"asian (range|session)"),
              ("sr_bounce", r"support|resistance|key level")]


def sentences(text: str) -> list:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) > 15]


def extract(text: str, use_ai: bool = True) -> dict:
    t = text.lower()
    sents = sentences(text)
    spec = {"indicators": [k for k, p in INDICATORS.items() if re.search(p, t)], "rules": {}, "missing": []}
    for field, pat in FIELDS.items():
        ev = [s for s in sents if re.search(pat, s.lower())][:5]
        if ev:
            spec["rules"][field] = {"evidence": ev, "status": "described (needs exact parameters)"}
        else:
            spec["missing"].append(field)
    nums = re.findall(r"-?\d+\.\d+", text)
    if nums:
        spec["numbers_mentioned"] = sorted(set(nums))[:30]
    spec["candidate_families"] = [f for f, p in FAMILY_MAP if re.search(p, t)][:5]
    spec["testable_now"] = bool(spec["candidate_families"]) and "stop_loss" not in spec["missing"] \
        and "entry" not in spec["missing"]
    if use_ai:
        draft = local_ai.ask("Summarise the trading rules (entry, stop, target, timeframe, session) in this "
                             "transcript as JSON. Use null for anything not stated.\n\n" + text[:6000])
        spec["ai_draft"] = draft if draft else "local AI not available (rule-based extraction only)"
    return spec


class ExtractionAgent:
    name = "extraction"

    def __init__(self, settings, db):
        self.s, self.db = settings, db

    def run(self, video_id: str, use_ai: bool = True) -> dict:
        tr = self.db.query("SELECT text FROM transcripts WHERE video_id=? ORDER BY id DESC LIMIT 1", (video_id,))
        if not tr:
            return {"video_id": video_id, "error": "no transcript"}
        spec = extract(tr[0]["text"], use_ai)
        name = f"video:{video_id}"
        fam = spec["candidate_families"][0] if spec["candidate_families"] else "unmapped"
        sid = self.db.query("SELECT id FROM strategies WHERE name=?", (name,))
        sid = sid[0]["id"] if sid else self.db.insert("strategies", name=name, family=fam, origin="video",
                                                       source_video_id=video_id, description=None, added_utc=now())
        ver = (self.db.query("SELECT MAX(version) v FROM strategy_versions WHERE strategy_id=?", (sid,))[0]["v"] or 0) + 1
        self.db.insert("strategy_versions", strategy_id=sid, version=ver, spec_json=spec,
                       missing_rules_json=spec["missing"], code_ref=None, added_utc=now())
        with self.db.tx() as c:
            c.execute("UPDATE videos SET status='extracted' WHERE video_id=?", (video_id,))
        self.db.log(self.name, f"{video_id}: families {spec['candidate_families']}, missing {spec['missing']}")
        return {"video_id": video_id, "strategy_id": sid, "version": ver, **{k: spec[k] for k in
                                                                            ("candidate_families", "missing",
                                                                             "testable_now")}}
