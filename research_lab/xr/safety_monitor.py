"""IMMEDIATE SAFETY RESPONSE (research copy, cycle 2, 2026-12-09).

Every shadow run checks, before anything is evaluated:
  data      - current-year parquet files readable (footer), H1 bars clean (G1), M1 fresh while the market is open
  broker    - recent M1 prices finite/positive, no > 3 % one-minute jump, spread within 2 x max_spread
  account   - scenario state consistent: a hard DD latch seen once must still be there (never reset)
  risk      - RiskEngine limits equal to the approved values (1 % / 3 % / 6 % / 15 % / 4 losses / 1 position)
  execution - fills journal (none yet -> NO_EVIDENCE, not a block)
Any failure -> state BLOCKED: no NEW entries in either scenario while blocked (open trades keep their validated
exit management), the exact reasons are journalled (hash chain), an alert is written for the operator. When all
checks pass again the block ends automatically - EXCEPT a hard drawdown latch, which no code path can clear."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from xr.decision_gates import DecisionJournal, data_integrity_gate

APPROVED = {"risk_per_trade_pct": 1.0, "daily_loss_pct": 3.0, "weekly_loss_pct": 6.0, "max_drawdown_pct": 15.0,
            "max_consecutive_losses": 4, "max_open_positions": 1, "max_total_risk_pct": 1.0}


def market_open(now: pd.Timestamp) -> bool:
    """Conservative XAUUSD hours (UTC) for the staleness check: the broker's daily break is 21-22 UTC in summer and
    22-23 UTC in winter (server GMT+3/+2) and the Sunday open varies (22:00-23:30) -> those hours never count as open.
    Closed: Fri >= 20:00, Saturday, Sunday before 23:30, and 21:00-22:59 every day."""
    wd, h = now.weekday(), now.hour
    if wd == 5 or (wd == 4 and h >= 20) or (wd == 6 and (h < 23 or (h == 23 and now.minute < 30))):
        return False
    return h not in (21, 22)


def check_files(store_root: Path, year: int) -> list:
    bad = []
    for tf in ("M1", "H1", "H4"):
        d = store_root / tf / f"year={year}"
        for f in d.glob("*.parquet"):
            try:
                pq.ParquetFile(f).metadata
            except Exception as e:  # noqa: BLE001
                bad.append(f"data: {tf}/{f.name} unreadable ({type(e).__name__})")
    return bad


def check(store, store_root: Path, now, limits: dict, scenarios: dict | None, prev_state: dict | None,
          max_spread_usd: float = 0.80, m1_max_age_min: float = 30) -> dict:
    now = pd.Timestamp(now)
    reasons = check_files(Path(store_root), now.year)
    try:
        h1 = store.read("H1", now - pd.Timedelta(days=6), now)
        h1 = h1[h1.time + pd.Timedelta(hours=1) <= now]
        ok, r = data_integrity_gate(h1, now, 60, max_bar_age_min=10 ** 6 if not market_open(now) else 180)
        reasons += ["data: " + x for x in r]
        m1 = store.read("M1", now - pd.Timedelta(hours=6), now)
        if market_open(now) and market_open(now - pd.Timedelta(minutes=m1_max_age_min)):
            age = (now - m1.time.max()).total_seconds() / 60 if len(m1) else 10 ** 6
            if age > m1_max_age_min:
                reasons.append(f"data: last M1 bar {age:.0f} min old while the market is open")
        if len(m1):
            px = m1[["open", "high", "low", "close"]].to_numpy(dtype=float)
            if not np.isfinite(px).all() or (px <= 0).any():
                reasons.append("broker: non-finite or non-positive prices")
            jump = np.abs(np.diff(m1.close.to_numpy(dtype=float))) / m1.close.to_numpy(dtype=float)[:-1]
            if len(jump) and np.nanmax(jump) > 0.03:
                reasons.append(f"broker: {np.nanmax(jump):.1%} one-minute jump")
            if "spread" in m1 and (m1.spread.tail(60) / 100.0).median() > 2 * max_spread_usd:
                reasons.append("broker: median spread over the last hour > 2 x the risk limit")
    except Exception as e:  # noqa: BLE001  - an unreadable store is itself a data failure
        reasons.append(f"data: store read failed ({type(e).__name__}: {str(e)[:80]})")
    for k, v in APPROVED.items():
        cur = limits.get(k)
        if cur is None or float(cur) != float(v):
            reasons.append(f"risk: {k}={cur} differs from the approved {v}")
    latches = {}
    for name, sc in (scenarios or {}).items():
        if isinstance(sc, dict) and "dd_latch_utc" in sc:
            latches[name] = sc["dd_latch_utc"]
            if sc.get("balance", 1) <= 0:
                reasons.append(f"account: {name} balance <= 0")
    for name, lat in ((prev_state or {}).get("latches") or {}).items():
        if lat and not latches.get(name):
            reasons.append(f"account: {name} hard DD latch from {lat} is no longer present - kept latched, "
                           f"investigate (a latch is never reset)")
            latches[name] = lat
    return {"ts": str(now), "ok": not reasons, "reasons": reasons, "latches": latches,
            "execution": "NO_EVIDENCE (no fills)"}


class SafetyState:
    """Persists the current state + a hash-chained event journal + operator alerts. Block windows feed the scenarios."""

    def __init__(self, out_dir: Path):
        self.dir = Path(out_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.state_f = self.dir / "safety_state.json"
        self.journal = DecisionJournal(self.dir / "safety_events.jsonl")
        self.alerts = self.dir / "ALERTS.md"

    def load(self) -> dict:
        try:
            return json.loads(self.state_f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"blocked": False, "windows": [], "latches": {}}

    def update(self, res: dict) -> dict:
        st = self.load()
        st["latches"] = {**st.get("latches", {}), **{k: v for k, v in res["latches"].items() if v}}
        if not res["ok"] and not st.get("blocked"):
            st["blocked"] = True
            st["windows"].append({"start": res["ts"], "end": None, "reasons": res["reasons"]})
            self.journal.append({"event": "BLOCK_NEW_ENTRIES", **res})
            with open(self.alerts, "a", encoding="utf-8") as f:
                f.write(f"- {res['ts']} BLOCKED new entries: " + "; ".join(res["reasons"]) + "\n")
        elif res["ok"] and st.get("blocked"):
            st["blocked"] = False
            st["windows"][-1]["end"] = res["ts"]
            self.journal.append({"event": "RESUME", **res})
            with open(self.alerts, "a", encoding="utf-8") as f:
                f.write(f"- {res['ts']} RESUMED: all safety checks pass\n")
        elif not res["ok"]:
            st["windows"][-1]["reasons"] = sorted(set(st["windows"][-1]["reasons"]) | set(res["reasons"]))
        st["last"] = res
        tmp = self.state_f.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, indent=1), encoding="utf-8")
        tmp.replace(self.state_f)
        return st

    @staticmethod
    def blocked_at(state: dict, ts) -> bool:
        ts = str(pd.Timestamp(ts))
        for w in state.get("windows", []):
            if pd.Timestamp(w["start"]) <= pd.Timestamp(ts) and (w["end"] is None or pd.Timestamp(ts) < pd.Timestamp(w["end"])):
                return True
        return False
