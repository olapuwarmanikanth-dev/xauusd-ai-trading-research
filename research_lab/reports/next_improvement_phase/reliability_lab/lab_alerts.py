"""RESEARCH lab (2026-12-10, operator section 3): alert first-run fix + event coverage, in the prod_snapshot copy.

NO network, NO Telegram, NO credentials: alerts._telegram is replaced by an in-memory fake sender, telegram_configured
is forced True only inside this process, and urllib.request.urlopen is replaced by a function that raises - so even a
bug cannot reach the internet. Every scenario uses a fresh temp root (temp SQLite, temp logs). Production untouched.
Real delivery to Telegram stays NOT VERIFIED until the operator authorises a delivery test.

Run:  cd prod_snapshot && python ../lab_alerts.py      -> ../alerts_results.json
"""
import importlib.util
import json
import shutil
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import pandas as pd

SNAP = Path(__file__).resolve().parent / "prod_snapshot"
sys.path.insert(0, str(SNAP))

from agents import trader_agent as ta                                   # noqa: E402
from tests.test_paper_continuous import M1Store, PLAN, make, m1_bars    # noqa: E402
from tests.test_step11_trader import SPEC, T0                           # noqa: E402
from xr import alerts                                                   # noqa: E402

FAKE_TOKEN = "LAB-FAKE-TOKEN-0000"          # never a real credential; used only to prove nothing is persisted
RESULTS, SENT = [], []
FAIL_SEND = {"on": False}


def _no_network(*a, **k):
    raise RuntimeError("lab: network disabled")


def fake_sender(text):
    if FAIL_SEND["on"]:
        return False
    SENT.append(text)
    return True


urllib.request.urlopen = _no_network
alerts._telegram = fake_sender
alerts.telegram_configured = lambda: True


class SyncThread:                                # notify() delivery runs inline -> deterministic scenarios
    def __init__(self, target=None, args=(), kwargs=None, daemon=None):
        self.t, self.a, self.k = target, args, kwargs or {}

    def start(self):
        self.t(*self.a, **self.k)


REAL_THREAD = threading.Thread


def check(sid, name, ok, detail):
    RESULTS.append({"id": sid, "test": name, "result": "PASS" if ok else "FAIL", "detail": detail})
    print(f"{'PASS' if ok else 'FAIL'} {sid} {name}: {detail}")


def notes(root):
    f = Path(root) / "logs" / "notifications.jsonl"
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []


def kinds(root):
    return [(e["kind"], e["severity"]) for e in notes(root)]


def fresh():
    SENT.clear()
    FAIL_SEND["on"] = False
    return Path(tempfile.mkdtemp(prefix="lab_alerts_"))


def rig(root, feed_m1=True):
    now = pd.Timestamp.now(tz="UTC").floor("min")
    store = M1Store(m1_bars(now - pd.Timedelta(minutes=30), 30))
    tr, de, br, db = make(root, store=store)
    ta.build_paper = lambda s, d: (tr, SPEC, store)
    return tr, de, br, db


def s1_first_run_original_vs_fixed():
    spec = importlib.util.spec_from_file_location("alerts_orig", SNAP.parent / "snapshot_originals" / "alerts.py")
    orig = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(orig)
    orig.telegram_configured = lambda: True
    for label, mod in (("original", orig), ("fixed", alerts)):
        root = fresh()
        mod.emit(root, "trader_started", {"pid": 1}, "INFO")       # written just before the first delivery
        r = mod.deliver(root, fake_sender)
        if label == "original":
            check("A1", "first run - ORIGINAL code swallows a fresh alert (defect reproduced)",
                  r["new"] == 0 and not SENT, f"new={r['new']} sent={len(SENT)}")
        else:
            check("A2", "first run - FIXED code delivers the fresh alert",
                  r["new"] == 1 and len(SENT) == 1 and "trader_started" in SENT[0], f"new={r['new']} sent={len(SENT)}")
        shutil.rmtree(root, ignore_errors=True)
    root = fresh()                                                  # old history is still not flooded
    f = root / "logs" / "notifications.jsonl"
    f.parent.mkdir(parents=True)
    old = (pd.Timestamp.now(tz="UTC") - pd.Timedelta(hours=6)).isoformat()
    f.write_text("".join(json.dumps({"ts_utc": old, "kind": "opened", "severity": "INFO"}) + "\n" for _ in range(50)),
                 encoding="utf-8")
    alerts.emit(root, "trader_started", {"pid": 2}, "INFO")
    r = alerts.deliver(root)
    check("A3", "first run - 50 lines older than 1 h are not flooded, the fresh one is sent",
          r["new"] == 1 and len(SENT) == 1, f"new={r['new']} sent={len(SENT)}")
    shutil.rmtree(root, ignore_errors=True)


