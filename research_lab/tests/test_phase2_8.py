"""Phases 2-8 tests on SYNTHETIC data (a seeded random walk generated here - never real prices)."""

import json

import numpy as np
import pandas as pd
import pytest

from agents.analyst_agent import AnalystAgent
from agents.backtest_agent import BacktestAgent
from agents.decision_agent import DecisionAgent
from agents.development_agent import DevelopmentAgent
from agents.extraction_agent import ExtractionAgent, extract
from agents.optimization_agent import OptimizationAgent
from agents.scheduler import Scheduler
from agents.validation_agent import ValidationAgent, monte_carlo
from agents.video_agent import VideoAgent, classify, video_id
from strategies import library
from xr import config, local_ai
from xr.data.store import Store
from xr.db import DB
from xr.metrics import summary, yearly_table


def walk(start, minutes, seed=3):
    rng = np.random.default_rng(seed)
    t = pd.date_range(start, periods=minutes, freq="1min", tz="UTC")
    t = t[t.dayofweek < 5]
    c = 1800 + np.cumsum(rng.normal(0, 0.35, len(t)))
    o = np.concatenate([[c[0]], c[:-1]])
    h = np.maximum(o, c) + rng.uniform(0, 0.4, len(t))
    l = np.minimum(o, c) - rng.uniform(0, 0.4, len(t))
    return pd.DataFrame({"time": t, "open": o, "high": h, "low": l, "close": c, "tick_volume": 50, "spread": 20,
                         "real_volume": 0})


def resample(m1, rule):
    g = m1.set_index("time").resample(rule, label="left", closed="left")
    df = g.agg({"open": "first", "high": "max", "low": "min", "close": "last", "tick_volume": "sum",
                "spread": "min", "real_volume": "sum"}).dropna().reset_index()
    return df


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    root = tmp_path_factory.mktemp("xr")
    raw = config.load().raw
    raw = {**raw, "paths": {**raw["paths"], "historical": "hist", "database": "db.sqlite3", "reports": "reports"},
           "splits": {"train": ["2021-01-04", "2021-02-15"], "validation": ["2021-02-15", "2021-03-08"],
                      "oos": ["2021-03-08", "2021-03-31"], "forward": ["2021-03-31", "2100-01-01"]},
           "validation": {**raw["validation"], "mc_runs": 50, "min_trades_train": 5},
           "optimization": {**raw["optimization"], "min_trades": 5}}
    config.validate(raw)
    s = config.Settings(raw, root)
    m1 = walk("2021-01-04", 60 * 1440)
    st = Store(s.path("historical"))
    for tf, rule in (("M1", None), ("M15", "15min"), ("H1", "60min"), ("H4", "240min")):
        st.write_year(tf, 2021, m1 if rule is None else resample(m1, rule))
    db = DB(s.path("database"))
    return s, db, st


def test_every_family_has_no_look_ahead(env):
    s, db, st = env
    h1 = st.read("H1")
    cut = len(h1) - 40
    for fam in list(library.FAMILIES) + ["mtf:ema_cross", "hybrid:ema_cross+rsi_reversion"]:
        p = {**library.DEFAULTS.get(fam.split(":")[-1].split("+")[0]), "htf_min": 240}
        full, _ = library.signals(h1, fam, p, "H1")
        part, _ = library.signals(h1.iloc[:cut].reset_index(drop=True), fam, p, "H1")
        assert (full.iloc[:cut].to_numpy() == part.to_numpy()).all(), fam


def test_orders_have_stops_on_the_right_side_and_invalid_configs_are_rejected(env):
    h1 = env[2].read("H1")
    for fam, p in library.DEFAULTS.items():
        for o in library.generate(h1, fam, p, "H1"):
            assert (o.target - o.stop) * o.direction > 0 and o.expire > o.time
    assert library.validate_params("ema_cross", {**library.DEFAULTS["ema_cross"], "fast": 60, "slow": 20})
    with pytest.raises(ValueError):
        library.generate(h1, "ema_cross", {**library.DEFAULTS["ema_cross"], "rr": -1}, "H1")


