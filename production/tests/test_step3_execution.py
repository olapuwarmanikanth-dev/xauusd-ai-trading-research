"""Step 3 (2026-12-07): same-bar ambiguity bounds, latency, swap, net R - defaults unchanged."""

import pandas as pd

from xr.engine import Costs, Order, rollovers, simulate, to_frame


def _bars(rows):
    t = pd.date_range("2024-01-03 10:00", periods=len(rows), freq="1min", tz="UTC")
    o, h, l, c = zip(*rows)
    return pd.DataFrame({"time": t, "open": o, "high": h, "low": l, "close": c, "spread": 0})


def test_ambiguous_bar_is_flagged_and_bounds_differ():
    m1 = _bars([(100, 100.5, 99.5, 100), (100, 103, 97, 100), (100, 100, 100, 100)])
    od = Order(time=m1.time[0], direction=1, stop=98.0, target=102.0)
    c0 = Costs(spread_floor=0, slippage_entry=0, slippage_stop=0)
    cons = to_frame(simulate([od], m1, c0), 0.01, c0)
    opt_c = Costs(spread_floor=0, slippage_entry=0, slippage_stop=0, ambiguity="optimistic")
    opt = to_frame(simulate([od], m1, opt_c), 0.01, opt_c)
    assert cons.reason[0] == "SL" and opt.reason[0] == "TP" and cons.ambiguous[0] and opt.ambiguous[0]


def test_optimistic_never_beats_a_gap_through_the_stop():
    m1 = _bars([(100, 100.5, 99.5, 100), (96, 103, 95, 100)])
    od = Order(time=m1.time[0], direction=1, stop=98.0, target=102.0)
    c = Costs(spread_floor=0, slippage_entry=0, slippage_stop=0, ambiguity="optimistic")
    tr = to_frame(simulate([od], m1, c), 0.01, c)
    assert tr.reason[0] == "SL" and tr.exit[0] == 96


def test_latency_delays_the_fill():
    m1 = _bars([(100, 100, 100, 100), (101, 101, 101, 101), (102, 102, 102, 102)])
    od = Order(time=m1.time[0], direction=1, stop=90.0, target=150.0)
    c = Costs(spread_floor=0, slippage_entry=0, slippage_stop=0, delay_bars=1)
    assert simulate([od], m1, c)[0].entry == 101


def test_swap_rollovers_and_net_r():
    a = pd.Timestamp("2024-01-08 10:00", tz="UTC")                 # Monday
    assert rollovers(a, a + pd.Timedelta(days=3)) == 1 + 1 + 3    # Mon, Tue, Wed(x3) at 22:00
    assert rollovers(a, a + pd.Timedelta(hours=5)) == 0
    m1 = _bars([(100, 100, 100, 100)] * 3)
    od = Order(time=m1.time[0], direction=1, stop=99.0, target=150.0)
    c = Costs(spread_floor=0, slippage_entry=0, slippage_stop=0, swap_long=-12.6)
    tr = to_frame(simulate([od], m1, c), 0.01, c)
    assert tr.swap_usd[0] == 0.0 and tr.r_net[0] == tr.r[0]     # intraday: no swap


def test_defaults_are_unchanged():
    c = Costs()
    assert (c.ambiguity, c.delay_bars, c.swap_long, c.swap_short) == ("conservative", 0, 0.0, 0.0)


def test_tick_resolution_orders_sl_and_tp_by_real_ticks():
    from xr.tickcheck import first_hit, resolve
    t = pd.date_range("2026-03-02 10:00:00", periods=4, freq="10s", tz="UTC")
    ticks = pd.DataFrame({"time": t, "bid": [100, 102.5, 97.5, 100], "ask": [100.2, 102.7, 97.7, 100.2]})
    assert first_hit(ticks, 1, 98.0, 102.0) == "TP"            # bid reached the target before the stop
    assert first_hit(ticks, -1, 102.0, 98.0) == "SL"           # sell: ask hit the stop first
    assert first_hit(pd.DataFrame(columns=["time", "bid", "ask"]), 1, 98, 102) == "unresolved"
    tr = pd.DataFrame({"ambiguous": [True, False], "exit_utc": [t[0], t[0]], "direction": [1, 1],
                       "stop": [98.0, 98.0], "target": [102.0, 102.0]})
    assert resolve(tr, fetch=lambda a, b: ticks) == {"ambiguous": 1, "SL": 0, "TP": 1, "unresolved": 0}