def s2_startup_stop_and_crash_restart():
    root = fresh()
    tr, de, br, db = rig(root)
    ta.run_paper(tr.s, db, cycles=1, sleep_s=0, feed=lambda *a, **k: {"M1": "ok"})
    k = kinds(root)
    check("A4", "startup + clean stop notifications", ("trader_started", "INFO") in k and ("trader_stopped", "INFO") in k
          and notes(root)[0].get("previous_exit") == "clean", str(k))
    check("A5", "startup alert delivered on the trader's first delivery (fresh install)",
          any("trader_started" in m for m in SENT), f"{len(SENT)} sent")
    tr.update_state(status="running")                               # simulate kill -9 / power loss: never 'stopped'
    n0 = len(notes(root))
    ta.run_paper(tr.s, db, cycles=1, sleep_s=0, feed=lambda *a, **k: {"M1": "ok"})
    st = [e for e in notes(root)[n0:] if e["kind"] == "trader_started"]
    check("A6", "restart after crash -> WARNING 'previous_exit UNCLEAN'",
          len(st) == 1 and st[0]["severity"] == "WARNING" and "UNCLEAN" in st[0]["previous_exit"], str(st))
    db.close()
    shutil.rmtree(root, ignore_errors=True)


def s3_stale_feed_and_errors():
    root = fresh()
    tr, de, br, db = rig(root)
    seq = iter([{"error": "MT5 not connected"}] * 3 + [{"M1": "ok"}] * 2)
    ta.run_paper(tr.s, db, cycles=5, sleep_s=0, feed=lambda *a, **k: next(seq))
    k = [x for x in kinds(root) if x[0].startswith("feed")]
    check("A7", "feed error x3 then ok -> exactly one feed_error (ERROR) + one feed_recovered (INFO)",
          k == [("feed_error", "ERROR"), ("feed_recovered", "INFO")], str(k))
    calls = {"n": 0}

    def flaky(*a, **k):
        calls["n"] += 1
        if calls["n"] <= 4:
            raise ConnectionError("terminal crashed")
        return {"M1": "ok"}
    n0 = len(notes(root))
    ta.run_paper(tr.s, db, cycles=6, sleep_s=0, feed=flaky)
    k = [x for x in kinds(root)[n0:] if x[0].startswith("cycle_errors")]
    check("A8", "4 exceptions in a row then ok -> one cycle_errors (ERROR) + one cycle_errors_cleared",
          k == [("cycle_errors", "ERROR"), ("cycle_errors_cleared", "INFO")], str(k))

    def dead(*a, **k):
        raise ConnectionError("down")
    n0 = len(notes(root))
    ta.run_paper(tr.s, db, cycles=25, sleep_s=0, feed=dead)
    k = kinds(root)[n0:]
    check("A9", "20 errors in a row -> loop exits with trader_stopped ERROR '20 errors in a row'",
          ("trader_stopped", "ERROR") in k and k.count(("cycle_errors", "ERROR")) == 1, str(k))
    wk = pd.Timestamp("2026-12-08 16:00", tz="UTC")                 # Tuesday: 6 h without a bar = stale
    out1 = tr.health_check(wk, wk - pd.Timedelta(hours=6))          # stale data alert, then recovery
    out2 = tr.health_check(wk, wk)
    k = [x for x in kinds(root) if x[0].startswith("health")]
    check("A10", "stale data health_alert then recovery health_cleared",
          ("health_alert", "WARNING") in k and ("health_cleared", "INFO") in k and out1["alerts"] and not out2["alerts"],
          str(k))
    db.close()
    shutil.rmtree(root, ignore_errors=True)


