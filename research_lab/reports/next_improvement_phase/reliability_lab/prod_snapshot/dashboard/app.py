"""Local Streamlit dashboard (read-mostly).  Start:  python -m streamlit run dashboard/app.py --server.port 8502"""

import json
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from agents.decision_agent import DecisionAgent  # noqa: E402
from agents.data_agent import DataAgent  # noqa: E402
from agents.scheduler import Scheduler  # noqa: E402
from strategies import library  # noqa: E402
from xr import config, resources  # noqa: E402
from xr.db import DB  # noqa: E402
from xr.metrics import yearly_table  # noqa: E402

st.set_page_config("XAUUSD AI Research", layout="wide")
S = config.load()
db = DB(S.path("database"))
dec, sch = DecisionAgent(S, db), Scheduler(S, db)
c = db.counts()
passed = db.query("SELECT COUNT(*) n FROM (SELECT 1 FROM validations WHERE json_extract(detail_json,'$.vid') IS NOT "
                  "NULL GROUP BY json_extract(detail_json,'$.vid') HAVING MIN(passed)=1)")[0]["n"]
last_job = db.query("SELECT kind, finished_utc FROM jobs WHERE status='done' ORDER BY id DESC LIMIT 1")
st.title("XAUUSD AI Research (research only - LIVE_TRADING = false)")
k = st.columns(7)
for col, (label, val) in zip(k, [("Videos", c.get("videos", 0)), ("Strategies", c.get("strategies", 0)),
                                 ("Backtest runs", c.get("backtest_runs", 0)),
                                 ("Optimisation trials", c.get("optimization_trials", 0)), ("Passed validation", passed),
                                 ("Failed", c.get("failed_strategies", 0)),
                                 ("Last job", f"{last_job[0]['kind']} {last_job[0]['finished_utc']}" if last_job else "-")]):
    col.metric(label, val)

tabs = st.tabs(["System", "Data", "Videos", "Strategies", "Backtests", "Optimisation", "Validation", "Leaderboard",
                "Failed", "Monthly", "Equity / DD", "Trades", "Logs", "Reports", "Config", "Market analysis",
                "Trader / health"])
with tabs[0]:
    st.json(resources.snapshot(str(ROOT)))
    hl = ROOT / "reports" / "health" / "health_latest.md"
    if hl.exists():
        st.markdown(hl.read_text(encoding="utf-8"))                # Agent 11 doctor, every 30 min
    st.write("Scheduler state:", sch.state())
    a, b, cc, d = st.columns(4)
    if a.button("Start"):
        sch.set_state("running")
    if b.button("Pause"):
        sch.set_state("paused")
    if cc.button("Resume"):
        sch.set_state("running")
    if d.button("Stop"):
        sch.set_state("stopped")
    st.dataframe(pd.DataFrame(db.query("SELECT id, kind, status, attempts, created_utc, finished_utc, error FROM jobs "
                                       "ORDER BY id DESC LIMIT 100")))
with tabs[1]:
    st.json(DataAgent(S, db).coverage())
    q = ROOT / "reports" / "data_quality.md"
    if q.exists():
        st.markdown(q.read_text(encoding="utf-8"))
with tabs[2]:
    st.dataframe(pd.DataFrame(db.query("SELECT video_id, title, channel, family, status, duration_s, added_utc "
                                       "FROM videos ORDER BY id DESC")))
    url = st.text_input("Add YouTube URL (queued for the scheduler)")
    if st.button("Queue video") and url:
        st.write("job", sch.enqueue("video", {"url": url}))
with tabs[3]:
    st.write({k: v for k, v in library.CATEGORIES.items()})
    st.dataframe(pd.DataFrame(db.query("SELECT s.name, s.family, s.origin, v.version, v.missing_rules_json, "
                                       "v.code_ref FROM strategies s JOIN strategy_versions v ON v.strategy_id=s.id")))
with tabs[4]:
    runs = pd.DataFrame(db.query("SELECT id, split, status, config_json, metrics_json, started_utc FROM backtest_runs "
                                 "ORDER BY id DESC LIMIT 300"))
    st.dataframe(runs)
    fam = st.selectbox("Family", sorted(library.FAMILIES))
    tf = st.selectbox("Timeframe", ["M15", "H1", "H4", "M5"])
    if st.button("Queue optimise + validate"):
        st.write("job", sch.enqueue("optimize", {"family": fam, "tf": tf}))