def test_backtest_runs_stores_trades_and_reuses_identical_config(env):
    s, db, st = env
    bt = BacktestAgent(s, db, st)
    r1 = bt.run("ema_cross", {}, "H1", "2021-01-04", "2021-03-01")
    assert r1["metrics"]["trades"] > 0 and not r1["reused"]
    assert db.query("SELECT COUNT(*) n FROM trades WHERE run_id=?", (r1["run_id"],))[0]["n"] == r1["metrics"]["trades"]
    assert bt.run("ema_cross", {}, "H1", "2021-01-04", "2021-03-01")["reused"]
    worse = bt.run("ema_cross", {}, "H1", "2021-01-04", "2021-03-01", spread_mult=3, slip_mult=3)["metrics"]
    assert worse["net_profit"] < r1["metrics"]["net_profit"]                     # costs really bite


def test_metrics_on_known_trades():
    tr = pd.DataFrame({"entry_utc": pd.to_datetime(["2021-01-05", "2021-01-06", "2021-02-01"], utc=True),
                       "exit_utc": pd.to_datetime(["2021-01-05 05:00", "2021-01-06 05:00", "2021-02-01 05:00"],
                                                  utc=True), "pnl_usd": [10.0, -5.0, 5.0], "r": [2.0, -1.0, 1.0]})
    m = summary(tr, 100)
    assert m["net_profit"] == 10 and m["profit_factor"] == 3 and m["win_rate"] == pytest.approx(66.67)
    assert m["max_dd_usd"] == 5 and m["max_consec_losses"] == 1 and m["expectancy_r"] == pytest.approx(0.6667, 1e-3)
    assert yearly_table(tr, 100)[0]["end"] == 110
    assert monte_carlo(tr.pnl_usd.to_numpy(), 100, 30)["p50_net"] is not None


def test_optimisation_records_trials_and_validation_records_checks(env):
    s, db, st = env
    bt = BacktestAgent(s, db, st)
    o = OptimizationAgent(s, db, bt).optimize("ema_cross", "H1", n_trials=3)
    assert o["trials"] == 3 and db.counts()["optimization_trials"] >= 3
    v = ValidationAgent(s, db, bt).validate("ema_cross", o["best_params"] or {}, "H1", stability_samples=1)
    assert set(v["checks"]) >= {"pf_oos", "walk_forward_years", "monte_carlo", "cost_stress", "parameter_stability"}
    assert db.counts()["validations"] >= len(v["checks"])
    if not v["passed"]:
        assert db.counts()["failed_strategies"] >= 1


def test_video_extraction_development_chain(env, tmp_path):
    s, db, _ = env
    assert video_id("https://youtu.be/Wcf1TZovQx8?si=x") == "Wcf1TZovQx8"
    f = tmp_path / "rsi_talk.txt"
    f.write_text("Use the RSI 14 on the 15 minute chart. Enter a buy when RSI crosses above 30. Place your stop loss "
                 "below the swing low. Take profit at 1:2.", encoding="utf-8")
    v = VideoAgent(s, db).add_file(f)
    assert v["family"] == "indicator" and classify("order block and fvg liquidity") == "ict_smc"
    ex = ExtractionAgent(s, db).run(v["video_id"], use_ai=False)
    assert "rsi_reversion" in ex["candidate_families"] and "entry" not in ex["missing"]
    vid = db.query("SELECT id FROM strategy_versions ORDER BY id DESC LIMIT 1")[0]["id"]
    cfg = DevelopmentAgent(s, db).build(vid, timeframes=("H1",))
    assert cfg[0]["status"] == "ready" and cfg[0]["family"] == "rsi_reversion"
    assert "session" in extract("nothing about times here, just buy", use_ai=False)["missing"]
    assert DevelopmentAgent(s, db).register_library() == len(library.FAMILIES)