def s4_open_close():
    root = fresh()
    tr, de, br, db = make(root)
    br.quote(T0, 2000.0, 0.2)
    de.next = (PLAN, [])
    ok = tr.cycle(T0, price=2000.2)["execution"]["ok"]
    br.quote(T0 + pd.Timedelta(hours=1), 1995.0, 0.2)               # SL hit
    de.next = None
    tr.cycle(T0 + pd.Timedelta(hours=1))
    k = kinds(root)
    check("A11", "position open + SL close notifications (real trader code)",
          ok and ("opened", "INFO") in k and any(x[0] == "closed" for x in k), str(k))
    check("A12", "open/close delivered with readable text",
          any("PAPER OPENED" in m for m in SENT) and any("PAPER CLOSED" in m and "SL" in m for m in SENT),
          " | ".join(m[:70] for m in SENT if "PAPER" in m))
    db.close()
    shutil.rmtree(root, ignore_errors=True)


def s5_risk_latch():
    root = fresh()
    tr, de, br, db = make(root, evidence=False)                     # money halts active (as outside evidence mode)
    br.quote(T0, 2000.0, 0.2)
    tr.do_reconcile()
    tr.update_state(peak_equity=1000.0)                             # equity 500 -> 50 % drawdown -> latch
    r1 = tr.risk_watch(T0)
    r2 = tr.risk_watch(T0 + pd.Timedelta(minutes=15))               # same state -> no duplicate alert
    halts = [e for e in notes(root) if e["kind"] == "risk_halt"]
    check("A13", "max-drawdown latch -> one CRITICAL risk_halt, not repeated every cycle",
          "max_drawdown" in r1 and r1 == r2 and len(halts) == 1 and halts[0]["severity"] == "CRITICAL", str(halts))
    tr.update_state(peak_equity=500.0)                              # e.g. a peak reset / rebase
    tr.risk_watch(T0 + pd.Timedelta(minutes=30))
    cl = [e for e in notes(root) if e["kind"] == "risk_halt_cleared"]
    check("A14", "latch clearing is never silent -> risk_halt_cleared WARNING names the cleared rule",
          len(cl) == 1 and "max_drawdown" in cl[0]["cleared"], str(cl))
    tr.update_state(consecutive_losses=99, last_loss_time=str(T0))
    tr.risk_watch(T0 + pd.Timedelta(minutes=45))
    halts = [e for e in notes(root) if e["kind"] == "risk_halt"]
    check("A15", "loss-streak pause -> new risk_halt naming consecutive_losses_pause",
          len(halts) == 2 and "consecutive_losses_pause" in halts[-1]["new"], str(halts[-1:]))
    db.close()
    shutil.rmtree(root, ignore_errors=True)


def s6_retry_duplicates_rotation():
    root = fresh()
    alerts.deliver(root)                                            # initialise
    for i in range(3):
        alerts.emit(root, "feed_error", {"error": f"e{i}"}, "ERROR")
    FAIL_SEND["on"] = True
    r1 = alerts.deliver(root)
    FAIL_SEND["on"] = False
    r2 = alerts.deliver(root)
    r3 = alerts.deliver(root)
    md = (root / "logs" / "ALERTS.md").read_text(encoding="utf-8")
    check("A16", "offline -> pending 3, retry sends 3, third call sends 0; ALERTS.md has each once",
          r1["pending"] == 3 and r2["sent"] == 3 and r3["new"] == 0 and len(SENT) == 3 and md.count("feed_error") == 3,
          f"r1={r1} r2={r2} r3={r3}")
    SENT.clear()                                                    # concurrency: 8 writers x 25 + 6 deliverers
    threading.Thread = REAL_THREAD

    def writer(w):
        for i in range(25):
            alerts.emit(root, "opened", {"strategy": f"w{w}-{i}"}, "INFO")
            time.sleep(0.001)

    def deliverer():
        for _ in range(15):
            alerts.deliver(root)
            time.sleep(0.003)
    th = [REAL_THREAD(target=writer, args=(w,)) for w in range(8)] + [REAL_THREAD(target=deliverer) for _ in range(6)]
    [t.start() for t in th]
    [t.join() for t in th]
    for _ in range(5):
        alerts.deliver(root)
        time.sleep(0.01)
    want = {f"w{w}-{i}" for w in range(8) for i in range(25)}
    nf = root / "logs" / "notifications.jsonl"
    infile = [json.loads(x).get("strategy") for x in nf.read_text(encoding="utf-8").splitlines() if '"opened"' in x]
    md = [x.split("PAPER OPENED ")[1].split(" ")[0] for x in
          (root / "logs" / "ALERTS.md").read_text(encoding="utf-8").splitlines() if "PAPER OPENED" in x]
    tg = [m.split("PAPER OPENED ")[1].split(" ")[0] for m in SENT if "PAPER OPENED" in m]
    check("A17", "8 concurrent writers x 25: all 200 lines intact in notifications.jsonl (locked append)",
          len(infile) == 200 and set(infile) == want, f"in file {len(infile)} unique {len(set(infile))}")
    check("A17b", "concurrent emit + 6 concurrent deliverers: ALERTS.md has all 200 exactly once; "
          "Telegram fake gets no duplicate (backlog > 20 summarised by design)",
          len(md) == 200 and set(md) == want and len(tg) == len(set(tg)),
          f"md {len(md)}/{len(set(md))} tg {len(tg)} unique {len(set(tg))} backlog-summaries "
          f"{sum('backlog' in m for m in SENT)}")
    threading.Thread = SyncThread
    SENT.clear()
    nf = root / "logs" / "notifications.jsonl"
    nf.write_text("", encoding="utf-8")                             # rotated / replaced file (shrank)
    alerts.emit(root, "trader_started", {"pid": 3}, "INFO")
    r = alerts.deliver(root)
    st = json.loads((root / "logs" / "alerts_state.json").read_text(encoding="utf-8"))
    check("A18", "file shrank (rotation) -> restart at 0, new line delivered, rotation recorded",
          r["new"] == 1 and len(SENT) == 1 and "rotated_utc" in st, f"{r}")
    shutil.rmtree(root, ignore_errors=True)


