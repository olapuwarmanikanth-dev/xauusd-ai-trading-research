"""Autonomous scheduler: a job queue in SQLite, one job at a time (8 GB RAM). Start / pause / resume / stop are
stored in the database (meta.scheduler_state) so any process (CLI, dashboard) can control it. After a restart,
jobs left 'running' are re-queued (attempts counted) - finished results are never touched.

Job kinds: video {url} | extract {video_id} | develop {strategy_version_id} | optimize {family, tf, trials}
| validate {family, tf, params} | report {kind} | research_cycle {families, tfs} (queues optimize+validate)."""

import json
from datetime import datetime, timezone
import time
import traceback

from agents.backtest_agent import BacktestAgent
from agents.decision_agent import DecisionAgent
from agents.development_agent import DevelopmentAgent
from agents.extraction_agent import ExtractionAgent
from agents.optimization_agent import OptimizationAgent
from agents.validation_agent import ValidationAgent
from agents.video_agent import VideoAgent
from xr import resources
from xr.db import now

STATES = ("running", "paused", "stopped")


class Scheduler:
    def __init__(self, settings, db):
        self.s, self.db = settings, db
        bt = BacktestAgent(settings, db)
        self.agents = {"video": VideoAgent(settings, db), "extract": ExtractionAgent(settings, db),
                       "develop": DevelopmentAgent(settings, db), "optimize": OptimizationAgent(settings, db, bt),
                       "validate": ValidationAgent(settings, db, bt), "decision": DecisionAgent(settings, db)}

    # ---- control
    def state(self) -> str:
        r = self.db.query("SELECT value FROM meta WHERE key='scheduler_state'")
        return r[0]["value"] if r else "stopped"

    def set_state(self, st: str) -> None:
        assert st in STATES
        with self.db.tx() as c:
            c.execute("INSERT INTO meta(key, value) VALUES ('scheduler_state', ?) "
                      "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (st,))
        self.db.log("scheduler", f"state -> {st}")

    def enqueue(self, kind: str, payload: dict, dedup: bool = True) -> int:
        p = json.dumps(payload, sort_keys=True, default=str)
        if dedup:
            old = self.db.query("SELECT id FROM jobs WHERE kind=? AND payload_json=? AND status IN "
                                "('queued','running','done')", (kind, p))
            if old:
                return old[0]["id"]
            # 2026-12-09 flood guard: the 4-hourly `analyze` was re-enqueued on every loop while a damaged data file
            # made it fail -> 54,287 failed jobs in 12 h. At most 3 failed copies of the same job; then stop.
            failed = self.db.query("SELECT id FROM jobs WHERE kind=? AND payload_json=? AND status='failed' "
                                   "ORDER BY id DESC LIMIT 3", (kind, p))
            if len(failed) >= 3:
                return failed[0]["id"]
            if kind == "optimize":                          # one study per family x timeframe, whatever the trials
                for j in self.db.query("SELECT id, payload_json FROM jobs WHERE kind='optimize' AND status IN "
                                       "('queued','running','done')"):
                    q = json.loads(j["payload_json"])
                    if q.get("family") == payload.get("family") and q.get("tf") == payload.get("tf"):
                        return j["id"]
        return self.db.insert("jobs", kind=kind, payload_json=p, status="queued", created_utc=now())

    worker = 0                                           # 0 = main scheduler, 1.. = temporary helpers
    HELPER_KINDS = ("optimize", "validate", "manage", "walkforward")      # CPU work only; network / reports stay on the main worker

    def lock_path(self, worker=None):
        w = self.worker if worker is None else worker
        return self.s.path("logs") / ("scheduler.lock" if w == 0 else f"scheduler_w{w}.lock")

    def worker_alive(self, worker) -> bool:
        import msvcrt
        path = self.lock_path(worker)
        if not path.exists():
            return False
        with open(path, "a+") as f:
            f.seek(0)
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                return True
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            return False

    def recover(self) -> int:
        """Re-queue running jobs of THIS worker and of workers that are no longer alive (never a live worker's)."""
        ws = [r["worker"] for r in self.db.query("SELECT DISTINCT worker FROM jobs WHERE status='running'")]
        dead = [w for w in ws if w == self.worker or not self.worker_alive(w)]
        if not dead:
            return 0
        with self.db.tx() as c:
            n = c.execute(f"UPDATE jobs SET status='queued' WHERE status='running' AND worker IN "
                          f"({','.join('?' * len(dead))})", dead).rowcount
        if n:
            self.db.log("scheduler", f"recovered {n} interrupted job(s)")
        return n

    # ---- work
    def _execute(self, kind: str, p: dict):
        a = self.agents
        if kind == "video":
            return a["video"].add_url(p["url"])
        if kind == "extract":
            return a["extract"].run(p["video_id"], p.get("use_ai", True))
        if kind == "develop":
            cfgs = a["develop"].build(p["strategy_version_id"])
            for c in cfgs:
                if c.get("status") == "ready":
                    self.enqueue("optimize", {"family": c["family"], "tf": c["tf"]})
            return cfgs
        if kind == "optimize":
            r = a["optimize"].optimize(p["family"], p["tf"], p.get("trials"))
            if r["best_params"]:
                self.enqueue("validate", {"family": p["family"], "tf": p["tf"], "params": r["best_params"]})
            return r
        if kind == "validate":
            r = a["validate"].validate(p["family"], p["params"], p["tf"])
            self.enqueue("manage", {"family": p["family"], "tf": p["tf"], "params": p["params"]})
            return {"passed": r["passed"], "checks": r["checks"]}
        if kind == "manage":                             # skill 11: breakeven / trailing / partials on the same entries
            from agents.manage_study import ManageStudy
            r = ManageStudy(self.s, self.db, a["optimize"].bt).run(p["family"], p["tf"], p["params"])
            return {"skipped": r.get("skipped"), "better": r.get("better_all_splits")}
        if kind == "walkforward":                        # Step 4: nested walk-forward, then ONE locked-OOS view
            from agents.walkforward_agent import WalkForwardAgent
            wf = WalkForwardAgent(self.s, self.db, a["optimize"])
            r = wf.run(p["family"], p["tf"], p.get("trials"))
            fin = wf.final_oos(p["family"], p["tf"], p.get("trials")) if p.get("final", True) else None
            return {k: r[k] for k in ("traded_years", "positive_years", "total_trades", "exp_r")} |                 {"final_oos": fin["locked_result"] if fin else None}
        if kind == "report":
            return a["decision"].report(p.get("kind", "daily"))
        if kind == "methods":
            from agents.method_agent import MethodAgent
            return {"videos": MethodAgent(self.s, self.db).learn()["videos"]}
        if kind == "analyze":                            # Agent 9: refresh bars READ-ONLY, then analyse the market
            from agents.analyst_agent import AnalystAgent
            from xr.data import mt5_feed
            try:
                upd = mt5_feed.update(self.agents["optimize"].bt.store, ["M1", "M15", "H1", "H4", "D1"])
            except Exception as e:  # noqa: BLE001 - MT5 closed / not installed: analyse the bars we have
                upd = {"error": f"{type(e).__name__}"}
            r = AnalystAgent(self.s, self.db, self.agents["optimize"].bt).analyze()
            return {"data": upd, "report": r["path"], "setups": len(r["setups"])}
        if kind == "research_cycle":
            for fam in p["families"]:
                for tf in p["tfs"]:
                    self.enqueue("optimize", {"family": fam, "tf": tf, "trials": p.get("trials")})
            return {"queued": len(p["families"]) * len(p["tfs"])}
        raise ValueError(f"unknown job kind {kind}")

    def step(self) -> dict:
        """Run the oldest queued job. Returns its result summary or {} when idle."""
        only = "" if self.worker == 0 else f"AND kind IN ({','.join(repr(k) for k in self.HELPER_KINDS)}) "
        job = self.db.query("SELECT * FROM jobs WHERE status='queued' " + only + "AND attempts < ? AND NOT (COALESCE(error, '') LIKE "
                            "'waiting for internet%' AND finished_utc > strftime('%Y-%m-%dT%H:%M:%S', 'now', "
                            "'-2 hours')) ORDER BY (error LIKE 'waiting for internet%'), (kind != 'analyze'), (kind != 'validate'), (kind NOT IN ('video','extract','develop','methods','manage')), id LIMIT 1",
                            (self.s["scheduler"]["max_attempts"],))      # offline / blocked: retry every 2 h, last
        if not job:
            return {}
        need = self.s["resources"]["min_free_ram_mb"] + (300 if self.worker else 0)   # helpers back off first
        if not resources.enough_memory(need):
            if self.worker == 0:
                self.db.log("scheduler", "low free RAM - job postponed", "WARN")
            time.sleep(self.s["scheduler"]["poll_seconds"] if self.worker else 0)
            return {"postponed": job[0]["id"]}
        j = job[0]
        with self.db.tx() as c:                          # atomic claim: two workers never run the same job
            got = c.execute("UPDATE jobs SET status='running', attempts=attempts+1, started_utc=?, worker=? "
                            "WHERE id=? AND status='queued'", (now(), self.worker, j["id"])).rowcount
        if not got:
            return {"raced": j["id"]}
        try:
            res = self._execute(j["kind"], json.loads(j["payload_json"]))
            if j["kind"] == "video" and isinstance(res, dict) and res.get("words"):    # new transcript -> relearn
                self.enqueue("methods", {"slot": datetime.now(timezone.utc).strftime("%Y-%m-%d %H")})
            with self.db.tx() as c:
                c.execute("UPDATE jobs SET status='done', finished_utc=?, error=NULL WHERE id=?", (now(), j["id"]))
            return {"job": j["id"], "kind": j["kind"], "result": res}
        except ConnectionError as e:                     # internet down: not the job's fault -> retry later
            with self.db.tx() as c:
                c.execute("UPDATE jobs SET status='queued', attempts=attempts-1, error=?, finished_utc=? WHERE id=?",
                          (f"waiting for internet: {e}", now(), j["id"]))
            self.db.log("scheduler", f"job {j['id']} waits for internet", "WARN")
            time.sleep(self.s["scheduler"]["poll_seconds"])
            return {"job": j["id"], "waiting": "internet"}
        except Exception as e:  # noqa: BLE001
            with self.db.tx() as c:
                c.execute("UPDATE jobs SET status=?, error=?, finished_utc=? WHERE id=?",
                          ("failed" if j["attempts"] + 1 >= self.s["scheduler"]["max_attempts"] else "queued",
                           f"{type(e).__name__}: {e}\n{traceback.format_exc()[-800:]}", now(), j["id"]))
            self.db.log("scheduler", f"job {j['id']} {j['kind']} error: {type(e).__name__}: {e}", "ERROR")
            return {"job": j["id"], "error": str(e)}

    def _research_since_report(self) -> bool:
        last = self.db.query("SELECT MAX(id) m FROM jobs WHERE kind='report' AND status='done'")[0]["m"] or 0
        return bool(self.db.query("SELECT 1 FROM jobs WHERE id > ? AND status='done' AND kind IN "
                                  "('optimize','validate','extract','develop') LIMIT 1", (last,)))

    def _lock(self):
        """Single instance: an exclusive lock on logs/scheduler.lock (released when the process ends)."""
        import msvcrt
        path = self.lock_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lockf = open(path, "a+")
        self._lockf.seek(0)                              # same byte the doctor probes
        try:
            msvcrt.locking(self._lockf.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            return False

    def loop(self, max_jobs: int = None, until_empty: bool = False) -> int:
        """Main loop: honours pause / stop between jobs; returns the number of jobs executed.
        until_empty (helpers): exit as soon as no eligible job is left - the helper removes itself."""
        if max_jobs is None and not self._lock():
            self.db.log("scheduler", "another scheduler is already running - exiting", "WARN")
            return 0
        self.recover()
        if max_jobs is None and self.worker == 0:            # the doctor compares this with the code's mtime
            with self.db.tx() as c:
                c.execute("INSERT INTO meta(key, value) VALUES ('scheduler_started_utc', ?) ON CONFLICT(key) DO "
                          "UPDATE SET value=excluded.value", (now(),))
        if self.state() == "stopped" and self.worker == 0:
            self.set_state("running")
        done = 0
        while True:
            st = self.state()
            if st == "stopped" or (max_jobs is not None and done >= max_jobs):
                return done
            if self.worker and self.db.query("SELECT value FROM meta WHERE key='helpers'") in ([], [{"value": "0"}]):
                return done                                       # helpers switched off
            if st == "paused":
                time.sleep(self.s["scheduler"]["poll_seconds"])
                continue
            if max_jobs is None and self.worker == 0:              # every 4 h on weekdays: market analysis
                nw = datetime.now(timezone.utc)
                if nw.weekday() < 5:
                    self.enqueue("analyze", {"slot": f"{nw:%Y-%m-%d} {nw.hour // 4 * 4:02d}"})
            r = self.step()
            if not r and until_empty:
                self.db.log("scheduler", f"helper {self.worker}: no CPU work left - exiting")
                return done
            if r.get("raced"):
                continue
            if not r and self.worker == 0 and self._research_since_report():            # queue drained: write the research report
                self.enqueue("report", {"kind": "daily", "after": now()}, dedup=False)
                continue
            if not r:
                if max_jobs is not None:
                    return done
                time.sleep(self.s["scheduler"]["poll_seconds"])
                continue
            done += "job" in r