def test_decision_report_and_scheduler_controls(env):
    s, db, st = env
    sch = Scheduler(s, db)
    sch.agents["optimize"].bt.store = st
    sch.agents["validate"].bt.store = st
    j = sch.enqueue("report", {"kind": "daily"})
    assert sch.enqueue("report", {"kind": "daily"}) == j                      # dedup
    with db.tx() as c:
        c.execute("UPDATE jobs SET status='running' WHERE id=?", (j,))
    assert sch.recover() == 1                                                 # interrupted job re-queued
    r = sch.step()
    assert r["kind"] == "report" and r["result"].endswith(".md")
    bad = sch.enqueue("nonsense", {})
    sch.step()
    sch.step()
    assert db.query("SELECT status FROM jobs WHERE id=?", (bad,))[0]["status"] == "failed"
    for st_ in ("paused", "running", "stopped"):
        sch.set_state(st_)
        assert sch.state() == st_
    assert sch.loop(max_jobs=5) == 0                                          # stopped -> loop starts, queue empty
    lb = DecisionAgent(s, db).leaderboard()
    assert isinstance(lb, list)


def test_local_ai_is_optional():
    assert local_ai.ask("hi") is None or isinstance(local_ai.ask("hi"), str)
    spec = extract("Buy when EMA 20 crosses EMA 50. Stop loss below the low.", use_ai=True)
    assert "ai_draft" in spec                                                 # fallback text when Ollama is absent


def test_video_job_waits_for_internet_instead_of_failing(env, monkeypatch):
    import agents.video_agent as va
    s, db, _ = env
    sch = Scheduler(s, db)
    monkeypatch.setattr(va, "fetch_transcript", lambda vid: (None, "ConnectionError"))
    monkeypatch.setattr("time.sleep", lambda *_: None)
    j = sch.enqueue("video", {"url": "https://youtu.be/AAAAAAAAAAA"})
    r = sch.step()
    assert r.get("waiting") == "internet"
    row = db.query("SELECT status, attempts FROM jobs WHERE id=?", (j,))[0]
    assert row["status"] == "queued" and row["attempts"] == 0
    assert not db.query("SELECT 1 FROM videos WHERE video_id='AAAAAAAAAAA'")      # nothing stored while offline
    with db.tx() as c:
        c.execute("UPDATE jobs SET status='done' WHERE id=?", (j,))


def test_failed_validation_is_never_counted_as_passed(env):
    s, db, st = env
    v = ValidationAgent(s, db, BacktestAgent(s, db, st)).validate("sr_bounce", {}, "H1", stability_samples=1)
    vid = db.query("SELECT json_extract(detail_json,'$.vid') v FROM validations ORDER BY id DESC LIMIT 1")[0]["v"]
    ok = db.query("SELECT MIN(passed) m FROM validations WHERE json_extract(detail_json,'$.vid')=?", (vid,))[0]["m"]
    assert bool(ok) == v["passed"]
    lb = [r for r in DecisionAgent(s, db).leaderboard() if r["family"] == "sr_bounce"]
    assert all(r["passed_validation"] == v["passed"] for r in lb)


def test_analyst_reads_regime_knowledge_and_setups(env, monkeypatch):
    s, db, st = env
    last = st.read("H1").time.iat[-1]
    monkeypatch.setattr(pd.Timestamp, "now", classmethod(lambda cls, tz=None: last + pd.Timedelta(hours=1)))
    bt = BacktestAgent(s, db, st)
    bt.run("ema_cross", {}, "H1", *s["splits"]["validation"], split="validation")
    an = AnalystAgent(s, db, bt)
    r = an.analyze(recent=False)
    assert r["regime"]["h4_trend"] in ("UP", "DOWN", "RANGE") and r["regime"]["volatility"] in ("low", "mid", "high")
    assert r["knowledge_size"] >= 1 and any(e["family"] == "ema_cross" for e in r["top_fit"] + an.knowledge())
    for x in r["setups"]:                                   # every setup has a protective stop on the right side
        sign = 1 if x["direction"] == "BUY" else -1
        assert (x["target"] - x["stop"]) * sign > 0
    assert open(r["path"], encoding="utf-8").read().startswith("# Market analysis")


