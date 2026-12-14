"""Give the agent everything already researched in the other projects (read-only):
  * the 8 YouTube transcripts saved in MyLwcProject/scripts/research/youtube/ (real video ids, no re-download);
  * every earlier strategy with its 12-year verdict and evidence path (origin 'prior:<project>'), so the decision
    agent knows them and does not re-test them blindly.
Idempotent: existing records are skipped.   python scripts/import_prior.py
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from agents.extraction_agent import ExtractionAgent  # noqa: E402
from agents.video_agent import VideoAgent  # noqa: E402
from xr import config  # noqa: E402
from xr.db import DB, now  # noqa: E402

OLD = Path.home() / "Downloads" / "MyLwc" / "MyLwcProject"
LAB = Path.home() / "Downloads" / "xau_strategy_lab"
YT = OLD / "scripts" / "research" / "youtube"

PRIOR = [
    ("prior:S3_SMC_production", "ict_smc", "MyLwcProject", "M15 BOS + FVG pullback in the H1 EMA50/200 trend, ADX>=20 "
     "filter, 0.01 lot, $30 stop cap, flat 20:45 UTC. LIVE PAPER since 2026-10.", "IN PRODUCTION (paper)",
     {"2024-01..2026-10": "+$348.44, 142 trades"}, "docs/RESUME_V7.md; data/research/s3_history_oos"),
    ("prior:S3_M5_shadow", "ict_smc", "MyLwcProject", "Same S3 setup, M5 entry.", "IN PRODUCTION (paper)",
     {"2024-01..2026-10": "+$721.93, 195 trades"}, "docs/RESUME_V7.md"),
    ("prior:ScalpA_shadow", "indicator", "MyLwcProject", "H1+H4 EMA20/50 bias, M30 RSI 45-70 / 30-55, M15 EMA20 "
     "zone touch, M1 breakout trigger, stop $2-5, ADX>=20.", "IN PRODUCTION (Telegram calls)",
     {"12y with H4+ADX": "+$206 ($500 -> $706, DD 70 %)", "12y without H4": "-$79"}, "docs/RESUME_V7.md 8p"),
    ("prior:AOX_video1", "aox_fibonacci", "MyLwcProject", "AOX (Fx.hardik) NY 00:00-00:30 std-dev zones + AOX entry "
     "-0.255, TP 1.47/2.56.", "REJECTED", {"12y": "2,532 trades, all 4 variants negative; 110 SL/TP pairs: 0 profitable"},
     "data/research/aox_video/"),
    ("prior:AOX_video2_sniper", "aox_fibonacci", "MyLwcProject", "AOX sniper entry (NFX): M1 sweep-and-close, SL "
     "beyond sweep, RR>=1:3, BE at 3R.", "REJECTED", {"12y": "1,656 trades, -$511 .. -$672; no session/volume/ATR "
     "bucket positive in all splits"}, "data/research/aox_video2/"),
    ("prior:AOX_logicwicks", "aox_fibonacci", "MyLwcProject", "AOX on any swing with trend, BE 1:2, 50 % at 1:4.",
     "REJECTED", {"12y": "3,231 trades, win 2-13 %, -$1,513"}, "data/research/aox_logicwicks/"),
    ("prior:CRT_159_mario", "ict_smc", "MyLwcProject", "CRT NY 01/05/09 H4 candles, sweep + close inside, M5 MSS + "
     "order block entry.", "REJECTED", {"12y": "8 versions all negative; best -$253 (PF 0.63-0.85)"},
     "data/research/crt_mario/"),
    ("prior:open_breakout", "session_breakout", "MyLwcProject", "Day open +/- $5 (or k x ATR) breakout, SL at the "
     "open, 1:2 target.", "REJECTED", {"$5": "-$1,867 .. -$3,966", "ATR k 0.1-0.75": "Train negative for every k"},
     "data/research/open_breakout_*"),
    ("prior:LAB_P3_channel_trend", "trend_following", "xau_strategy_lab", "LONG-only channel breakout H1(120)/H4(55)/"
     "D1(55), SL 2xATR20, exit close below 20-bar low, re-entry after SL. LIVE DEMO since 2026-10-20.",
     "PASSED OOS (live demo forward test)", {"OOS 2023-26": "n154 avgR +0.85 PF 2.55", "2016-2026": "$10k -> $96,931"},
     "xau_strategy_lab/PROGRESS.md"),
    ("prior:LAB_intraday_baselines", "mixed", "xau_strategy_lab", "S1 Asian breakout, S2 London sweep, S3 trend "
     "pullback, S4 RSI2 D1, S5 Donchian H4.", "REJECTED except S5 long side",
     {"avgR TRAIN": "S1 -0.094, S2 -0.318, S3 -0.154, S4 -0.020, S5 +0.152 (longs +0.32)"},
     "xau_strategy_lab/reports/baseline.md"),
]


def main():
    s = config.load()
    db = DB(s.path("database"))
    va, ex = VideoAgent(s, db), ExtractionAgent(s, db)
    vids = []
    for f in sorted(YT.glob("*.txt")):
        if f.stem.endswith("_timed"):
            continue
        head = dict(re.findall(r"^(title|channel|upload_date|duration_s): (.*)$", f.read_text(encoding="utf-8",
                                                                                              errors="replace"), re.M))
        r = va.add_file(f, head.get("title"), vid=f.stem,
                        meta={"uploader": head.get("channel"), "upload_date": head.get("upload_date")})
        vids.append(r)
        if not r.get("skipped"):
            vids[-1]["extract"] = ex.run(f.stem, use_ai=False)
    n = 0
    for name, fam, proj, desc, verdict, results, evidence in PRIOR:
        if db.query("SELECT 1 FROM strategies WHERE name=?", (name,)):
            continue
        sid = db.insert("strategies", name=name, family=fam, origin=f"prior:{proj}", source_video_id=None,
                        description=desc, added_utc=now())
        db.insert("strategy_versions", strategy_id=sid, version=1,
                  spec_json={"verdict": verdict, "results": results, "evidence": evidence, "project": proj},
                  missing_rules_json=[], code_ref=f"{proj}:{evidence}", added_utc=now())
        n += 1
    db.log("import_prior", f"videos {len(vids)}, prior strategies added {n}")
    print(json.dumps({"videos": vids, "prior_strategies_added": n}, indent=1, default=str)[:3000])


if __name__ == "__main__":
    main()
