"""XAUUSD AI RESEARCH - command line entry point (research only; no trading).

    python main.py status                      machine, data coverage, database counts
    python main.py data import-lab [TF ...]    import the lab project's MT5 history (read-only) into the UTC store
    python main.py data import-csv FILE TF     import an MT5 CSV export
    python main.py data report                 write reports/data_quality.md
    python main.py data update [M1,H1,...]     READ-ONLY: append newest closed MT5 bars to the store
    python main.py skills [--queue]            Agent 12: skills curriculum audit (+ queue every missing job)
    python main.py doctor [--no-fix] [--no-tests]  Agent 11: health check + automatic repair
    python main.py methods                     Agent 10: learn analysis methods from all video transcripts
    python main.py analyze [--quick]           Agent 9: regime now, best-fitting strategies, setups (entry/SL/TP)
    python main.py db backup                   online backup to database/backups/
    python main.py video add URL [URL ...]     transcripts (Agent 1)       | video file PATH [TITLE]
    python main.py extract VIDEO_ID            rule spec (Agent 2)         | develop VERSION_ID (Agent 3)
    python main.py library register            register the 17 library families as strategies
    python main.py backtest FAMILY TF START END [JSON_PARAMS]   (Agent 5)
    python main.py optimize FAMILY TF [TRIALS]  (Agent 6, train only)  | walkforward FAMILY TF Y1 Y2
    python main.py validate FAMILY TF JSON_PARAMS  (Agent 7)           | report [daily|monthly|rankings] (Agent 8)
    python main.py cycle "fam1,fam2" "H1,M15" [TRIALS]   queue optimise+validate for every family x tf
    python main.py scheduler run|start|pause|resume|stop|status   (run = work through the queue until stopped)
    python main.py dashboard                   start the Streamlit dashboard on port 8502
    python main.py personaltrade [--cycles N]  [PERSONAL SETUP] daily-open +/-10 rule on the DEMO account (0.01 lot)
    python main.py papertrade [--cycles N]     Agent 18: PAPER autonomous trader loop (SimBroker; no broker orders)
    python main.py paper status|pause|resume|stop|emergency on|off|resolve REF   continuous paper trader controls
    python main.py review                      Agent 18: journal self-review (Brier score, expectancy, violations)
    python main.py trader-status               account state, last decision, positions, journal, risk, health, queue
    python main.py fullbackup [--history]      database + knowledge/config/context (+ parquet) backup and restore test
"""

import json
import sys

from agents.data_agent import DataAgent
from xr import config, resources
from xr.db import DB
from xr.safety import assert_research_only


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    s = config.load()
    assert_research_only(s)
    db = DB(s.path("database"))
    agent = DataAgent(s, db)
    cmd = argv[:2]
    if not argv or argv[0] == "status":
        print(json.dumps({"machine": resources.snapshot(str(s.root)), "coverage":
                          {tf: v["years"][:1] + v["years"][-1:] for tf, v in agent.coverage().items()},
                          "db": db.counts()}, indent=1, default=str))
    elif cmd == ["data", "import-lab"]:
        if not resources.enough_memory(s["resources"]["min_free_ram_mb"]):
            print("not enough free RAM - close programs and retry")
            return 2
        res = agent.import_lab(timeframes=argv[2:] or None)
        print(json.dumps({tf: {k: q.get(k) for k in ("rows", "first_utc", "last_utc", "duplicates_dropped_at_import",
                                                      "bad_ohlc", "thin_days", "error")} for tf, q in res.items()},
                         indent=1))
    elif cmd == ["data", "import-csv"] and len(argv) == 4:
        print(json.dumps(agent.import_csv(argv[2], argv[3]), indent=1, default=str))
    elif cmd == ["data", "report"]:
        from scripts.data_report import write_report
        print(write_report(s, db))
    elif cmd == ["db", "backup"]:
        print(db.backup(s.path("backups")))
    else:
        return extra(argv, s, db)
    return 0


