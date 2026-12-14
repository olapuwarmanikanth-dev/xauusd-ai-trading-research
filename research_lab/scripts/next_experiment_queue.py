"""Auto-resume queue for the NEXT-phase replay experiments (research copy ONLY).

Started at Windows logon by the scheduled task "XAU_NEXT_Research_Queue" (and safe to start by hand). It:
  * runs as a single instance (lock file + live-pid check);
  * every 60 s: skips experiments that FINISHED (replay_finished_utc in the replay DB), leaves alone the ones already
    running (detected by command line), and starts the next pending one - a new run with --fresh, an interrupted run
    by RESUMING from its saved replay state (the replay script resumes from replay_i) - with at most MAX_PARALLEL
    replays at once;
  * exits when every experiment is finished.
Nothing here touches the production project, its database, its scheduled tasks or any broker."""

import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PHASE = ROOT / "reports" / "next_improvement_phase"
EXP_DIR, CFG_DIR = PHASE / "experiments", PHASE / "configs"
LOG, LOCK = PHASE / "queue.log", PHASE / "queue.lock"
STARTS = PHASE / "queue_starts.json"            # crash-loop guard: at most MAX_STARTS starts per experiment
MAX_STARTS = 6
PY = sys.executable.replace("pythonw.exe", "python.exe")
MAX_PARALLEL = 3
ORDER = ["E2_corrected_execution", "E4a_risk_0p5", "E4b_risk_1p0", "E2q_lifecycle", "E3a_guard_dd10", "E3b_guard_dd15",
         "E5a_regime_align", "E5b_regime_cells", "E6_approved_selection"]


def log(msg):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime())} UTC {msg}\n")


def processes() -> list:
    """Command lines of running python processes (PowerShell CIM; no extra dependency)."""
    ps = ("Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | "
          "ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                             timeout=60, creationflags=0x08000000).stdout
    except Exception as e:                                   # noqa: BLE001
        log(f"process scan failed: {e}")
        return None
    return [ln for ln in out.splitlines() if ln.strip()]


def running(name, procs) -> bool:
    key = f"experiments/{name}/run"
    return any("historical_agent_replay.py" in p and key.replace("/", "\\") in p.replace("/", "\\") for p in procs)


def finished(name) -> bool:
    db = EXP_DIR / name / "run" / "replay.sqlite"
    if not db.exists():
        return False
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=30)
        row = con.execute("SELECT state_json FROM trader_state WHERE mode='paper'").fetchone()
        con.close()
        return bool(row and json.loads(row[0]).get("replay_finished_utc"))
    except Exception as e:                                   # noqa: BLE001
        log(f"{name}: state read failed ({e}) - treated as not finished")
        return False


def start(name):
    st = json.loads(STARTS.read_text()) if STARTS.exists() else {}
    if st.get(name, 0) >= MAX_STARTS:
        log(f"{name}: NOT started - {st[name]} starts already (crash loop?) - needs a manual look")
        return False
    st[name] = st.get(name, 0) + 1
    STARTS.write_text(json.dumps(st))
    out = EXP_DIR / name / "run"
    out.parent.mkdir(parents=True, exist_ok=True)
    fresh = not (out / "replay.sqlite").exists()
    cmd = [PY, str(ROOT / "scripts" / "historical_agent_replay.py"), "--start", "2014-01-01", "--end", "2026-12-07",
           "--out", str(out)]
    cfg = CFG_DIR / f"{name}.json"
    if cfg.exists() and name != "E2_corrected_execution":
        cmd += ["--exp", str(cfg)]
    if fresh:
        cmd.append("--fresh")
    f = open(EXP_DIR / name / "run_stdout.log", "a", encoding="utf-8")
    flags = 0x00000008 | 0x00000200 | 0x08000000          # DETACHED | NEW_PROCESS_GROUP | NO_WINDOW
    p = subprocess.Popen(cmd, cwd=str(ROOT), stdout=f, stderr=subprocess.STDOUT, creationflags=flags)
    log(f"{name}: {'started fresh' if fresh else 'RESUMED'} pid {p.pid}")
    return True


