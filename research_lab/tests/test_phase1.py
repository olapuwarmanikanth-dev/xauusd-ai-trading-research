"""Phase 1 tests. All market data here is SYNTHETIC (generated in the test), never real prices."""

import re
import sqlite3
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from xr import config, engine
from xr.clock import eu_dst_bounds_utc, server_to_utc
from xr.data import quality
from xr.data.importer import import_file
from xr.data.store import Store
from xr.db import DB
from xr.safety import FORBIDDEN_MT5_CALLS, SafetyError, assert_research_only

ROOT = Path(__file__).resolve().parents[1]


def synthetic_m1(start="2021-03-01 00:00", n=600, price=1800.0, step=0.1, server=False):
    t = pd.date_range(start, periods=n, freq="1min")
    c = price + np.arange(n) * step
    df = pd.DataFrame({"time": t, "open": c, "high": c + 0.5, "low": c - 0.5, "close": c + 0.05,
                       "tick_volume": 10, "spread": 20, "real_volume": 0})
    if not server:
        df["time"] = df.time.dt.tz_localize("UTC")
    return df


# ---------------- config / safety
def test_config_loads_and_is_research_only():
    s = config.load()
    assert s["safety"]["LIVE_TRADING"] is False
    assert_research_only(s)


@pytest.mark.parametrize("patch", [{"safety": {"LIVE_TRADING": True, "allow_broker_orders": False}},
                                   {"splits": {"train": ["2014-01-01", "2023-01-01"],
                                               "validation": ["2022-01-01", "2024-01-01"]}}])
def test_config_rejects_live_trading_and_overlapping_splits(patch):
    raw = config.load().raw | patch
    with pytest.raises(config.ConfigError):
        config.validate(raw)


def test_safety_guard_refuses_edited_settings():
    s = config.load()
    bad = config.Settings(s.raw | {"safety": {"LIVE_TRADING": True, "allow_broker_orders": False}}, s.root)
    with pytest.raises(SafetyError):
        assert_research_only(bad)


def test_no_order_code_anywhere_in_the_project():
    for f in list(ROOT.glob("xr/**/*.py")) + list(ROOT.glob("agents/*.py")) + [ROOT / "main.py"]:
        text = f.read_text(encoding="utf-8")
        if f.name == "safety.py":
            continue
        assert "order_send" not in text and "order_check" not in text and "positions_get" not in text, f
        if f.name != "mt5_feed.py":                      # the only module allowed to read bars from MT5
            assert "import MetaTrader5" not in text, f
        else:
            calls = set(re.findall(r"mt5\.(\w+)\(", text))
            assert calls <= {"initialize", "symbol_select", "copy_rates_from_pos", "symbol_info_tick", "last_error",
                             "shutdown", "symbol_info", "copy_ticks_range"}, calls   # all read-only


# ---------------- broker clock
def test_eu_dst_bounds_and_conversion():
    a, b = eu_dst_bounds_utc(2026)
    assert a == datetime(2026, 3, 29, 1) and b == datetime(2026, 10, 25, 1)
    server = pd.Series(pd.to_datetime(["2026-01-15 10:00", "2026-06-15 10:00", "2026-03-29 02:59",
                                       "2026-03-29 03:00"]))
    utc = server_to_utc(server)
    assert [x.strftime("%m-%d %H:%M") for x in utc] == ["01-15 08:00", "06-15 07:00", "03-29 00:59", "03-29 00:00"]


def test_clock_matches_the_trading_project_rule_on_sample_dates():
    """Same results as MyLwcProject's broker_clock (verified once by hand: winter +2, summer +3)."""
    s = pd.Series(pd.to_datetime(["2015-01-02 09:00", "2019-07-01 16:00", "2023-12-29 23:55"]))
    assert [x.hour for x in server_to_utc(s)] == [7, 13, 21]


# ---------------- database
def test_db_is_append_only_and_backs_up(tmp_path):
    db = DB(tmp_path / "r.sqlite3")
    rid = db.insert("backtest_runs", config_json={"a": 1}, config_hash="h", status="done", started_utc="x")
    with pytest.raises(sqlite3.DatabaseError):
        db.con.execute("DELETE FROM backtest_runs WHERE id=?", (rid,))
    b = db.backup(tmp_path / "bk")
    check = DB(b)
    assert b.exists() and check.counts()["backtest_runs"] == 1
    check.close()
    target = tmp_path / "r2.sqlite3"
    DB(target).close()
    DB.restore(b, target)
    restored = DB(target)
    assert restored.counts()["backtest_runs"] == 1
    restored.close()
    assert list(tmp_path.glob("r2.before_restore_*.sqlite3"))       # the old file was kept


