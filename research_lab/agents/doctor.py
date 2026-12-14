"""AGENT 11 - Doctor (self-healing). Run every 30 min by Task Scheduler (`pythonw main.py doctor --fix`).

Operational problems are FIXED automatically; code bugs are ISOLATED (the job is parked, the queue keeps going) and
written to reports/health/bugs.md so they can be fixed in code - a program cannot honestly rewrite its own logic.

Checks (each one logs what it saw and what it did):
  1 scheduler alive       - lock file free => no scheduler => restart it (unless the operator PAUSED it)
  2 stuck job             - a running job with no research progress for `stuck_hours` or older than `max_job_hours`
                            => kill the scheduler, the job is re-queued (attempt counted, so a job that always hangs
                            ends as failed after max_attempts), scheduler restarted
  3 failed jobs           - transient errors (db locked, memory, disk / OS, timeouts, network) => re-queued, at most
                            2 heals per job; everything else => listed as a bug, job stays failed (skipped)
  4 database              - PRAGMA quick_check; corrupt => restore the newest backup that passes the check
                            (the bad file is kept); daily online backup, keep the newest 7
  5 disk                  - below min_free_gb => remove APP-OWNED temp files only (tmp/, rotated logs, raw htm), logged
  6 logs                  - logs/*.log larger than 20 MB rotated (one .old kept)
  7 market data           - weekday and the newest H1 bar is older than 6 h => an `analyze` job (MT5 update) queued
  8 self-test             - once a day `pytest -q tests`; a failure is reported as a bug
Writes reports/health/health_latest.md and an agent_logs row per action."""

import json
import msvcrt
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from xr import resources
from xr.db import DB, now

TRANSIENT = re.compile(r"database is locked|MemoryError|disk I/O|OSError|PermissionError|Timeout|timed out|"
                       r"ConnectionError|URLError|BrokenPipe|WinError", re.I)
DEFAULTS = {"stuck_hours": 3.0, "max_job_hours": 12.0, "min_free_gb": 10.0, "keep_backups": 7, "max_heals": 2,
            "log_mb": 20}
NO_WINDOW = 0x08000000