def test_scheduler_analyze_job_runs_first_and_survives_mt5_absence(env, monkeypatch):
    import xr.data.mt5_feed as feed
    s, db, st = env
    last = st.read("H1").time.iat[-1]
    monkeypatch.setattr(pd.Timestamp, "now", classmethod(lambda cls, tz=None: last + pd.Timedelta(hours=1)))
    monkeypatch.setattr(feed, "update", lambda *a, **k: (_ for _ in ()).throw(ImportError("no MT5")))
    sch = Scheduler(s, db)
    sch.agents["optimize"].bt.store = st
    sch.enqueue("report", {"kind": "daily", "x": 1})
    sch.enqueue("analyze", {"slot": "test"})
    r = sch.step()
    assert r["kind"] == "analyze" and r["result"]["data"] == {"error": "ImportError"}
    assert r["result"]["report"].endswith(".md")
    sch.step()


def test_method_learner_and_playbook(env, monkeypatch):
    from agents import playbook
    from agents.method_agent import MethodAgent, analyse_text
    s, db, st = env
    a = analyse_text("On the daily chart gold is in an uptrend making higher highs. Support at 2650, resistance 2700. "
                     "Liquidity above equal highs. Wait for a bullish engulfing on the 15 minute chart, stop loss "
                     "below 2640, target 2700. Subscribe to my channel.")
    assert {"higher_timeframe_bias", "market_structure", "support_resistance", "liquidity", "candlestick_confirmation",
            "lower_tf_entry", "stop_loss_placement", "targets_rr"} <= set(a) and "trendline_channel" not in a
    db.insert("videos", video_id="TESTMETHOD1", url="x", title="t", channel="c", status="transcribed", added_utc="x")
    db.insert("transcripts", video_id="TESTMETHOD1", source="test", text="daily chart support resistance liquidity "
              "sweep at 2650 then entry on 5 minute with stop loss and target 2700.", words=20, added_utc="x")
    r = MethodAgent(s, db).learn()
    assert r["videos"] >= 1 and (s.root / "knowledge" / "analysis_methods.json").exists()
    last = st.read("H1").time.iat[-1]
    stats = playbook.level_stats(st, s.root / "knowledge" / "level_stats_test.json")
    pb = playbook.run(st, last + pd.Timedelta(hours=1), stats)
    assert "error" not in pb and pb["1_context"]["bias"] in ("BULLISH", "BEARISH", "NEUTRAL / range")
    for p in pb["7_plans"]:                                   # stops always on the protective side of the entry
        assert (p["entry"] - p["sl"]) * (1 if p["plan"].startswith("BUY") else -1) > 0


def test_doctor_heals_transient_failures_parks_bugs_and_backs_up(env, monkeypatch):
    from agents.doctor import Doctor
    s, db, st = env
    t1 = db.insert("jobs", kind="optimize", payload_json='{"family":"x1"}', status="failed", created_utc="x",
                   error="OperationalError: database is locked")
    t2 = db.insert("jobs", kind="optimize", payload_json='{"family":"x2"}', status="failed", created_utc="x",
                   error="KeyError: 'n'")
    d = Doctor(s, db)
    monkeypatch.setattr(d, "start_scheduler", lambda: None)
    monkeypatch.setattr(d, "_scheduler_pids", lambda: [])
    r = d.run(tests=False)
    st_ = {x["id"]: x["status"] for x in db.query("SELECT id, status FROM jobs WHERE id IN (?, ?)", (t1, t2))}
    assert st_[t1] == "queued" and st_[t2] == "failed"                  # transient healed, code bug parked
    assert any(b["job"] == t2 for b in r["bugs"])
    assert list((s.path("database").parent / "backups").glob("research_*.sqlite3"))
    assert (s.path("reports") / "health" / "health_latest.md").exists()
    with db.tx() as c:
        c.execute("UPDATE jobs SET status='done' WHERE id IN (?, ?)", (t1, t2))