# ---------------- store / importer / quality
def test_import_mt5_csv_converts_server_time_and_partitions_by_year(tmp_path):
    df = synthetic_m1("2020-12-31 23:00", n=300, server=True)          # crosses the year in SERVER time
    df["time_server_epoch"] = (df.time - pd.Timestamp("1970-01-01")) // pd.Timedelta(seconds=1)
    df["time_server"] = df.time.astype(str)
    df = df.rename(columns={"spread": "spread_points"})
    csv = tmp_path / "XAUUSD_M1.csv"
    df[["time_server_epoch", "time_server", "open", "high", "low", "close", "tick_volume", "spread_points",
        "real_volume"]].to_csv(csv, index=False)
    store, db = Store(tmp_path / "hist"), DB(tmp_path / "db.sqlite3")
    q = import_file(csv, "M1", "mt5_csv", store, db)
    got = store.read("M1")
    assert len(got) == 300 and got.time.iloc[0] == pd.Timestamp("2020-12-31 21:00", tz="UTC")
    assert store.years("M1") == [2020, 2021]                            # 21:00-01:59 UTC: both years
    assert q["bad_ohlc"] == 0 and db.counts()["datasets"] == 1


def test_quality_counts_problems_and_clean_drops_exact_duplicates():
    df = synthetic_m1(n=10)
    df = pd.concat([df, df.iloc[[3]]]).reset_index(drop=True)
    df.loc[5, "high"] = df.loc[5, "low"] - 1                           # broken bar
    q = quality.check(df.sort_values("time"), "M1")
    assert q["duplicates"] == 1 and q["bad_ohlc"] == 1
    cleaned, n = quality.clean(df)
    assert n == 1 and cleaned.time.is_monotonic_increasing


def test_store_reads_only_the_requested_range(tmp_path):
    st = Store(tmp_path)
    for y in (2020, 2021, 2022):
        st.write_year("H1", y, synthetic_m1(f"{y}-06-01", n=5))
    got = st.read("H1", "2021-01-01", "2022-01-01")
    assert set(got.time.dt.year) == {2021}


# ---------------- engine
def test_engine_long_target_and_short_stop_with_costs():
    m1 = synthetic_m1(n=200, step=0.1)                                 # rising market
    t0 = m1.time.iloc[10]
    buy = engine.Order(t0, 1, stop=m1.open.iloc[10] - 5, target=m1.open.iloc[10] + 5)
    sell = engine.Order(t0, -1, stop=m1.open.iloc[10] + 3)
    tr = engine.simulate([buy, sell], m1)
    assert tr[0].reason == "TP" and tr[0].entry == pytest.approx(m1.open.iloc[10] + 0.20 + 0.05)
    assert tr[1].reason == "SL" and tr[1].pnl_points() < -3
    f = engine.to_frame(tr)
    assert f.pnl_usd.iloc[0] == pytest.approx((tr[0].exit - tr[0].entry) * 100 * 0.01)


def test_engine_same_bar_sl_and_tp_counts_as_sl():
    m1 = synthetic_m1(n=50, step=0.0)
    m1.loc[20, ["high", "low"]] = [m1.open[20] + 50, m1.open[20] - 50]   # one huge bar touches both
    od = engine.Order(m1.time.iloc[10], 1, stop=m1.open.iloc[10] - 10, target=m1.open.iloc[10] + 10)
    assert engine.simulate([od], m1)[0].reason == "SL"


def test_engine_never_fills_before_the_decision_time():
    m1 = synthetic_m1(n=50)
    od = engine.Order(m1.time.iloc[5] + pd.Timedelta(seconds=30), 1, stop=1000.0)
    assert engine.simulate([od], m1)[0].entry_time == m1.time.iloc[6]


def test_no_control_characters_in_source():
    """Guards against broken escapes (a literal backspace instead of a regex word boundary, etc.)."""
    bad = [str(f) for d in ("agents", "strategies", "xr", "tests", "dashboard", "scripts")
           for f in (ROOT / d).rglob("*.py")
           if any(chr(c) in f.read_text(encoding="utf-8", errors="ignore") for c in range(1, 9))]
    assert not bad, bad
