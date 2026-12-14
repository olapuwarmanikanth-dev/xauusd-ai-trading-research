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
        # 2026-12-09: failed jobs up to meta 'failed_ack_upto' were investigated by the operator (root cause fixed);
        # they are counted, not re-listed. Job rows are never changed or deleted.
        ack = int((self.db.query("SELECT value FROM meta WHERE key='failed_ack_upto'") or [{"value": 0}])[0]["value"])
        n_ack = sum(1 for r in rows if r["id"] <= ack)
        rows = [r for r in rows if r["id"] > ack]
        healed, groups = 0, {}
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
                lines = (r["error"] or "").strip().splitlines()
                first = (lines[-1] if lines else "no error text")[:220]       # last line = the exception itself
                g = groups.setdefault((r["kind"], first), {"ids": [], "payload": r["payload_json"]})
                g["ids"].append(r["id"])
        for (kind, err), g in groups.items():     # one bug line per (kind, error) - a flood cannot bloat the report
            ids = g["ids"]
            self.bugs.append({"job": ids[0] if len(ids) == 1 else f"{len(ids)}x ({ids[0]}..{ids[-1]})", "kind": kind,
                              "payload": g["payload"], "error": err})
        n_new = sum(len(g["ids"]) for g in groups.values())
        self._note("failed jobs", f"{len(rows)} failed, {n_new} need a code fix ({len(groups)} distinct)"
                   + (f"; {n_ack} older acknowledged (<= id {ack})" if n_ack else ""),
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

    def check_data_integrity(self):
        """2026-12-09 (after the 2026-12-08 power cut left seven zero-filled parquet files and the paper trader crashed
        for ~20 h): READ-ONLY integrity check of the bar store and context data. Never changes data - Store.read
        already falls back to <file>.prev; a damaged file is reported as a bug so the operator restores it.
          1. every *.parquet footer / metadata readable (damaged -> bug; says whether a valid .prev copy exists)
          2. leftover *.tmp files (an interrupted write)
          3. last 3 days of M1: duplicate or out-of-order times, and gaps > 30 min inside normal market hours"""
        # 2026-12-10 (research): FULL read of every file (xr.data.store.verify_table: all pages decoded, page CRCs
        # verified when present) - the footer-only check missed damage inside data pages (reliability lab C2/C3).
        # The .prev fallback copies are verified too (a damaged fallback is a hidden single point of failure).
        from xr.data.store import verify_table
        roots = [self.s.path("historical"), self.s.root / "data" / "context"]
        bad, tmp, n, bad_prev = [], [], 0, []
        for root in roots:
            if not Path(root).exists():
                continue
            for f in sorted(Path(root).rglob("*.parquet")):
                n += 1
                prev = f.with_name(f.name + ".prev")
                ok_prev = None
                if prev.exists():
                    try:
                        verify_table(prev)
                        ok_prev = True
                    except Exception:  # noqa: BLE001
                        ok_prev = False
                        bad_prev.append(str(prev.relative_to(self.s.root)))
                try:
                    verify_table(f)
                except Exception as e:  # noqa: BLE001
                    bad.append({"file": str(f.relative_to(self.s.root)), "error": type(e).__name__,
                                "valid_prev": bool(ok_prev)})
            tmp += [str(t.relative_to(self.s.root)) for t in Path(root).rglob("*.tmp")]
        for bp in bad_prev:
            self.bugs.append({"job": "-", "kind": "fallback copy damaged", "payload": bp,
                              "error": "the .prev copy does not fully read - no safe fallback for this file"})
        repaired = []
        for b in bad:
            # 2026-12-10 operator recovery decision 5: automatic repair is NOT trusted in production until it passes
            # isolated research crash tests -> OFF unless [doctor] auto_repair = true (damaged files are reported only).
            how = self.repair_file(self.s.root / b["file"]) if (self.fix and self.cfg.get("auto_repair", False)) else None
            if how:
                repaired.append(f"{b['file']} <- {how}")
                continue
            self.bugs.append({"job": "-", "kind": "data file damaged", "payload": b["file"],
                              "error": f"{b['error']}; " + ("reads fall back to the valid .prev copy - restore it"
                                                           if b["valid_prev"] else "NO valid .prev - restore from backup")})
        if repaired:
            self.db.log(self.name, "AUTO-REPAIRED damaged data: " + "; ".join(repaired))
        from xr.data.store import Store
        nowu = pd.Timestamp.now(tz="UTC")
        gaps, dup = [], 0
        try:
            m1 = Store(self.s.path("historical")).read("M1", nowu - pd.Timedelta(days=3))
            t = m1.time
            dup = int(t.duplicated().sum()) + int((t.diff().dt.total_seconds() < 0).sum())
            d = t.diff()
            for i in t.index[1:][(d.iloc[1:] > pd.Timedelta(minutes=30)).to_numpy()]:
                a, b = t.iat[t.index.get_loc(i) - 1], t.at[i]
                wknd = (a.weekday() == 4 and a.hour >= 20) or a.weekday() == 5 or (a.weekday() == 6 and b.weekday() in (6, 0))
                daily_break = a.hour in (20, 21) and (b - a) <= pd.Timedelta(hours=2, minutes=30)   # broker daily break
                if not (wknd or daily_break):
                    gaps.append(f"{a:%m-%d %H:%M}->{b:%m-%d %H:%M}")
        except Exception as e:  # noqa: BLE001
            gaps.append(f"M1 read failed: {type(e).__name__}")
        if dup:
            self.bugs.append({"job": "-", "kind": "data order", "payload": "M1 last 3 days",
                              "error": f"{dup} duplicate / out-of-order bar times"})
        msg = (f"{n} parquet files (full read), {len(bad)} damaged, {len(bad_prev)} damaged .prev, {len(tmp)} leftover .tmp, "
               f"M1 3-day gaps {len(gaps)}"
               + (f" ({', '.join(gaps[:4])})" if gaps else "") + (f", {dup} dup/out-of-order" if dup else ""))
        if repaired:
            msg += f", {len(repaired)} AUTO-REPAIRED"
        self._note("data integrity", msg, ("REPAIRED: " + "; ".join(repaired)[:300]) if repaired else
                   ("REPORTED - see bugs" if (bad or dup or bad_prev) else
                    ("gaps logged (laptop off / feed down?)" if gaps else None)))

    def repair_file(self, f: Path):
        """2026-12-09 (audit must-have 3): self-heal ONE damaged parquet file (fix mode only). Source = the valid
        <file>.prev, else the same relative path in the newest backups/full_* that reads OK. The damaged file is MOVED
        (never deleted) to backups/corrupt_auto/<utc stamp>/<relative path>; the good copy is written to <file>.tmp and
        os.replace'd into place. The feed refills bars newer than the copy. -> source description, or None."""
        import pyarrow.parquet as pq

        def ok(p):
            try:
                pq.read_table(p, page_checksum_verification=True)
                return True
            except Exception:  # noqa: BLE001
                return False
        rel = f.relative_to(self.s.root)
        src = f.with_name(f.name + ".prev")
        if not (src.exists() and ok(src)):
            src = None
            for b in sorted((self.s.root / "backups").glob("full_*"), reverse=True):
                c = b / rel
                if c.exists() and ok(c):
                    src = c
                    break
        if src is None:
            return None
        q = self.s.root / "backups" / "corrupt_auto" / datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S") / rel
        q.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(f), str(q))
        tmp = f.with_name(f.name + ".repair.tmp")
        with open(src, "rb") as a, open(tmp, "wb") as b:       # fsync before the rename (power-cut safe)
            shutil.copyfileobj(a, b)
            b.flush()
            os.fsync(b.fileno())
        pq.read_table(tmp, page_checksum_verification=True)   # full read-back before installing
        os.replace(tmp, f)
        return str(src.relative_to(self.s.root))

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

    def check_demo(self):
        """2026-12-10: DEMO trader (only when [execution] demo_orders_enabled): heartbeat < 10 min unless DEMO_STOP;
        a refused DEMO guard is reported as a problem (never auto-fixed - it needs the operator)."""
        if not bool((self.s.raw.get("execution") or {}).get("demo_orders_enabled", False)):
            return self._note("demo trader", "disabled ([execution] demo_orders_enabled = false)")
        ctl = self.s.root / "control"
        r = self.db.query("SELECT state_json FROM trader_state WHERE mode='demo'")
        st = json.loads(r[0]["state_json"]) if r else {}
        if (ctl / "DEMO_STOP").exists():
            return self._note("demo trader", "stopped by operator (DEMO_STOP)")
        hb = st.get("heartbeat_utc")
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(hb)).total_seconds() / 60 if hb else 1e9
        task = subprocess.run(["schtasks", "/query", "/tn", "XAU_AI_DemoTrader"], capture_output=True,
                              creationflags=NO_WINDOW).returncode == 0
        if age <= 10:
            if str(st.get("guard", "ok")) != "ok":
                return self._note("demo trader", f"alive but DEMO guard: {st.get('guard')}", "operator must check MT5_Lab")
            extra = " PAUSED" if (ctl / "DEMO_PAUSE").exists() else ""
            return self._note("demo trader", f"alive (heartbeat {age:.1f} min){extra}, feed {st.get('feed')}")
        act = None
        if task and self.fix:
            subprocess.run(["schtasks", "/run", "/tn", "XAU_AI_DemoTrader"], capture_output=True, creationflags=NO_WINDOW)
            act = "task XAU_AI_DemoTrader started"
        self._note("demo trader", "no heartbeat" if not hb else f"heartbeat {age:.0f} min old",
                   act or ("task not registered" if not task else None))

    # ---------------------------------------------------------------- run
    def run(self, tests: bool = True) -> dict:
        for chk in (self.check_db, self.check_scheduler, self.check_code_reload, self.check_helpers, self.check_stuck, self.check_failed, self.check_disk,
                    self.check_logs, self.check_data, self.check_coverage, self.check_context, self.check_mt5,
                    self.check_risk, self.check_data_integrity, self.check_paper, self.check_demo, self.check_full_backup) + ((self.check_tests,) if tests else ()):
            try:
                chk()
            except Exception as e:  # noqa: BLE001 - one broken check must not stop the others
                self._note(chk.__name__, f"check error {type(e).__name__}: {e}")
        self._alerts()
        self._write()
        return {"notes": self.notes, "bugs": self.bugs}

    IMPORTANT = ("paper trader", "data integrity", "scheduler", "failed jobs", "market data", "risk", "database")

    def _alerts(self):
        """2026-12-09 (audit must-have 4): Doctor actions and bugs -> operator alerts (xr/alerts; deduplicated 6 h),
        then deliver every pending alert (ALERTS.md always; Telegram only if the operator set the env variables)."""
        from xr import alerts
        try:
            root = self.s.root
            for n in self.notes:
                if n["action"] != "-" and n["check"] in self.IMPORTANT:
                    alerts.emit_dedup(root, "doctor_action", f"{n['check']}: {n['status']} -> {n['action']}"[:400])
                elif n["check"] == "risk" and not n["status"].startswith("EMERGENCY_STOP off, 0 critical"):
                    alerts.emit_dedup(root, "risk", n["status"], "CRITICAL")
                elif "check error" in n["status"]:
                    alerts.emit_dedup(root, "doctor_check_error", f"{n['check']}: {n['status']}"[:400])
            for b in self.bugs:
                alerts.emit_dedup(root, "bug", f"{b['kind']} {b['payload'] if b['job'] == '-' else ''}: "
                                               f"{b['error']}"[:400], "CRITICAL")
            r = alerts.deliver(root)
            self._note("alerts", f"{r.get('new', 0)} new, {r.get('sent', 0)} sent, {r.get('pending', 0)} pending; "
                                 f"telegram {'ON' if r.get('telegram') else 'not configured'}")
        except Exception as e:  # noqa: BLE001
            self._note("alerts", f"check error {type(e).__name__}")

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