def test_skill_curriculum_refs_exist_and_coverage_queues_missing_work(env):
    from agents.skills import SKILLS, SkillAgent
    s, db, _ = env
    a = SkillAgent(s, db).audit()
    assert len(a["skills"]) == len(SKILLS) and not [x for x in a["skills"] if x["missing"]]
    levels = sorted({x["level"] for x in a["skills"]})
    assert levels[0] == 1 and levels[-1] >= 14                                 # bottom to top
    SkillAgent(s, db).ensure_coverage()
    assert SkillAgent(s, db).ensure_coverage()["queued"] == 0                   # idempotent: nothing duplicated
    have = {(json.loads(r["payload_json"]).get("family"), json.loads(r["payload_json"]).get("tf"))
            for r in db.query("SELECT payload_json FROM jobs WHERE kind='optimize'")}
    assert all((f, tf) in have for f in library.FAMILIES for tf in ("H1", "M15", "H4"))   # nothing forgotten
    with db.tx() as c:
        c.execute("UPDATE jobs SET status='done' WHERE status='queued'")


def test_stt_text_cleanup():
    from agents.video_agent import clean_stt
    assert clean_stt("support at 3 6 0 0 and 3.6.00, the goal chart") == "support at 3600 and 3600, the gold chart"


def _bars(path):
    """M1 bars from a list of (open, high, low, close); spread 0 (floor 0.2 applies)."""
    t = pd.date_range("2024-01-02 10:00", periods=len(path), freq="1min", tz="UTC")
    o, h, l, c = zip(*path)
    return pd.DataFrame({"time": t, "open": o, "high": h, "low": l, "close": c, "spread": 0})


def test_engine_trade_management_breakeven_trail_partial():
    from xr.engine import Costs, Order, simulate
    k = Costs(spread_floor=0.0, slippage_entry=0.0, slippage_stop=0.0)
    path = [(100, 100, 100, 100), (100, 103, 99.5, 102), (102, 102.5, 99, 99), (99, 99, 97, 97)]
    m1 = _bars(path)
    t0 = m1.time.iat[0]
    base = simulate([Order(t0, 1, 98.0)], m1, k)[0]                    # unmanaged: SL at 98
    assert base.reason == "SL" and base.exit == 98.0
    be = simulate([Order(t0, 1, 98.0, be_r=1.0)], m1, k)[0]            # +2 reached in bar 1 -> stop 100 from bar 2
    assert be.reason == "BE" and be.exit == 100.0 and be.r() == 0.0
    tr = simulate([Order(t0, 1, 98.0, trail_r=1.0)], m1, k)[0]         # best 103 -> stop 101
    assert tr.reason == "TRAIL" and tr.exit == 101.0
    pa = simulate([Order(t0, 1, 98.0, partial_r=1.0, partial_frac=0.5)], m1, k)[0]   # half at 102, half SL 98
    assert pa.extra["partial_exit"] == 102.0 and pa.reason == "SL" and abs(pa.r() - 0.0) < 1e-9
    sh = simulate([Order(t0, -1, 102.0, be_r=1.0)], _bars([(100, 100, 100, 100), (100, 100.5, 97.5, 98),
                                                           (98, 101, 98, 101)]), k)[0]
    assert sh.reason == "BE" and sh.exit == 100.0
    # the stop that is moved inside a bar is not used in that same bar (conservative, no intrabar ordering guess)
    same = simulate([Order(t0, 1, 98.0, trail_r=0.5)], _bars([(100, 100, 100, 100), (100, 103, 98.5, 99)]), k)[0]
    assert same.reason == "EXPIRE"