def _utc(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


class Doctor:
    name = "doctor"

    def __init__(self, settings, db: DB, fix: bool = True):
        self.s, self.db, self.fix = settings, db, fix
        self.cfg = {**DEFAULTS, **(settings.raw.get("doctor") or {})}
        self.notes, self.bugs = [], []

    # ---------------------------------------------------------------- helpers
    def _note(self, check, msg, action=None):
        self.notes.append({"check": check, "status": msg, "action": action or "-"})
        if action:
            self.db.log(self.name, f"{check}: {msg} -> {action}", "WARN")

    def _scheduler_pids(self, worker=None) -> list:
        """PIDs of scheduler processes; worker 0 = main (no --worker), n = that helper, None = all."""
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | Where-Object "
                              "{ $_.CommandLine -match 'main\\.py\\s+scheduler\\s+run' } | ForEach-Object "
                              "{ \"$($_.ProcessId)|$($_.CommandLine)\" }"],
                             capture_output=True, text=True, creationflags=NO_WINDOW, timeout=60)
        pids = []
        for line in out.stdout.splitlines():
            pid, _, cmd = line.partition("|")
            if not pid.strip().isdigit():
                continue
            m = re.search(r"--worker\s+(\d+)", cmd)
            w = int(m.group(1)) if m else 0
            if worker is None or w == worker:
                pids.append(int(pid))
        return pids

    def start_helper(self, n: int):
        exe = Path(sys.executable)
        pyw = exe.with_name("pythonw.exe") if exe.name.lower() == "python.exe" else exe
        subprocess.Popen([str(pyw), "main.py", "scheduler", "run", "--worker", str(n), "--until-empty"],
                         cwd=str(self.s.root), creationflags=0x00000008 | 0x00000200 | 0x00004000, close_fds=True)

    def ensure_helpers(self) -> list:
        """Temporary helpers (operator 2026-12-06): keep `meta.helpers` workers alive while CPU work is queued;
        switch them off (meta helpers=0) once it is all done - they also exit by themselves (--until-empty)."""
        from agents.scheduler import Scheduler
        r = self.db.query("SELECT value FROM meta WHERE key='helpers'")
        k = int(r[0]["value"]) if r else 0
        if k <= 0:
            return []
        kinds = ",".join(repr(x) for x in Scheduler.HELPER_KINDS)
        left = self.db.query(f"SELECT COUNT(*) n FROM jobs WHERE status IN ('queued','running') AND kind IN ({kinds}) "
                             "AND (status='running' OR attempts < ?)", (self.s["scheduler"]["max_attempts"],))[0]["n"]
        if not left:
            with self.db.tx() as c:
                c.execute("UPDATE meta SET value='0' WHERE key='helpers'")
            self.db.log(self.name, "CPU work finished - helpers removed", "WARN")
            return ["removed"]
        sch = Scheduler(self.s, self.db)
        started = []
        if self._state() != "running":
            return started
        for n in range(1, k + 1):
            if not sch.worker_alive(n):
                self.start_helper(n)
                started.append(n)
        return started

    def check_helpers(self):
        r = self.db.query("SELECT value FROM meta WHERE key='helpers'")
        k = int(r[0]["value"]) if r else 0
        if k <= 0:
            return self._note("helpers", "none (single worker)")
        s = self.ensure_helpers() if self.fix else []
        if s == ["removed"]:
            return self._note("helpers", "CPU work done", "helpers removed")
        self._note("helpers", f"{k} helper(s) requested", f"started helper(s) {s}" if s else None)

    def scheduler_alive(self) -> bool:
        path = self.s.path("logs") / "scheduler.lock"
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a+") as f:
            f.seek(0)
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                return True                      # someone holds the lock -> a scheduler is running
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            return False

    def start_scheduler(self):
        exe = Path(sys.executable)
        pyw = exe.with_name("pythonw.exe") if exe.name.lower() == "python.exe" else exe
        subprocess.Popen([str(pyw), "main.py", "scheduler", "run"], cwd=str(self.s.root),
                         creationflags=0x00000008 | 0x00000200 | 0x00004000, close_fds=True)   # DETACHED | NEW_PROCESS_GROUP

    def _state(self):
        r = self.db.query("SELECT value FROM meta WHERE key='scheduler_state'")
        return r[0]["value"] if r else "stopped"

    def _set_state(self, st):
        with self.db.tx() as c:
            c.execute("INSERT INTO meta(key, value) VALUES ('scheduler_state', ?) ON CONFLICT(key) DO UPDATE SET "
                      "value=excluded.value", (st,))

    # ---------------------------------------------------------------- checks
    def check_scheduler(self):
        alive, st = self.scheduler_alive(), self._state()
        if alive:
            return self._note("scheduler", f"running (state {st})")
        if st == "paused":
            return self._note("scheduler", "not running, operator PAUSED it - left alone")
        if self.fix:
            self._set_state("running")
            self.start_scheduler()
            return self._note("scheduler", "was not running", "restarted")
        self._note("scheduler", "NOT running")

    def check_code_reload(self):
        """New code on disk than the running scheduler loaded -> graceful stop after the current job; the next
        doctor run (scheduler not alive, state 'stopped') starts it again with the new code."""
        if not self.scheduler_alive():
            return self._note("code reload", "scheduler not running")
        r = self.db.query("SELECT value FROM meta WHERE key='scheduler_started_utc'")
        started = _utc(r[0]["value"]).timestamp() if r else 0
        code = max(f.stat().st_mtime for d in ("agents", "strategies", "xr") for f in (self.s.root / d).rglob("*.py"))
        if code <= started:
            return self._note("code reload", "scheduler runs the newest code")
        if self._state() == "running" and self.fix:
            self._set_state("stopped")
            return self._note("code reload", "code changed after the scheduler started",
                              "graceful stop after the current job; restart on the next check")
        self._note("code reload", f"code changed, scheduler state {self._state()} - waiting")

    def check_stuck(self):
        jobs = self.db.query("SELECT id, kind, payload_json, started_utc, worker FROM jobs WHERE status='running'")
        if not jobs:
            return self._note("stuck job", "no job running")
        for j in jobs:
            self._stuck_one(j)

    def _stuck_one(self, j):
        nowu = datetime.now(timezone.utc)
        started = _utc(j["started_utc"])
        prog = [_utc(r["t"]) for r in self.db.query(
            "SELECT MAX(started_utc) t FROM backtest_runs UNION ALL SELECT MAX(ts_utc) FROM agent_logs "
            "WHERE agent NOT IN ('doctor')") if r["t"]]
        last = max([started] + prog)
        idle_h, age_h = (nowu - last).total_seconds() / 3600, (nowu - started).total_seconds() / 3600
        msg = f"job {j['id']} {j['kind']} (worker {j['worker']}) running {age_h:.1f} h, last progress {idle_h:.1f} h ago"
        if idle_h < self.cfg["stuck_hours"] and age_h < self.cfg["max_job_hours"]:
            return self._note("stuck job", msg)
        if not self.fix:
            return self._note("stuck job", msg + " - STUCK")
        for pid in self._scheduler_pids(j["worker"]):          # only the worker that owns the stuck job
            subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, creationflags=NO_WINDOW)
        time.sleep(3)
        with self.db.tx() as c:
            c.execute("UPDATE jobs SET status=CASE WHEN attempts >= ? THEN 'failed' ELSE 'queued' END, error=? "
                      "WHERE id=?", (self.s["scheduler"]["max_attempts"], f"doctor: stuck ({msg})", j["id"]))
        if j["worker"] == 0:
            self._set_state("running")
            self.start_scheduler()
        else:
            self.ensure_helpers()
        self._note("stuck job", msg + " - STUCK", "scheduler killed, job re-queued / parked, scheduler restarted")

    def check_failed(self):
        rows = self.db.query("SELECT id, kind, payload_json, error FROM jobs WHERE status='failed' ORDER BY id")
        healed = 0
        for r in rows:
            key = f"heal_{r['id']}"
            n = int((self.db.query("SELECT value FROM meta WHERE key=?", (key,)) or [{"value": 0}])[0]["value"])
            if TRANSIENT.search(r["error"] or "") and n < self.cfg["max_heals"] and self.fix:
                with self.db.tx() as c:
                    c.execute("UPDATE jobs SET status='queued', attempts=0 WHERE id=?", (r["id"],))
                    c.execute("INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET "
                              "value=excluded.value", (key, str(n + 1)))
                healed += 1
            else:
                first = (r["error"] or "").strip().splitlines()[0][:220] if r["error"] else "no error text"
                self.bugs.append({"job": r["id"], "kind": r["kind"], "payload": r["payload_json"], "error": first})
        self._note("failed jobs", f"{len(rows)} failed, {len(self.bugs)} need a code fix",
                   f"re-queued {healed} transient failure(s)" if healed else None)

    def check_db(self):
        dbp = self.s.path("database")
        ok = self.db.query("PRAGMA quick_check")[0]
        ok = list(ok.values())[0] == "ok"
        bdir = dbp.parent / "backups"
        backups = sorted(bdir.glob("research_*.sqlite3"))
        if not ok:
            if not self.fix:
                return self._note("database", "CORRUPT")
            for b in reversed(backups):
                with closing(sqlite3.connect(b)) as c:
                    if c.execute("PRAGMA quick_check").fetchone()[0] == "ok":
                        for pid in self._scheduler_pids():
                            subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True,
                                           creationflags=NO_WINDOW)
                        self.db.close()
                        DB.restore(b, dbp)
                        self.db = DB(dbp)
                        return self._note("database", "CORRUPT", f"restored {b.name} (bad file kept), scheduler "
                                                                  "will be restarted by the next check")
            return self._note("database", "CORRUPT and no good backup", None) or self.bugs.append(
                {"job": "-", "kind": "database", "payload": str(dbp), "error": "corrupt, no good backup"})
        newest = backups[-1].stat().st_mtime if backups else 0
        act = None
        if self.fix and time.time() - newest > 86400:
            self.db.backup(bdir)
            act = "daily backup written"
        for old in sorted(bdir.glob("research_*.sqlite3"))[:-self.cfg["keep_backups"]]:
            if self.fix:
                old.unlink()
                act = (act + "; " if act else "") + f"old backup {old.name} removed"
        self._note("database", f"ok ({len(backups)} backups)", act)

    def check_disk(self):
        free = resources.disk_free_gb(str(self.s.root))
        if free >= self.cfg["min_free_gb"] or not self.fix:
            return self._note("disk", f"{free:.1f} GB free")
        r = self.cleanup(dry_run=bool(self.cfg.get("cleanup_dry_run", False)))
        self._note("disk", f"{free:.1f} GB free (low)", f"{'would remove' if r['dry_run'] else 'removed'} "
                   f"{r['files']} app-owned file(s), {r['mb']:.1f} MB; now {resources.disk_free_gb(str(self.s.root)):.1f} GB")

    # Step 1 (2026-12-07): cleanup touches ONLY application-owned temporary files - never the user's %TEMP%,
    # never data/, database/, knowledge/, reports/, strategies or config. Every deletion is logged.
    OWNED = (("tmp", "*"), ("logs", "*.log.old"), ("data/raw/context", "*.htm"))

    def cleanup(self, dry_run: bool = False) -> dict:
        root = self.s.root.resolve()
        cut = time.time() - float(self.cfg.get("temp_retention_days", 2)) * 86400
        log = self.s.path("logs") / "cleanup.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        files, size = 0, 0
        with open(log, "a", encoding="utf-8") as lf:
            for folder, pattern in self.OWNED:
                base = (root / folder).resolve()
                if not base.is_dir() or root not in base.parents:
                    continue
                for p in base.rglob(pattern):
                    try:
                        rp = p.resolve()
                        if not rp.is_file() or base not in rp.parents or rp.stat().st_mtime >= cut:
                            continue
                        sz = rp.stat().st_size
                        if not dry_run:
                            rp.unlink()
                        files, size = files + 1, size + sz
                        lf.write(f"{now()} {'DRY-RUN ' if dry_run else ''}delete {rp} ({sz} bytes)\n")
                    except OSError as e:
                        lf.write(f"{now()} skip {p}: {e}\n")
        return {"files": files, "mb": size / 1e6, "dry_run": dry_run}

    def check_logs(self):
        act = []
        for f in self.s.path("logs").glob("*.log"):
            if f.stat().st_size > self.cfg["log_mb"] * 1e6 and self.fix:
                try:
                    shutil.move(f, f.with_suffix(".log.old"))
                    act.append(f.name)
                except OSError:
                    pass
        self._note("logs", "sizes ok" if not act else "too large", f"rotated {', '.join(act)}" if act else None)

    def check_data(self):
        from xr.data.store import Store
        nowu = pd.Timestamp.now(tz="UTC")
        h1 = Store(self.s.path("historical")).read("H1", nowu - pd.Timedelta(days=10))
        last = h1.time.iat[-1] if len(h1) else None
        age = (nowu - last).total_seconds() / 3600 if last is not None else 1e9
        weekday_open = nowu.weekday() < 5 and not (nowu.weekday() == 0 and nowu.hour < 1)
        if age > 6 and weekday_open and self.fix:
            jid = self.db.insert("jobs", kind="analyze", payload_json=json.dumps({"slot": f"doctor {nowu:%Y-%m-%d %H}"}),
                                 status="queued", created_utc=now()) \
                if not self.db.query("SELECT 1 FROM jobs WHERE kind='analyze' AND status IN ('queued','running')") else None
            return self._note("market data", f"newest H1 bar {age:.1f} h old", f"analyze/update job {jid} queued"
                              if jid else "update already queued")
        self._note("market data", f"newest H1 bar {age:.1f} h old" + ("" if weekday_open else " (market closed)"))

    def check_tests(self, force=False):
        key = "doctor_tests_day"
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        done = self.db.query("SELECT value FROM meta WHERE key=?", (key,))
        if done and done[0]["value"] == day and not force:
            return self._note("self-test", "already ran today")
        r = subprocess.run([sys.executable.replace("pythonw", "python"), "-m", "pytest", "-q", "tests"],
                           cwd=str(self.s.root), capture_output=True, text=True, timeout=1800, creationflags=NO_WINDOW)
        tail = (r.stdout or r.stderr).strip().splitlines()[-1:] or ["no output"]
        with self.db.tx() as c:
            c.execute("INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                      (key, day))
        if r.returncode != 0:
            self.bugs.append({"job": "-", "kind": "self-test", "payload": "pytest -q tests", "error": tail[0]})
        self._note("self-test", tail[0], None if r.returncode == 0 else "reported as a bug")

    def check_coverage(self):
        from agents.skills import SkillAgent
        sk = SkillAgent(self.s, self.db)
        q = sk.ensure_coverage()["queued"] if self.fix else 0
        a = sk.audit()
        for g in a["gaps"]:
            if g["missing"]:
                self.bugs.append({"job": "-", "kind": "skill ref", "payload": g["skill"], "error": f"missing {g['missing']}"})
        learned = sum(1 for x in a["skills"] if x["status"].startswith("LEARNED"))
        self._note("coverage", f"{len(a['skills'])} skills, {learned} learned, {len(a['gaps'])} with gaps",
                   f"{q} missing job(s) queued" if q else None)

    # ---------------------------------------------------------------- Step 12 (2026-12-07) reliability checks
    def check_full_backup(self):
        """Weekly full backup (database + knowledge/config/context + parquet store) with a restore test."""
        from xr import backup
        dest = self.s.root / "backups"
        fulls = sorted(p for p in dest.glob("full_*") if (p / "MANIFEST.json").exists()) if dest.exists() else []
        age_d = (time.time() - fulls[-1].stat().st_mtime) / 86400 if fulls else 1e9
        if age_d < float(self.cfg.get("full_backup_days", 7)) or not self.fix:
            return self._note("full backup", f"newest {fulls[-1].name if fulls else 'none'} ({age_d:.1f} d)")
        b = backup.full_backup(self.s.root, self.db, dest, include_history=True)
        rt = backup.restore_test(b)
        pruned = backup.prune(dest, int(self.cfg.get("keep_full_backups", 2))) if rt["ok"] else []
        if not rt["ok"]:
            self.bugs.append({"job": "-", "kind": "backup", "payload": b.name, "error": "; ".join(rt["errors"][:3])})
        self._note("full backup", f"{b.name} restore test {'PASSED' if rt['ok'] else 'FAILED'}",
                   f"{rt['files']} files, {rt['historical_files']} parquet, pruned {pruned}" if rt["ok"] else "reported")

    def check_context(self):
        from xr.data.context import freshness
        f = freshness(self.s.root / "data" / "context", pd.Timestamp.now(tz="UTC"))
        bad = {k: v["status"] for k, v in f.items() if v["status"] != "ok"}
        self._note("context data", "all fresh" if not bad else f"{bad}")

    def check_mt5(self):
        from xr.data.mt5_feed import TERMINAL
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "Get-Process terminal64 -ErrorAction SilentlyContinue | ForEach-Object { $_.Path }"],
                           capture_output=True, text=True, creationflags=NO_WINDOW)
        up = any(x.strip().lower() == TERMINAL.lower() for x in (r.stdout or "").splitlines())
        act = None
        if not up and self.fix and "mt5_lab" in TERMINAL.lower():          # only OUR terminal, never the main one
            subprocess.Popen([TERMINAL, "/portable"], creationflags=NO_WINDOW)
            act = "started the AI agent terminal (portable)"
        self._note("MT5 terminal", f"{'running' if up else 'NOT running'}: {TERMINAL}", act)

    def check_risk(self):
        stop = (self.s.root / "control" / "EMERGENCY_STOP").exists()
        crit = self.db.query("SELECT COUNT(*) n FROM risk_events WHERE severity IN ('CRITICAL','ERROR') AND "
                             "added_utc >= ?", ((datetime.now(timezone.utc) - pd.Timedelta(days=1)).isoformat(),))[0]["n"]
        q = self.db.query("SELECT strategy FROM strategy_health WHERE id IN (SELECT MAX(id) FROM strategy_health "
                          "GROUP BY strategy) AND state = 'QUARANTINED'")
        self._note("risk", f"EMERGENCY_STOP {'ON' if stop else 'off'}, {crit} critical event(s) 24 h, "
                           f"{len(q)} quarantined strateg{'y' if len(q) == 1 else 'ies'}")

    def check_paper(self):
        """Continuous paper trader: heartbeat must be < 10 min old unless the operator stopped it."""
        ctl = self.s.root / "control"
        r = self.db.query("SELECT state_json FROM trader_state WHERE mode='paper'")
        st = json.loads(r[0]["state_json"]) if r else {}
        if (ctl / "PAPER_STOP").exists():
            return self._note("paper trader", "stopped by operator (PAPER_STOP)")
        hb = st.get("heartbeat_utc")
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(hb)).total_seconds() / 60 if hb else 1e9
        task = subprocess.run(["schtasks", "/query", "/tn", "XAU_AI_PaperTrader"], capture_output=True,
                              creationflags=NO_WINDOW).returncode == 0
        if age <= 10:
            extra = " PAUSED" if (ctl / "PAPER_PAUSE").exists() else ""
            return self._note("paper trader", f"alive (heartbeat {age:.1f} min){extra}, feed {st.get('feed')}")
        act = None
        if task and self.fix:
            subprocess.run(["schtasks", "/run", "/tn", "XAU_AI_PaperTrader"], capture_output=True, creationflags=NO_WINDOW)
            act = "task XAU_AI_PaperTrader started"
        self._note("paper trader", "no heartbeat" if not hb else f"heartbeat {age:.0f} min old",
                   act or ("task not registered" if not task else None))

    # ---------------------------------------------------------------- run
    def run(self, tests: bool = True) -> dict:
        for chk in (self.check_db, self.check_scheduler, self.check_code_reload, self.check_helpers, self.check_stuck, self.check_failed, self.check_disk,
                    self.check_logs, self.check_data, self.check_coverage, self.check_context, self.check_mt5,
                    self.check_risk, self.check_paper, self.check_full_backup) + ((self.check_tests,) if tests else ()):
            try:
                chk()
            except Exception as e:  # noqa: BLE001 - one broken check must not stop the others
                self._note(chk.__name__, f"check error {type(e).__name__}: {e}")
        self._write()
        return {"notes": self.notes, "bugs": self.bugs}

    def _write(self):
        d = self.s.path("reports") / "health"
        d.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc)
        L = [f"# Health {ts:%Y-%m-%d %H:%M} UTC", "", "| Check | Status | Action |", "|---|---|---|"]
        L += [f"| {n['check']} | {n['status']} | {n['action']} |" for n in self.notes]
        L += ["", f"## Bugs needing a code fix ({len(self.bugs)})", ""]
        L += [f"- job {b['job']} {b['kind']} {b['payload']}: {b['error']}" for b in self.bugs] or ["- none"]
        (d / "health_latest.md").write_text("\n".join(L), encoding="utf-8")
        if self.bugs:
            (d / "bugs.md").write_text("\n".join(L[L.index(f"## Bugs needing a code fix ({len(self.bugs)})"):]),
                                       encoding="utf-8")
