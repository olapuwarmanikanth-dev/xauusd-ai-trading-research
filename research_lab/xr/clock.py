"""Broker server clock -> UTC.

MT5 MetaQuotes-Demo runs on EET/EEST: UTC+2, and UTC+3 while EU summer time is in force (last Sunday of March
01:00 UTC -> last Sunday of October 01:00 UTC). Converting server timestamps once, at import, keeps every stored
bar in UTC so New-York / London / Asian session rules are exact all year.
"""

from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd


def _last_sunday(year: int, month: int) -> datetime:
    d = datetime(year, month + 1, 1) - timedelta(days=1) if month < 12 else datetime(year, 12, 31)
    return d - timedelta(days=(d.weekday() + 1) % 7)


def eu_dst_bounds_utc(year: int):
    """(start, end) of EU summer time in UTC (naive)."""
    return _last_sunday(year, 3).replace(hour=1), _last_sunday(year, 10).replace(hour=1)


def server_offset_hours(server_naive: datetime) -> int:
    """Offset of the EET_EU_DST server clock at a given SERVER wall time."""
    start, end = eu_dst_bounds_utc(server_naive.year)
    # in server wall time summer time starts at 03:00 (01:00 UTC + 2) and ends at 04:00 (01:00 UTC + 3)
    return 3 if start + timedelta(hours=2) <= server_naive < end + timedelta(hours=3) else 2


def server_to_utc(times: pd.Series, rule: str = "EET_EU_DST") -> pd.Series:
    """Vectorised: naive server wall times -> tz-aware UTC. rule 'UTC' = already UTC."""
    t = pd.to_datetime(times)
    if t.dt.tz is not None:
        t = t.dt.tz_localize(None)
    if rule == "UTC":
        return t.dt.tz_localize("UTC")
    if rule != "EET_EU_DST":
        raise ValueError(f"unknown broker clock rule {rule!r}")
    years = t.dt.year.to_numpy()
    off = np.full(len(t), 2, dtype="int64")
    for y in np.unique(years):
        start, end = eu_dst_bounds_utc(int(y))
        a, b = np.datetime64(start + timedelta(hours=2)), np.datetime64(end + timedelta(hours=3))
        m = (years == y) & (t.to_numpy() >= a) & (t.to_numpy() < b)
        off[m] = 3
    return (t - pd.to_timedelta(off, unit="h")).dt.tz_localize("UTC")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