def test_generate_passes_trade_management_only_when_set():
    df = _bars([(100 + i % 7, 101 + i % 7, 99 + i % 7, 100 + (i + 1) % 7) for i in range(400)])
    df["tick_volume"] = 100
    p = {**library.DEFAULTS["ema_cross"], "fast": 5, "slow": 20}
    o1 = library.generate(df, "ema_cross", p, "M1")
    o2 = library.generate(df, "ema_cross", {**p, "be_r": 1.0, "trail_r": 1.5}, "M1")
    assert o1 and all(o.be_r is None and o.trail_r is None for o in o1)
    assert all(o.be_r == 1.0 and o.trail_r == 1.5 for o in o2)


def test_manage_study_runs_all_variants_or_skips_without_edge(env):
    from agents.manage_study import VARIANTS, ManageStudy
    s, db, st = env
    ms = ManageStudy(s, db)
    p = {**library.DEFAULTS["ema_cross"], "fast": 5, "slow": 20}
    ms._m = lambda fam, prm, tf, split: {"trades": 10, "expectancy_r": 0.1 + 0.05 * ("trail_r" in prm),
                                         "profit_factor": 1.2, "max_dd_pct": 5, "net_profit": 1}
    r = ms.run("ema_cross", "H1", p)
    assert set(r["results"]) == set(VARIANTS) and r["better_all_splits"] == ["trail_1r", "trail_1.5r"]
    assert (s.root / "reports" / "research" / "manage" / "ema_cross_H1.md").exists()
    ms._m = lambda fam, prm, tf, split: {"trades": 10, "expectancy_r": -0.1}
    assert "skipped" in ms.run("ema_cross", "H1", p)
    real = ManageStudy(s, db)._m("ema_cross", {**p, "be_r": 1.0}, "H1", "train")   # real backtest path works
    assert "expectancy_r" in real


def test_helpers_take_cpu_work_only_never_steal_a_live_job_and_exit_when_done(env, monkeypatch):
    import msvcrt
    s, db, _ = env
    with db.tx() as c:
        c.execute("UPDATE jobs SET status='done' WHERE status IN ('queued','running')")
        c.execute("INSERT INTO meta(key, value) VALUES ('helpers','1') ON CONFLICT(key) DO UPDATE SET value='1'")
    h = Scheduler(s, db)
    h.worker = 1
    monkeypatch.setattr(h, "_execute", lambda kind, p: {"ran": kind})
    rep = h.enqueue("report", {"kind": "helper-test"})
    opt = h.enqueue("optimize", {"family": "ema_cross", "tf": "H4-helper-test"})
    r = h.step()
    assert r["kind"] == "optimize" and r["job"] == opt                    # helper skips non-CPU kinds
    assert h.step() == {}                                                 # the report is left to the main worker
    assert h.loop(until_empty=True) == 0                                  # nothing left -> helper exits by itself
    # a running job of a LIVE worker is never re-queued; a dead worker's job is
    with db.tx() as c:
        c.execute("UPDATE jobs SET status='running', worker=2 WHERE id=?", (rep,))
    main = Scheduler(s, db)
    lp = main.lock_path(2)
    lp.parent.mkdir(parents=True, exist_ok=True)
    with open(lp, "a+") as f:
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        assert main.recover() == 0 and db.query("SELECT status FROM jobs WHERE id=?", (rep,))[0]["status"] == "running"
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    assert main.recover() == 1 and db.query("SELECT status FROM jobs WHERE id=?", (rep,))[0]["status"] == "queued"
    with db.tx() as c:
        c.execute("UPDATE jobs SET status='done' WHERE id=?", (rep,))
        c.execute("UPDATE meta SET value='0' WHERE key='helpers'")
