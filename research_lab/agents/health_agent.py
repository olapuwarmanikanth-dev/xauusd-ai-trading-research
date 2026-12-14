"""Agent 17 - strategy health, decay detection and quarantine (Step 10, 2026-12-07).

Input per strategy: its REALISED trades (paper / demo journal or a forward test) as R multiples with a regime cell,
plus the backtest baseline (expectancy R, std R, max drawdown R) recorded when it was validated.
States (append-only history in strategy_health, nothing is ever deleted):
  ACTIVE        normal
  WATCH         early warning - keeps trading only in PAPER, reported to the operator
  QUARANTINED   no new trades in any mode until re-validated
Rules (deterministic; small samples never trigger decay except hard safety limits):
  Q1 drawdown      realised max DD (R) > dd_mult x backtest max DD                       -> QUARANTINED
  Q2 loss streak   consecutive losses >= max_streak                                      -> QUARANTINED
  Q3 decay         last `window` trades: mean R < 0 and t-stat <= -t_quarantine           -> QUARANTINED
  Q4 drift         spec hash differs from the version that was validated                 -> QUARANTINED
  W1 underperform  last `window` mean R below baseline by >= t_watch standard errors      -> WATCH
  cells            regime cell with >= min_cell trades, mean R < 0 and t <= -t_watch      -> cell disabled
Reactivation: only through reactivate(name, evidence) with a passing re-validation on data AFTER the quarantine
(evidence["passed"] true and evidence["data_end"] later than the quarantine time); otherwise refused."""

import hashlib
import json
from datetime import datetime, timezone

import numpy as np

DEFAULTS = {"window": 30, "min_trades": 20, "dd_mult": 1.5, "max_streak": 8, "t_quarantine": 2.0, "t_watch": 2.0,
            "min_cell": 15}


