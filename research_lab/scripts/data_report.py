"""reports/data_quality.md from the latest import of every timeframe (no data is read again)."""

import json

from xr.config import Settings
from xr.db import DB


def write_report(s: Settings, db: DB) -> str:
    lines = ["# Data quality (latest import per timeframe, all times UTC)", ""]
    for tf in s["data"]["timeframes"]:
        r = db.query("SELECT * FROM datasets WHERE timeframe=? ORDER BY id DESC LIMIT 1", (tf,))
        if not r:
            lines += [f"## {tf}: NOT IMPORTED", ""]
            continue
        r = r[0]
        q = json.loads(r["quality_json"])
        lines += [f"## {tf}", f"- source: {r['source']} (clock {r['broker_clock']}, sha256 {r['sha256'][:12]}...)",
                  f"- {q.get('rows')} rows, {q.get('first_utc')} -> {q.get('last_utc')}",
                  f"- duplicates dropped {q.get('duplicates_dropped_at_import')}, unsorted {q.get('unsorted')}, "
                  f"bad OHLC {q.get('bad_ohlc')}, intraday gaps {q.get('intraday_gaps')} "
                  f"(missing bars {q.get('missing_bars_in_gaps')}), zero-spread bars {q.get('zero_spread_bars')}",
                  f"- thin days (<40 % of bars): {q.get('thin_days')}"]
        if q.get("rows_per_year"):
            lines.append("- rows per year: " + ", ".join(f"{y}: {n}" for y, n in q["rows_per_year"].items()))
        if q.get("thin_days_per_year"):
            lines.append("- thin days per year: " + ", ".join(f"{y}: {n}" for y, n in q["thin_days_per_year"].items()
                                                              if n))
        lines.append("")
    path = s.path("reports") / "data_quality.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    db.insert("reports", kind="data_quality", path=str(path), summary=f"{len(s['data']['timeframes'])} timeframes",
              added_utc=__import__("xr.db", fromlist=["now"]).now())
    return str(path)