with tabs[5]:
    st.dataframe(pd.DataFrame(db.query("SELECT study, trial, params_json, value, run_id FROM optimization_trials "
                                       "ORDER BY id DESC LIMIT 500")))
with tabs[6]:
    st.dataframe(pd.DataFrame(db.query("SELECT check_name, passed, detail_json, added_utc FROM validations "
                                       "ORDER BY id DESC LIMIT 500")))
with tabs[7]:
    st.dataframe(pd.DataFrame(dec.leaderboard()))
with tabs[8]:
    st.dataframe(pd.DataFrame(dec.failures()))
run_ids = [r["id"] for r in db.query("SELECT id FROM backtest_runs WHERE status='done' ORDER BY id DESC LIMIT 200")]
sel = st.sidebar.selectbox("Run for charts / trades", run_ids) if run_ids else None
tr = pd.DataFrame(db.query("SELECT * FROM trades WHERE run_id=?", (sel,))) if sel else pd.DataFrame()
if not tr.empty:
    tr["exit_utc"] = pd.to_datetime(tr.exit_utc, format="ISO8601")
    tr = tr.sort_values("exit_utc")
    eq = S["account"]["start_balance"] + tr.pnl_usd.cumsum()
with tabs[9]:
    if not tr.empty:
        st.bar_chart(tr.groupby(tr.exit_utc.dt.strftime("%Y-%m")).pnl_usd.sum())
        st.dataframe(pd.DataFrame(yearly_table(tr.rename(columns={"r_multiple": "r"}),
                                               S["account"]["start_balance"])))
with tabs[10]:
    if not tr.empty:
        st.line_chart(pd.DataFrame({"equity": eq.values}, index=tr.exit_utc))
        st.area_chart(pd.DataFrame({"drawdown": (eq.cummax() - eq).values}, index=tr.exit_utc))
with tabs[11]:
    st.dataframe(tr)
with tabs[12]:
    st.dataframe(pd.DataFrame(db.query("SELECT * FROM agent_logs ORDER BY id DESC LIMIT 500")))
with tabs[13]:
    if st.button("Generate report now"):
        st.write(dec.report("daily"))
    for r in db.query("SELECT kind, path, summary, added_utc FROM reports ORDER BY id DESC LIMIT 20"):
        with st.expander(f"{r['added_utc']} {r['kind']} - {r['summary']}"):
            p = Path(r["path"])
            st.markdown(p.read_text(encoding="utf-8") if p.exists() else "(file missing)")
with tabs[14]:
    st.code((ROOT / "config" / "settings.toml").read_text(encoding="utf-8"), language="toml")
with tabs[15]:
    st.caption("Agent 9 - research only, not a trade instruction. Refresh data first: python main.py data update")
    if st.button("Analyse market now"):
        from agents.analyst_agent import AnalystAgent
        st.markdown(Path(AnalystAgent(S, db).analyze()["path"]).read_text(encoding="utf-8"))
    a_ = db.query("SELECT path FROM reports WHERE kind='analysis' ORDER BY id DESC LIMIT 1")
    if a_ and Path(a_[0]["path"]).exists():
        st.markdown(Path(a_[0]["path"]).read_text(encoding="utf-8"))
with tabs[16]:
    from xr.status import trader_status
    ts_ = trader_status(S, db)
    st.caption(ts_["mode"] + " - nothing here is a trade instruction")
    k2 = st.columns(5)
    j_ = ts_["journal"]
    for col, (label, val) in zip(k2, [("Closed trades", j_.get("closed", 0)), ("Win rate", j_.get("win_rate", "-")),
                                      ("Expectancy R", j_.get("exp_r", "-")), ("P/L $", j_.get("pnl_usd", "-")),
                                      ("Max DD $", j_.get("max_dd_usd", "-"))]):
        col.metric(label, val)
    if ts_["emergency_stop"]:
        st.error("EMERGENCY_STOP is ON - no new trades")
    st.subheader("Last decision")
    st.json(ts_.get("last_decision", {}))
    st.subheader("Open positions")
    st.dataframe(pd.DataFrame(ts_["open_orders"]))
    st.subheader("Strategy health / risk / queue")
    st.json({"strategy_health": ts_["strategy_health"], "risk_events_24h": ts_["risk_events_24h"],
             "missed_signals": ts_["missed_signals"], "queue": ts_["queue"], "account_state": ts_["account_state"]})
    st.subheader("Errors (24 h)")
    st.dataframe(pd.DataFrame(ts_["errors_24h"]))