def spec_hash(spec: dict) -> str:
    return hashlib.sha256(json.dumps(spec, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _max_dd(r: np.ndarray) -> float:
    eq = np.r_[0.0, np.cumsum(r)]
    return float((np.maximum.accumulate(eq) - eq).max())


def _streak(r: np.ndarray) -> int:
    n = 0
    for x in r[::-1]:
        if x < 0:
            n += 1
        else:
            break
    return n


def _t(r: np.ndarray, mu0: float = 0.0) -> float:
    if len(r) < 2 or r.std(ddof=1) == 0:
        return 0.0
    return float((r.mean() - mu0) / (r.std(ddof=1) / np.sqrt(len(r))))


class HealthAgent:
    name = "health_agent"

    def __init__(self, settings, db):
        self.s, self.db = settings, db
        self.cfg = {**DEFAULTS, **(settings.raw.get("health") or {})}

    # ------------------------------------------------------------ evaluation (pure)
    def evaluate(self, r, baseline: dict, cells=None, spec: dict = None, validated_hash: str = None) -> dict:
        r = np.asarray(r, dtype=float)
        c = self.cfg
        reasons, state = [], "ACTIVE"
        stats = {"trades": int(len(r)), "mean_r": round(float(r.mean()), 4) if len(r) else None,
                 "max_dd_r": round(_max_dd(r), 2) if len(r) else 0.0, "loss_streak": _streak(r)}
        if spec is not None and validated_hash and spec_hash(spec) != validated_hash:
            reasons.append("Q4 parameter drift: spec differs from the validated version")
        bdd = baseline.get("max_dd_r")
        if bdd and len(r) and stats["max_dd_r"] > c["dd_mult"] * bdd:
            reasons.append(f"Q1 drawdown {stats['max_dd_r']} R > {c['dd_mult']} x backtest {bdd} R")
        if stats["loss_streak"] >= c["max_streak"]:
            reasons.append(f"Q2 {stats['loss_streak']} consecutive losses")
        w = r[-c["window"]:]
        if len(r) >= c["min_trades"]:
            t0 = _t(w)
            stats["window_t"] = round(t0, 2)
            if w.mean() < 0 and t0 <= -c["t_quarantine"]:
                reasons.append(f"Q3 decay: last {len(w)} trades mean {w.mean():.3f} R, t {t0:.2f}")
        if reasons:
            state = "QUARANTINED"
        elif len(r) >= c["min_trades"] and baseline.get("exp_r") is not None:
            tb = _t(w, baseline["exp_r"])
            stats["vs_baseline_t"] = round(tb, 2)
            if tb <= -c["t_watch"]:
                state = "WATCH"
                reasons.append(f"W1 last {len(w)} trades {w.mean():.3f} R vs backtest {baseline['exp_r']:.3f} R (t {tb:.2f})")
        disabled = []
        if cells is not None:
            cells = np.asarray(cells)
            for cell in sorted(set(cells.tolist())):
                x = r[cells == cell]
                if len(x) >= c["min_cell"] and x.mean() < 0 and _t(x) <= -c["t_watch"]:
                    disabled.append(cell)
        stats["disabled_cells"] = disabled
        return {"state": state, "reasons": reasons, "stats": stats}

    # ------------------------------------------------------------ persistence (append-only)
    def history(self, name: str) -> list:
        return [dict(x) for x in self.db.query(
            "SELECT state, reason, stats_json, added_utc FROM strategy_health WHERE strategy = ? ORDER BY id", (name,))]

    def blocked(self, name: str) -> bool:
        """True when the strategy may not open new trades (QUARANTINED in the base agent)."""
        return self.state(name) == "QUARANTINED"

    def state(self, name: str) -> str:
        h = self.history(name)
        return h[-1]["state"] if h else "ACTIVE"

    def disabled_cells(self, name: str) -> list:
        h = self.history(name)
        return json.loads(h[-1]["stats_json"] or "{}").get("disabled_cells", []) if h else []

    def update(self, name: str, r, baseline: dict, cells=None, spec=None, validated_hash=None) -> dict:
        """Evaluate and record. Once QUARANTINED, only reactivate() can lift it (good trades alone never do)."""
        res = self.evaluate(r, baseline, cells, spec, validated_hash)
        if self.state(name) == "QUARANTINED" and res["state"] != "QUARANTINED":
            res = {**res, "state": "QUARANTINED", "reasons": ["still quarantined: re-validation required"]}
        last = self.history(name)
        reason = "; ".join(res["reasons"])
        # NEXT phase 2026-12-08: write a row only when the state or the reason changes (was: every check while not
        # ACTIVE -> 3,849 identical QUARANTINED rows in the $500 replay)
        if not last or last[-1]["state"] != res["state"] or (res["state"] != "ACTIVE" and last[-1]["reason"] != reason):
            self.db.insert("strategy_health", strategy=name, state=res["state"], reason="; ".join(res["reasons"]),
                           stats_json=res["stats"], added_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"))
            if res["state"] != "ACTIVE":
                self.db.log(self.name, f"{name}: {res['state']} - {'; '.join(res['reasons'])}", "WARNING")
        return res

    def reactivate(self, name: str, evidence: dict) -> bool:
        h = self.history(name)
        if not h or h[-1]["state"] != "QUARANTINED":
            return True
        q_time = h[-1]["added_utc"]
        ok = bool(evidence.get("passed")) and str(evidence.get("data_end", "")) > q_time
        self.db.insert("strategy_health", strategy=name, state="ACTIVE" if ok else "QUARANTINED",
                       reason=("re-validated on post-quarantine data" if ok else
                               "reactivation refused: no passing re-validation on data after the quarantine"),
                       stats_json={"evidence": evidence}, added_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        return ok

    def rollback_target(self, family: str, tf: str):
        """Newest parameter set of this strategy that PASSED the proof gates (None = nothing to roll back to)."""
        rows = self.db.query("SELECT params_json, added_utc FROM edge_proofs WHERE family = ? AND tf = ? AND passed = 1 "
                             "ORDER BY id DESC LIMIT 1", (family, tf))
        return {"params": json.loads(rows[0]["params_json"]), "proved_utc": rows[0]["added_utc"]} if rows else None
