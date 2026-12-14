"""Read-only check that the NEXT phase did not modify production: sha256 of every production file vs the manifest of
the backup taken before the phase (backups/full_20261208_030859/MANIFEST.json), plus research DB counts and xr-paper-7.
Files the running production system itself updates (market data appended by the MT5 feed, the paper trader's DB,
logs, control files) are listed separately - they are expected to change and are not written by this phase.

Usage: python scripts/next_production_integrity.py OUT_JSON"""

import hashlib
import json
import sqlite3
import sys
from pathlib import Path

PROD = Path("<HOME>/XAUUSD_AI_RESEARCH")
BK = PROD / "backups" / "full_20261208_030859"
EXPECTED_TO_CHANGE = ("data/historical/", "data/context/", "data/raw/", "control/", "PROGRESS.md",
                      "docs/TRADING_SKILLS.md", "knowledge/skills.json")   # written by the production scheduler (agents/skills.py)


def main(out):
    man = json.loads((BK / "MANIFEST.json").read_text())["files"]
    same, changed, missing, expected = 0, [], [], []
    for rel, h in man.items():
        if rel == "research.sqlite3":
            continue
        f = PROD / rel
        if not f.exists():
            missing.append(rel)
            continue
        if hashlib.sha256(f.read_bytes()).hexdigest() == h:
            same += 1
        elif rel.startswith(EXPECTED_TO_CHANGE):
            expected.append(rel)
        else:
            changed.append(rel)
    db = sqlite3.connect(f"file:{PROD / 'database/research.sqlite3'}?mode=ro", uri=True)
    counts = {k: db.execute(f"SELECT COUNT(*) FROM {k}").fetchone()[0]
              for k in ("backtest_runs", "trades", "validations", "edge_proofs", "walkforward_runs", "orders")}
    p7 = db.execute("SELECT client_id, side, lots, entry, stop, target, status FROM orders WHERE client_id='xr-paper-7'").fetchone()
    settings = (PROD / "config/settings.toml").read_text(encoding="utf-8")
    res = {"manifest_files": len(man) - 1, "identical": same, "changed_unexpected": changed, "missing": missing,
           "changed_by_running_production (expected)": expected, "research_db_counts": counts, "xr_paper_7": p7,
           "LIVE_TRADING_false": "LIVE_TRADING = false" in settings,
           "demo_orders_enabled_false": "demo_orders_enabled = false" in settings}
    Path(out).write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    return res


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1]), indent=1, default=str)[:3000])
