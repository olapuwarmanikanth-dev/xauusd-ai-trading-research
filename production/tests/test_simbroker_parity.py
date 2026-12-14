"""Final paper execution parity (2026-12-07): SimBroker.bar() must fill SL / TP exactly like the validated backtest
(xr/engine.simulate, base Costs: slippage_entry 0.05, slippage_stop 0.10, spread floor 0.20, conservative)."""

import dataclasses

import numpy as np
import pandas as pd
import pytest

from tests.test_step11_trader import SPEC
from xr.broker import OrderRequest, SimBroker
from xr.engine import Costs, Order, simulate

T = pd.Timestamp("2026-03-03 10:00", tz="UTC")
C = Costs()


def broker(**kw):
    return SimBroker(SPEC, balance=500.0, slip_fixed=C.slippage_entry, slippage_stop=C.slippage_stop, **kw)


def opened(side, stop, target, px=2000.0, spread=0.2):
    b = broker()
    b.quote(T, px, spread)
    r = b.submit(OrderRequest("c1", side, 0.01, stop=stop, target=target))
    assert r.ok
    return b, r.price


def last(b):
    return b.closed[-1]


# ------------------------------------------------------------ the basic cases
def test_buy_sl_fills_at_stop_minus_stop_slippage():
    b, _ = opened(1, 1990.0, 2020.0)
    b.bar(T, 1995.0, 1996.0, 1985.0, 1987.0, 0.2)                   # low through the stop, no gap
    assert last(b)["reason"] == "SL" and last(b)["exit"] == pytest.approx(1990.0 - 0.10) and not b.positions()


def test_buy_tp_fills_at_target_not_at_the_high():
    b, _ = opened(1, 1990.0, 2020.0)
    b.bar(T, 2010.0, 2035.0, 2009.0, 2030.0, 0.2)
    assert last(b)["reason"] == "TP" and last(b)["exit"] == 2020.0


def test_sell_sl_uses_ask_high_and_fills_at_stop_plus_slippage():
    b, _ = opened(-1, 2010.0, 1980.0)
    b.bar(T, 2005.0, 2009.85, 2004.0, 2009.0, 0.2)                  # ask high 2010.05 >= stop
    assert last(b)["reason"] == "SL" and last(b)["exit"] == pytest.approx(2010.0 + 0.10)


def test_sell_tp_uses_ask_low_and_fills_at_target():
    b, _ = opened(-1, 2010.0, 1980.0)
    b.bar(T, 1990.0, 1991.0, 1979.9, 1985.0, 0.2)                   # bid low 1979.9 -> ask low 1980.1 > target
    assert b.positions()
    b.bar(T + pd.Timedelta(minutes=1), 1985.0, 1986.0, 1979.7, 1981.0, 0.2)   # ask low 1979.9 <= 1980
    assert last(b)["reason"] == "TP" and last(b)["exit"] == 1980.0


def test_gap_through_sl_fills_at_the_open_minus_slippage_buy_and_sell():
    b, _ = opened(1, 1990.0, 2020.0)
    b.bar(T, 1980.0, 1982.0, 1978.0, 1981.0, 0.2)                   # opens below the stop
    assert last(b)["exit"] == pytest.approx(1980.0 - 0.10) and last(b)["gap"] is True
    b, _ = opened(-1, 2010.0, 1980.0)
    b.bar(T, 2015.0, 2016.0, 2014.0, 2015.0, 0.3)                   # ask open 2015.3 > stop
    assert last(b)["exit"] == pytest.approx(2015.0 + 0.3 + 0.10)


def test_gap_through_tp_fills_at_the_target_never_better():
    b, _ = opened(1, 1990.0, 2020.0)
    b.bar(T, 2030.0, 2031.0, 2029.0, 2030.0, 0.2)
    assert last(b)["reason"] == "TP" and last(b)["exit"] == 2020.0
    b, _ = opened(-1, 2010.0, 1980.0)
    b.bar(T, 1970.0, 1971.0, 1969.0, 1970.0, 0.2)
    assert last(b)["exit"] == 1980.0


def test_sl_and_tp_in_one_bar_is_resolved_as_sl():
    b, _ = opened(1, 1990.0, 2020.0)
    b.bar(T, 2000.0, 2025.0, 1985.0, 2000.0, 0.2)
    assert last(b)["reason"] == "SL" and last(b)["ambiguous"] is True and last(b)["exit"] == pytest.approx(1989.9)


def test_entry_spread_and_fixed_slippage_like_the_backtest():
    b, fill = opened(1, 1990.0, 2020.0, px=2000.0, spread=0.35)
    assert fill == pytest.approx(2000.0 + 0.35 + 0.05)              # ask + slippage_entry
    b, fill = opened(-1, 2010.0, 1980.0, px=2000.0, spread=0.35)
    assert fill == pytest.approx(2000.0 - 0.05)                     # bid - slippage_entry


def test_no_duplicate_exit_and_no_lookahead():
    b, _ = opened(1, 1990.0, 2020.0)
    b.bar(T, 2000.0, 2001.0, 1999.0, 2000.0, 0.2)                   # nothing touched -> still open
    assert b.positions() and not b.closed
    b.bar(T + pd.Timedelta(minutes=1), 1995.0, 1996.0, 1985.0, 1987.0, 0.2)
    b.bar(T + pd.Timedelta(minutes=2), 1960.0, 1961.0, 1950.0, 1955.0, 0.2)   # later bar: position already gone
    assert len(b.closed) == 1 and b.closed[0]["time"] == T + pd.Timedelta(minutes=2)