def extra(argv, s, db) -> int:
    from agents.scheduler import Scheduler
    sch = Scheduler(s, db)
    a, cmd = sch.agents, argv[0]
    out = None
    if cmd == "video" and argv[1] == "add":
        out = a["video"].add_batch(argv[2:])
    elif cmd == "video" and argv[1] == "file":
        out = a["video"].add_file(argv[2], argv[3] if len(argv) > 3 else None)
    elif cmd == "extract":
        out = a["extract"].run(argv[1])
    elif cmd == "develop":
        out = a["develop"].build(int(argv[1]))
    elif cmd == "library":
        out = {"registered": a["develop"].register_library()}
    elif cmd == "backtest":
        from agents.backtest_agent import BacktestAgent
        r = BacktestAgent(s, db).run(argv[1], json.loads(argv[5]) if len(argv) > 5 else {}, argv[2], argv[3], argv[4])
        out = {"run_id": r["run_id"], "reused": r["reused"],
               "metrics": {k: v for k, v in r["metrics"].items() if k != "monthly"}}
    elif cmd == "optimize":
        out = a["optimize"].optimize(argv[1], argv[2], int(argv[3]) if len(argv) > 3 else None)
    elif cmd == "walkforward":
        out = a["optimize"].walk_forward(argv[1], argv[2], int(argv[3]), int(argv[4]))
    elif cmd == "validate":
        r = a["validate"].validate(argv[1], json.loads(argv[3]), argv[2])
        out = {k: r[k] for k in ("passed", "checks", "yearly", "monte_carlo", "parameter_stability", "regimes")}
    elif cmd == "report":
        out = a["decision"].report(argv[1] if len(argv) > 1 else "daily")
    elif cmd == "cycle":
        out = sch.enqueue("research_cycle", {"families": argv[1].split(","), "tfs": argv[2].split(","),
                                             "trials": int(argv[3]) if len(argv) > 3 else None}, dedup=False)
    elif cmd == "scheduler":
        if argv[1] == "run":
            if "--worker" in argv:
                sch.worker = int(argv[argv.index("--worker") + 1])
            out = {"jobs_done": sch.loop(until_empty="--until-empty" in argv)}
        elif argv[1] == "helpers":                     # temporary extra workers; removed when the CPU work is done
            from agents.doctor import Doctor
            n = int(argv[2]) if len(argv) > 2 else 2
            with db.tx() as c:
                c.execute("INSERT INTO meta(key, value) VALUES ('helpers', ?) ON CONFLICT(key) DO UPDATE SET "
                          "value=excluded.value", (str(n),))
            out = {"helpers": n, "started": Doctor(s, db).ensure_helpers()}
        elif argv[1] in ("start", "resume"):
            sch.set_state("running")
        elif argv[1] in ("pause", "stop"):
            sch.set_state("paused" if argv[1] == "pause" else "stopped")
        out = out or {"state": sch.state(), "jobs": db.query("SELECT status, COUNT(*) n FROM jobs GROUP BY status")}
    elif cmd == "data" and argv[1] == "update":
        from xr.data import mt5_feed
        from xr.data.store import Store
        out = mt5_feed.update(Store(s.path("historical")), argv[2].split(",") if len(argv) > 2 else
                              ["M1", "M15", "H1", "H4", "D1"])
    elif cmd == "skills":
        from agents.skills import SkillAgent
        sk = SkillAgent(s, db)
        q = sk.ensure_coverage()["queued"] if "--queue" in argv else 0
        out = {"queued": q, "skills": [f"L{x['level']} {x['skill']}: {x['status']}" for x in sk.audit()["skills"]],
               "doc": "docs/TRADING_SKILLS.md"}
    elif cmd == "doctor":
        from agents.doctor import Doctor
        out = Doctor(s, db, fix="--no-fix" not in argv).run(tests="--no-tests" not in argv)
    elif cmd == "methods":
        from agents.method_agent import MethodAgent
        r = MethodAgent(s, db).learn()
        out = {"videos": r["videos"], "channels": r["channels"], "workflow": r["workflow"],
               "top": [f"{x['method']} {x['videos_pct']}%" for x in r["methods"][:12]], "doc": "docs/ANALYSIS_METHODS.md"}
    elif cmd == "analyze":
        from agents.analyst_agent import AnalystAgent
        r = AnalystAgent(s, db).analyze(recent="--quick" not in argv)
        out = {"regime": r["regime"], "setups": r["setups"], "report": r["path"],
               "top_fit": [{k: e.get(k) for k in ("family", "tf", "verdict", "regime_fit_score", "recent_120d")}
                           for e in r["top_fit"]]}
    elif cmd == "context":                         # calendar, yields, COT, synthetic DXY (public data, read-only)
        from xr.data.context import build_all
        out = build_all(s.root)
    elif cmd == "regime":                          # agent 13: regime labels, ODD router, meta-label, lucky tests
        from agents.regime_lab import RegimeLab
        runs = int(argv[argv.index("--runs") + 1]) if "--runs" in argv else 100
        r = RegimeLab(s, db).run(random_top=0 if "--no-random" in argv else 3, runs=runs)
        out = {"candidates": len(r["candidates"]), "router_stages": r["router_stages"], "doc": "docs/REGIME_LAB.md"}
    elif cmd == "proof":                           # agent 14: statistical edge proof (Step 2)
        from agents.proof_agent import ProofAgent
        r = ProofAgent(s, db).run()
        out = {"proven": r["proven"], "pbo": r["pbo"], "stopped": {x["strategy"]: x["stopped_at"] for x in r["results"]},
               "doc": "docs/EDGE_PROOF.md"}
    elif cmd == "nestedwf":                        # Step 4: `nestedwf FAMILY TF` now, or `nestedwf --queue N` top-N jobs
        from agents.walkforward_agent import WalkForwardAgent
        if "--queue" in argv:
            from agents.regime_lab import RegimeLab
            from agents.scheduler import Scheduler
            n = int(argv[argv.index("--queue") + 1])
            sch = Scheduler(s, db)
            cands = RegimeLab(s, db).candidates()[:n]
            out = {"queued": [sch.enqueue("walkforward", {"family": c["family"], "tf": c["tf"]}) for c in cands]}
        else:
            out = WalkForwardAgent(s, db).run(argv[1], argv[2], int(argv[3]) if len(argv) > 3 else None)
    elif cmd == "papertrade":                      # Step 11: paper only; DEMO needs execution/demo_broker + approval
        from agents.trader_agent import run_paper
        out = run_paper(s, db, int(argv[argv.index("--cycles") + 1]) if "--cycles" in argv else None)
    elif cmd == "demotrade":                       # 2026-12-10 operator: DEMO account only (execution/demo_broker guards)
        from agents.trader_agent import run_demo
        out = run_demo(s, db, int(argv[argv.index("--cycles") + 1]) if "--cycles" in argv else None)
    elif cmd == "personaltrade":                   # operator 2026-12-13: [PERSONAL SETUP] daily-open rule, DEMO only
        from agents.personal_setup import run_personal
        out = run_personal(s, int(argv[argv.index("--cycles") + 1]) if "--cycles" in argv else None)
    elif cmd == "demo":                            # operator controls for the DEMO trader (EMERGENCY_STOP is shared)
        import subprocess
        ctl = s.root / "control"
        ctl.mkdir(exist_ok=True)
        sub = argv[1] if len(argv) > 1 else "status"
        if sub == "pause":
            (ctl / "DEMO_PAUSE").write_text("paused by operator" + chr(10))
        elif sub == "resume":
            for f in ("DEMO_PAUSE", "DEMO_STOP"):
                (ctl / f).unlink(missing_ok=True)
            subprocess.run(["schtasks", "/run", "/tn", "XAU_AI_DemoTrader"], capture_output=True)
        elif sub == "stop":
            (ctl / "DEMO_STOP").write_text("stopped by operator" + chr(10))
        st = db.query("SELECT state_json, updated_utc FROM trader_state WHERE mode='demo'")
        state = json.loads(st[0]["state_json"]) if st else {}
        out = {"controls": {f: (ctl / f).exists() for f in ("DEMO_PAUSE", "DEMO_STOP", "EMERGENCY_STOP")},
               **{k: state.get(k) for k in ("status", "heartbeat_utc", "pid", "last_m15", "feed", "guard", "account",
                                            "virtual")},
               "open_orders": [r["client_id"] for r in db.query("SELECT client_id FROM orders WHERE mode='demo' AND "
                                                                 "status = 'open'")],
               "uncertain_orders": [r["client_id"] for r in db.query(
                   "SELECT client_id FROM orders WHERE mode='demo' AND status IN ('unknown','submitted')")]}
    elif cmd == "paper":                           # operator controls for the continuous paper trader
        import subprocess
        ctl = s.root / "control"
        ctl.mkdir(exist_ok=True)
        sub = argv[1] if len(argv) > 1 else "status"
        if sub == "pause":
            (ctl / "PAPER_PAUSE").write_text("paused by operator" + chr(10))
        elif sub == "resume":
            for f in ("PAPER_PAUSE", "PAPER_STOP"):
                (ctl / f).unlink(missing_ok=True)
            subprocess.run(["schtasks", "/run", "/tn", "XAU_AI_PaperTrader"], capture_output=True)
        elif sub == "stop":
            (ctl / "PAPER_STOP").write_text("stopped by operator" + chr(10))
        elif sub == "emergency" and len(argv) > 2:
            if argv[2] == "on":
                (ctl / "EMERGENCY_STOP").write_text("emergency stop by operator" + chr(10))
            else:
                (ctl / "EMERGENCY_STOP").unlink(missing_ok=True)
        elif sub == "resolve" and len(argv) > 2:
            from agents.trader_agent import TraderAgent
            ok = TraderAgent(s, db, None, None, __import__("xr.risk", fromlist=["x"]).RiskEngine(
                s, json.loads((s.root / "data" / "context" / "broker_spec.json").read_text()), db, mode="paper"), None).resolve(
                argv[2], " ".join(argv[3:]) or "operator resolved")
            print(json.dumps({"resolved": ok}))
        st = db.query("SELECT state_json, updated_utc FROM trader_state WHERE mode='paper'")
        state = json.loads(st[0]["state_json"]) if st else {}
        out = {"controls": {f: (ctl / f).exists() for f in ("PAPER_PAUSE", "PAPER_STOP", "EMERGENCY_STOP")},
               "status": state.get("status"), "heartbeat_utc": state.get("heartbeat_utc"), "pid": state.get("pid"),
               "last_m15": state.get("last_m15"), "feed": state.get("feed"), "account": state.get("account"),
               "gap_uncertain": state.get("gap_uncertain"),
               "uncertain_orders": [r["client_id"] for r in db.query(
                   "SELECT client_id FROM orders WHERE mode='paper' AND status IN ('unknown','submitted')")]}
    elif cmd == "trader-status":
        from xr.status import trader_status
        out = trader_status(s, db)
    elif cmd == "fullbackup":
        from xr import backup
        b = backup.full_backup(s.root, db, include_history="--history" in argv)
        out = {"backup": str(b), "restore_test": backup.restore_test(b)}
    elif cmd == "review":
        from agents.trader_agent import TraderAgent
        out = TraderAgent(s, db, None, None, None, None).review()
    elif cmd == "dashboard":
        import subprocess
        return subprocess.call([sys.executable, "-m", "streamlit", "run", str(s.root / "dashboard" / "app.py"),
                                "--server.port", "8502", "--server.headless", "true"])
    else:
        print(__doc__)
        return 1
    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
