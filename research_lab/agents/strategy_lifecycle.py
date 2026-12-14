"""Controlled strategy lifecycle (NEXT phase, research copy, 2026-12-08).

    ACTIVE -> QUARANTINED -> COOLDOWN -> REVALIDATION -> APPROVED (-> ACTIVE)  or  REJECTED (permanent)

* QUARANTINED   the existing HealthAgent rules Q1-Q4 fire (realised trades since the last approval only).
* COOLDOWN      no trading for `cooldown_days` (simulation / decision time, not wall-clock).
* REVALIDATION  at the end of the cool-down and then every `recheck_days`. Evidence = the strategy's OWN fixed-param
                backtest trades that ENTERED after the quarantine and EXITED before `now` (as-of, chronological,
                never an older OOS period). Parameters are frozen: nothing is re-fitted, so the OOS guard is not
                touched. Every condition must hold:
                  n >= min_trades
                  mean R > 0 and one-sided p (t-test) x m <= alpha, m = number of revalidation tests run so far in
                    this database (Bonferroni over all attempts: trying again and again costs significance)
                  profit factor >= min_pf
                  chronological walk-forward: both halves of the evidence have mean R > 0
                  cost stress: mean R stays > 0 with `stress_usd` extra cost per trade (spread + slippage x2)
                  max drawdown (R) <= dd_mult x the as-of baseline drawdown (lab trades closed before quarantine)
                  the stored parameter-stability validation passed
                n < min_trades is "insufficient" (no attempt used); a failed test uses an attempt.
                After `max_attempts` failed tests, or `max_wait_days` without enough evidence -> REJECTED.
* APPROVED      written once, then ACTIVE; health is evaluated on trades closed after the approval only, so the old
                loss streak cannot re-quarantine it immediately and old good trades cannot protect it.
* Every transition is an append-only strategy_health row (sim time in stats_json) - restart-safe; a row is written
  only when the state or the reason changes (no duplicate rows)."""

import json
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from agents.health_agent import HealthAgent, _max_dd

BLOCKING = ("QUARANTINED", "COOLDOWN", "REVALIDATION", "REJECTED")
LIFE_DEFAULTS = {"cooldown_days": 90, "recheck_days": 90, "max_attempts": 3, "max_wait_days": 730, "min_trades": 30,
                 "alpha": 0.05, "min_pf": 1.2, "stress_usd": 0.40, "dd_mult": 1.5}


def _norm_sf(t):
    return 0.5 * math.erfc(t / math.sqrt(2))