def test_restart_with_open_position_continues_identically():
    b, _ = opened(1, 1990.0, 2020.0)
    b.bar(T, 2000.0, 2001.0, 1999.0, 2000.0, 0.2)
    b2 = broker()
    b2.restore(b.snapshot())
    for x in (b, b2):
        x.bar(T + pd.Timedelta(minutes=1), 2010.0, 2021.0, 2009.0, 2015.0, 0.2)
    assert b.closed[-1]["exit"] == b2.closed[-1]["exit"] == 2020.0 and b.balance == b2.balance


def test_commission_and_swap_are_kept():
    b = SimBroker(SPEC, balance=500.0, slip_fixed=0.05, slippage_stop=0.10, commission_per_lot=7.0,
                  swap_long=-12.6, swap_short=-4.6)
    b.quote(T, 2000.0, 0.2)
    assert b.submit(OrderRequest("c1", 1, 0.01, stop=1990.0, target=2020.0)).ok
    night = pd.Timestamp("2026-03-03 22:00", tz="UTC")                # Tuesday rollover = 1 night
    b.bar(night, 2000.0, 2001.0, 1999.0, 2000.0, 0.2)
    assert b.positions()[0].swap == pytest.approx(-0.126) and b.positions()[0].extra["swap_nights"] == 1
    b.bar(night + pd.Timedelta(minutes=5), 2000.0, 2001.0, 1999.0, 2000.0, 0.2)
    assert b.positions()[0].swap == pytest.approx(-0.126)            # never charged twice
    b.bar(night + pd.Timedelta(minutes=10), 2010.0, 2021.0, 2009.0, 2015.0, 0.2)
    c = b.closed[-1]
    assert c["pnl_price"] == pytest.approx((2020.0 - 2000.25) * 1.0)
    assert c["costs"] == pytest.approx(-0.07 - 0.126 - 0.07, abs=0.006)   # open + close commission + swap


# ------------------------------------------------------------ direct comparison with xr.engine.simulate
def compare(m1: pd.DataFrame, orders: list) -> tuple:
    """Backtest each order; replay the same bars through SimBroker starting at the backtest's entry bar.
    The backtest never checks TP on the entry bar and live never holds a position during it (the decision is made
    after that bar), so only trades that did not exit on their entry bar are comparable."""
    bt = simulate(orders, m1, C)
    ok = mism = 0
    for od, tr in zip(orders, bt):
        i = int(m1.index[m1.time == tr.entry_time][0])
        if tr.exit_time == tr.entry_time or tr.reason == "EXPIRE":
            continue
        b = broker()
        row = m1.iloc[i]
        spr = max(row.spread / 100.0, C.spread_floor)
        b.quote(tr.entry_time, float(row.open), spr)
        assert b.submit(OrderRequest("x", od.direction, 0.01, stop=od.stop, target=od.target)).price == \
            pytest.approx(tr.entry, abs=0.011)
        for r in m1.iloc[i + 1:].itertuples():
            b.bar(r.time, r.open, r.high, r.low, r.close, max(r.spread / 100.0, C.spread_floor))
            if not b.positions():
                break
        c = b.closed[-1]
        same = (c["reason"] == tr.reason and c["exit"] == pytest.approx(tr.exit, abs=0.011)
                and c["time"] == tr.exit_time + pd.Timedelta(minutes=1))
        ok += same
        mism += not same
    return ok, mism


def test_random_paths_match_the_backtest_exactly():
    rng = np.random.default_rng(3)
    n = 3000
    px = 2000 + np.cumsum(rng.normal(0, 0.8, n))
    px[1500:] += 6.0                                                 # a gap
    o = px + rng.normal(0, 0.2, n)
    c = px + rng.normal(0, 0.2, n)
    h = np.maximum(o, c) + rng.uniform(0, 1.5, n)
    l = np.minimum(o, c) - rng.uniform(0, 1.5, n)
    t = pd.date_range(T, periods=n, freq="1min", tz="UTC")
    m1 = pd.DataFrame({"time": t, "open": o, "high": h, "low": l, "close": c, "spread": rng.integers(10, 60, n)})
    orders = []
    for k in range(5, n - 600, 37):
        d = 1 if rng.random() < 0.5 else -1
        ref = o[k]
        orders.append(Order(t[k], d, ref - d * rng.uniform(3, 15), ref + d * rng.uniform(3, 30)))
    ok, mism = compare(m1, orders)
    assert ok > 50 and mism == 0


def test_real_m1_history_matches_the_backtest_exactly():
    from xr import config
    from xr.data.store import Store
    s = config.load()
    if not s.path("historical").exists():
        pytest.skip("historical store not present")
    m1 = Store(s.path("historical")).read("M1", pd.Timestamp("2026-09-01", tz="UTC"), pd.Timestamp("2026-10-15", tz="UTC"))
    if len(m1) < 10000:
        pytest.skip("not enough M1 history")
    m1 = m1.reset_index(drop=True)
    rng = np.random.default_rng(11)
    orders = []
    for k in range(100, len(m1) - 3000, 211):
        d = 1 if rng.random() < 0.5 else -1
        ref = float(m1.open.iat[k])
        orders.append(Order(m1.time.iat[k], d, ref - d * rng.uniform(5, 40), ref + d * rng.uniform(5, 80)))
    ok, mism = compare(m1, [dataclasses.replace(x) for x in orders])
    assert ok > 50 and mism == 0