def alive(pid) -> bool:
    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True,
                         creationflags=0x08000000).stdout
    return str(pid) in out


# ------------------------------------------------------------------ generic research jobs (added 2026-12-08)
# reports/next_improvement_phase/jobs.json: [{"name": .., "cmd": [args after python], "done_file": rel path,
# "after": [job names]}]. A job is DONE when its done_file exists (written by --run-job only after exit code 0), so an
# interrupted job (power cut, reboot) is simply started again at the next logon / 30-min trigger. Jobs must be safe to
# re-run (idempotent or resumable). Research copy only.
JOBS = PHASE / "jobs.json"
JOB_PARALLEL = 2


def jobs():
    return json.loads(JOBS.read_text(encoding="utf-8")) if JOBS.exists() else []


def job_done(j) -> bool:
    return (ROOT / j["done_file"]).exists()


def job_running(j, procs) -> bool:
    return any(f"--run-job {j['name']}" in p for p in procs)


def run_job(name):
    j = next(x for x in jobs() if x["name"] == name)
    logf = PHASE / "job_logs"
    logf.mkdir(exist_ok=True)
    with open(logf / f"{name}.log", "a", encoding="utf-8") as f:
        f.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime())} UTC start\n")
        f.flush()
        rc = subprocess.run([PY] + j["cmd"], cwd=str(ROOT), stdout=f, stderr=subprocess.STDOUT).returncode
        f.write(f"=== exit {rc}\n")
    if rc == 0:
        done = ROOT / j["done_file"]
        done.parent.mkdir(parents=True, exist_ok=True)
        if not done.exists():
            done.write_text(time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()), encoding="utf-8")
    log(f"job {name}: exit {rc}")


def start_job(j):
    st = json.loads(STARTS.read_text()) if STARTS.exists() else {}
    key = f"job:{j['name']}"
    if st.get(key, 0) >= MAX_STARTS:
        log(f"job {j['name']}: NOT started - {st[key]} starts already - needs a manual look")
        return False
    st[key] = st.get(key, 0) + 1
    STARTS.write_text(json.dumps(st))
    flags = 0x00000008 | 0x00000200 | 0x08000000
    p = subprocess.Popen([PY, str(Path(__file__).resolve()), "--run-job", j["name"]], cwd=str(ROOT),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
    log(f"job {j['name']}: started pid {p.pid}")
    return True


def jobs_step(procs) -> bool:
    """start runnable jobs; returns True when every job is done"""
    js = jobs()
    pending = [j for j in js if not job_done(j)]
    if not pending:
        return True
    done = {j["name"] for j in js if job_done(j)}
    active = [j for j in pending if job_running(j, procs)]
    for j in pending:
        if len(active) >= JOB_PARALLEL:
            break
        if j in active or not set(j.get("after", [])) <= done:
            continue
        if start_job(j):
            active.append(j)
    return False


def main():
    if LOCK.exists():
        try:
            pid = int(LOCK.read_text().strip())
            if pid != os.getpid() and alive(pid):
                return                                       # another queue runner is active
        except ValueError:
            pass
    LOCK.write_text(str(os.getpid()))
    log(f"queue runner up pid {os.getpid()}")
    try:
        while True:
            procs = processes()
            if procs is None:
                time.sleep(60)
                continue
            pending = [n for n in ORDER if not finished(n)]
            if not pending:
                if jobs_step(procs):
                    log("all experiments and jobs finished - queue runner exits")
                    return
                time.sleep(60)
                continue
            active = [n for n in pending if running(n, procs)]
            for n in pending:
                if len(active) >= MAX_PARALLEL:
                    break
                if n in active:
                    continue
                if n != "E2_corrected_execution" and not (CFG_DIR / f"{n}.json").exists():
                    continue
                if start(n):
                    active.append(n)
            time.sleep(60)
    finally:
        if LOCK.exists() and LOCK.read_text().strip() == str(os.getpid()):
            LOCK.unlink()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--run-job":
        run_job(sys.argv[2])
    else:
        main()
