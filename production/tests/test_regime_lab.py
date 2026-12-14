"""Regime lab (agent 13) + context data: causality, calendar rule, lucky-winner maths, train-only domains."""

import numpy as np
import pandas as pd

from agents.regime_lab import RegimeLab, Logit, adx, deflated_sharpe, past_rank, stats_r
from xr.data.context import nfp_dates


def test_nfp_rule_matches_known_release_days():
    d = nfp_dates("2024-09-01", "2024-11-30")
    got = [str(t.date()) for t in d.time]
    assert got == ["2024-10-04", "2024-11-01", "2024-12-06"]
    assert d.time.iat[0].hour == 12 and d.time.iat[2].hour == 13        # 08:30 New York in summer / winter


def test_past_rank_and_adx_use_no_future_values():
    rng = np.random.default_rng(0)
    x = pd.Series(rng.normal(size=400))
    y = x.copy()
    y.iloc[300:] = 99.0                                                   # change only the future
    a, b = past_rank(x, 120), past_rank(y, 120)
    assert a.iloc[:300].equals(b.iloc[:300])
    df = pd.DataFrame({"high": x + 2, "low": x - 2, "close": x})
    df2 = df.copy()
    df2.iloc[300:] = 50.0
    assert np.allclose(adx(df).iloc[:300].fillna(0), adx(df2).iloc[:300].fillna(0))


def test_deflated_sharpe_falls_with_more_trials():
    r = np.random.default_rng(1).normal(0.15, 1.0, 400)
    few, many = deflated_sharpe(r, 10, 0.002), deflated_sharpe(r, 10000, 0.002)
    assert few["dsr"] > many["dsr"]
    assert deflated_sharpe(r[:10], 10, 0.01)["dsr"] is None


def test_logit_learns_the_right_sign():
    rng = np.random.default_rng(2)
    x = rng.normal(size=(2000, 2))
    y = (x[:, 0] + 0.3 * rng.normal(size=2000) > 0).astype(float)
    m = Logit(1.0).fit(x, y)
    assert m.w[1] > 1 and abs(m.w[2]) < 0.5
    assert ((m.proba(x) > 0.5) == (y == 1)).mean() > 0.85


def _toy():
    t = pd.date_range("2015-01-01", periods=300, freq="5D", tz="UTC")
    tr = pd.DataFrame({"entry_utc": t, "exit_utc": t + pd.Timedelta(days=3), "r": 0.0, "news": 0,
                       "cell": np.where(np.arange(300) % 2 == 0, "up/low", "range/high")})
    tr.loc[tr.cell == "up/low", "r"] = 1.0
    tr.loc[tr.cell == "range/high", "r"] = -1.0
    return tr


def test_domain_is_chosen_on_train_only():
    lab = RegimeLab.__new__(RegimeLab)
    lab.sp = {"train": (pd.Timestamp("2014-01-01", tz="UTC"), pd.Timestamp("2018-01-01", tz="UTC")),
              "validation": (pd.Timestamp("2018-01-01", tz="UTC"), pd.Timestamp("2030-01-01", tz="UTC"))}
    tr = _toy()
    tr["split"] = lab.split_of(tr.entry_utc)
    a = lab.odd(tr)
    tr2 = tr.copy()
    tr2.loc[tr2.split == "validation", "r"] = -5.0                       # later results must not change the domain
    assert lab.odd(tr2) == a
    assert a["cells"]["up/low"]["allowed"] and not a["cells"]["range/high"]["allowed"]
    assert RegimeLab.in_domain(tr, a).sum() == (tr.cell == "up/low").sum()


def test_router_never_holds_two_positions():
    tr = _toy()
    tr["exit_utc"] = tr.entry_utc + pd.Timedelta(days=12)
    tr["prio"] = 0.0
    k = RegimeLab.one_at_a_time(tr).sort_values("entry_utc")
    assert (k.entry_utc.iloc[1:].to_numpy() >= k.exit_utc.iloc[:-1].to_numpy()).all()


def test_stats_r_in_dollars_at_one_percent():
    s = stats_r(pd.Series([1.0, -1.0, 2.0]))
    assert s["net_usd"] == 10.0 and s["pf"] == 3.0 and s["trades"] == 3