class LifecycleHealth(HealthAgent):
    lifecycle = True

    def __init__(self, settings, db, lab_dir: Path, stable: dict = None, life: dict = None, **kw):
        super().__init__(settings, db, **kw)
        self.life = {**LIFE_DEFAULTS, **(life or {})}
        self.lab_dir, self.stable = Path(lab_dir), stable or {}
        self._lab, self._next = {}, {}

    # ------------------------------------------------------------ helpers
    def _row(self, name, state, reason, stats, now):
        self.db.insert("strategy_health", strategy=name, state=state, reason=reason,
                       stats_json={**stats, "sim_utc": str(now)},
                       added_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"))

    def _last(self, name):
        h = self.history(name)
        if not h:
            return None
        x = h[-1]
        x["stats"] = json.loads(x["stats_json"] or "{}")
        return x

    def blocked(self, name) -> bool:
        return self.state(name) in BLOCKING

    def approved_at(self, name):
        for x in reversed(self.history(name)):
            if x["state"] == "APPROVED":
                return pd.Timestamp(json.loads(x["stats_json"] or "{}").get("sim_utc"))
        return None

    def lab(self, name):
        if name not in self._lab:
            fam, tf = name.rsplit(" ", 1)
            f = self.lab_dir / f"trades_{fam}_{tf}.parquet"
            t = pd.read_parquet(f) if f.exists() else pd.DataFrame(columns=["entry_utc", "exit_utc", "r", "entry", "stop"])
            t["entry_utc"] = pd.to_datetime(t.entry_utc, utc=True)
            t["exit_utc"] = pd.to_datetime(t.exit_utc, utc=True)
            self._lab[name] = t.sort_values("exit_utc").reset_index(drop=True)
        return self._lab[name]

    def attempts_total(self) -> int:
        return self.db.query("SELECT COUNT(*) n FROM strategy_health WHERE state='REVALIDATION' "
                             "AND reason LIKE 'attempt %'")[0]["n"]

    # ------------------------------------------------------------ realised-trade health (ACTIVE / WATCH only)
    def update(self, name, r, baseline, cells=None, spec=None, validated_hash=None, times=None, now=None):
        cur = self.state(name)
        if cur in BLOCKING:
            return {"state": cur, "reasons": [], "stats": {}}
        r = np.asarray(r, dtype=float)
        since = self.approved_at(name)
        if since is not None and times is not None:
            keep = (pd.to_datetime(pd.Series([str(x) for x in times]), utc=True, format="mixed") > since).to_numpy()
            r = r[keep]
            cells = None if cells is None else np.asarray(cells)[keep]
        res = self.evaluate(r, baseline, cells, spec, validated_hash)
        last = self._last(name)
        reason = "; ".join(res["reasons"])
        if res["state"] == "QUARANTINED":
            q = pd.Timestamp(now)
            self._row(name, "QUARANTINED", reason, {**res["stats"], "q_time": str(q)}, now)
            until = q + pd.Timedelta(days=self.life["cooldown_days"])
            self._row(name, "COOLDOWN", f"cool-down until {until}", {"q_time": str(q), "until": str(until)}, now)
            self.db.log(self.name, f"{name}: QUARANTINED ({reason}) -> COOLDOWN until {until}", "WARNING")
            return {**res, "state": "COOLDOWN"}
        if last is None or last["state"] != res["state"] or (res["state"] != "ACTIVE" and last["reason"] != reason):
            if last is not None or res["state"] != "ACTIVE":
                self._row(name, res["state"], reason, res["stats"], now)
        return res

    # ------------------------------------------------------------ time-driven transitions
    def tick(self, now) -> dict:
        """Advance COOLDOWN / REVALIDATION for every strategy in a lifecycle state. Returns {name: new_state}."""
        now = pd.Timestamp(now)
        changed = {}
        names = [r["strategy"] for r in self.db.query("SELECT DISTINCT strategy FROM strategy_health")]
        for name in names:
            last = self._last(name)
            st, s = last["state"], last["stats"]
            if st == "COOLDOWN" and now >= pd.Timestamp(s["until"]):
                self._row(name, "REVALIDATION", "due", {"q_time": s["q_time"], "next": str(now), "attempts": 0}, now)
                changed[name] = self._revalidate(name, now)
            elif st == "REVALIDATION" and now >= max(pd.Timestamp(s["next"]), self._next.get(name, pd.Timestamp(s["next"]))):
                changed[name] = self._revalidate(name, now)
        return changed

    def evidence(self, name, q_time, now) -> dict:
        t = self.lab(name)
        q_time, now = pd.Timestamp(q_time), pd.Timestamp(now)
        post = t[(t.entry_utc >= q_time) & (t.exit_utc < now)]
        pre = t[t.exit_utc < q_time]
        r = post.r.to_numpy(dtype=float)
        out = {"n": int(len(r)), "window": [str(q_time), str(now)]}
        if len(r) < self.life["min_trades"]:
            out["result"] = "insufficient"
            return out
        m = self.attempts_total() + 1
        mean, sd = float(r.mean()), float(r.std(ddof=1)) if len(r) > 1 else 0.0
        tstat = mean / (sd / math.sqrt(len(r))) if sd > 0 else 0.0
        p = _norm_sf(tstat)
        gp, gl = r[r > 0].sum(), -r[r < 0].sum()
        pf = float(gp / gl) if gl > 0 else float("inf")
        h = len(r) // 2
        risk = (post.entry - post.stop).abs().to_numpy(dtype=float)
        stress = r - self.life["stress_usd"] / np.where(risk > 0, risk, np.nan)
        dd = _max_dd(r)
        base_dd = _max_dd(pre.r.to_numpy(dtype=float)) if len(pre) else None
        checks = {
            "mean_positive": mean > 0,
            "significant_after_multiple_testing": p * m <= self.life["alpha"],
            "profit_factor": pf >= self.life["min_pf"],
            "walk_forward_halves": bool(r[:h].mean() > 0 and r[h:].mean() > 0),
            "cost_stress": bool(np.nanmean(stress) > 0),
            "drawdown": base_dd is not None and dd <= self.life["dd_mult"] * base_dd,
            "parameter_stability": bool(self.stable.get(name, False)),
        }
        out.update({"mean_r": round(mean, 4), "t": round(tstat, 2), "p_one_sided": round(p, 5), "m_tests": m,
                    "pf": round(pf, 3) if math.isfinite(pf) else None, "halves": [round(float(r[:h].mean()), 4),
                    round(float(r[h:].mean()), 4)], "stress_mean_r": round(float(np.nanmean(stress)), 4),
                    "dd_r": round(dd, 2), "baseline_dd_r": None if base_dd is None else round(base_dd, 2),
                    "checks": checks, "result": "pass" if all(checks.values()) else "fail"})
        return out

    def _revalidate(self, name, now):
        last = self._last(name)
        s = last["stats"]
        q_time, attempts = s["q_time"], int(s.get("attempts", 0))
        ev = self.evidence(name, q_time, now)
        nxt = now + pd.Timedelta(days=self.life["recheck_days"])
        if ev["result"] == "pass":
            self._row(name, "REVALIDATION", f"attempt {attempts + 1}: pass", {**s, "evidence": ev}, now)
            self._row(name, "APPROVED", "re-validated on post-quarantine data", {"evidence": ev, "q_time": q_time}, now)
            self._row(name, "ACTIVE", "approved", {"approved": str(now)}, now)
            self.db.log(self.name, f"{name}: APPROVED after re-validation", "WARNING")
            return "ACTIVE"
        if ev["result"] == "insufficient":
            waited = (now - pd.Timestamp(q_time)).days - self.life["cooldown_days"]
            if waited > self.life["max_wait_days"]:
                self._row(name, "REJECTED", f"insufficient evidence after {waited} days", {"evidence": ev}, now)
                return "REJECTED"
            if last["reason"] != f"insufficient evidence (n={ev['n']})":
                self._row(name, "REVALIDATION", f"insufficient evidence (n={ev['n']})",
                          {"q_time": q_time, "next": str(nxt), "attempts": attempts, "evidence": ev}, now)
            self._next[name] = nxt                                  # same reason: no duplicate row (append-only
                                                                    # table); after a restart it simply re-checks
            return "REVALIDATION"
        attempts += 1
        failed = [k for k, v in ev["checks"].items() if not v]
        self._row(name, "REVALIDATION", f"attempt {attempts}: fail {failed}",
                  {"q_time": q_time, "next": str(nxt), "attempts": attempts, "evidence": ev}, now)
        if attempts >= self.life["max_attempts"]:
            self._row(name, "REJECTED", f"{attempts} failed re-validations", {"evidence": ev}, now)
            return "REJECTED"
        return "REVALIDATION"