def s6b_cross_process():
    import subprocess
    root = fresh()
    code = ("import sys; sys.path.insert(0, r'%s'); from xr import alerts\n"
            "for i in range(100): alerts.emit(r'%s', 'opened', {'strategy': sys.argv[1] + '-' + str(i)}, 'INFO')")
    ps = [subprocess.Popen([sys.executable, "-c", code % (SNAP, root), f"p{k}"]) for k in range(4)]
    [p.wait() for p in ps]
    lines = (root / "logs" / "notifications.jsonl").read_text(encoding="utf-8").splitlines()
    got = {json.loads(x)["strategy"] for x in lines}
    check("A20", "4 separate processes x 100 emits (trader + Doctor case): all 400 lines intact",
          len(lines) == 400 and len(got) == 400, f"lines {len(lines)} unique {len(got)}")
    shutil.rmtree(root, ignore_errors=True)


def s7_no_secret_persisted():
    import os
    root = fresh()
    os.environ["XAU_TG_BOT_TOKEN"], os.environ["XAU_TG_CHAT_ID"] = FAKE_TOKEN, "LAB-FAKE-CHAT"
    try:
        tr, de, br, db = rig(root)
        ta.run_paper(tr.s, db, cycles=2, sleep_s=0, feed=lambda *a, **k: {"error": "x"})
        alerts.deliver(root)
        db.close()
        hits = [str(p) for p in root.rglob("*") if p.is_file() and
                (FAKE_TOKEN.encode() in p.read_bytes() or b"LAB-FAKE-CHAT" in p.read_bytes())]
        check("A19", "env token / chat id never written to any log, state, DB or ALERTS.md", not hits, f"hits={hits}")
    finally:
        del os.environ["XAU_TG_BOT_TOKEN"], os.environ["XAU_TG_CHAT_ID"]
    shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    threading.Thread = SyncThread
    try:
        for f in (s1_first_run_original_vs_fixed, s2_startup_stop_and_crash_restart, s3_stale_feed_and_errors,
                  s4_open_close, s5_risk_latch, s6_retry_duplicates_rotation, s6b_cross_process, s7_no_secret_persisted):
            try:
                f()
            except Exception as e:  # noqa: BLE001
                import traceback
                check(f.__name__, "scenario crashed", False, f"{type(e).__name__}: {e} {traceback.format_exc()[-400:]}")
    finally:
        threading.Thread = REAL_THREAD
    p = sum(r["result"] == "PASS" for r in RESULTS)
    out = {"passed": p, "total": len(RESULTS), "network": "disabled (urlopen raises); fake sender only",
           "telegram_delivery": "NOT VERIFIED (no credentials, no external send - operator authorisation required)",
           "results": RESULTS}
    (SNAP.parent / "alerts_results.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"{p}/{len(RESULTS)} PASS")
