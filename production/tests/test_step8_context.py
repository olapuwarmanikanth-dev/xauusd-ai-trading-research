"""Step 8 (2026-12-07): event / macro loaders are parsed offline, carry availability times, report freshness."""

import io
import zipfile

import pandas as pd
import pytest

from xr.data import context as C


def test_fomc_dates_parse_statement_links_offline(tmp_path):
    (tmp_path / "fomccalendars.htm").write_text('<a href="/newsevents/pressreleases/monetary20240320a.htm">x</a>')
    (tmp_path / "fomchistorical2018.htm").write_text('<a href="monetary20180321a1.htm">s</a> monetary20180321a.htm')
    d = C.fomc_dates(tmp_path, years=[2018])
    assert [str(t) for t in d.time] == ["2018-03-21 18:00:00+00:00", "2024-03-20 18:00:00+00:00"]   # 14:00 NY (DST)


def test_fred_values_are_usable_only_next_day(tmp_path):
    (tmp_path / "fred_DGS10.csv").write_text("observation_date,DGS10\n2024-01-02,3.95\n2024-01-03,.\n2024-01-04,4.0\n")
    f = C.fred("DGS10", tmp_path)
    assert len(f) == 2 and str(f.avail.iat[0]) == "2024-01-03 06:00:00+00:00"


def test_cot_parse_and_friday_availability(tmp_path):
    rows = "Market_and_Exchange_Names,Report_Date_as_YYYY-MM-DD,M_Money_Positions_Long_All,M_Money_Positions_Short_All,Open_Interest_All\n"
    rows += '"GOLD - COMMODITY EXCHANGE INC.",2024-01-02,200,50,1000\n"SILVER - COMMODITY EXCHANGE INC.",2024-01-02,1,1,10\n'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("f_year.txt", rows)
    (tmp_path / "cot_2006_2016.zip").write_bytes(buf.getvalue())
    for y in range(2017, 2025):
        (tmp_path / f"cot_{y}.zip").write_bytes(buf.getvalue())
    c = C.cot_gold(tmp_path, last_year=2024)
    assert len(c) == 1 and c.mm_net_pct.iat[0] == 15.0
    assert str(c.avail.iat[0]) == "2024-01-05 20:30:00+00:00"


def test_manual_events_fallback_and_freshness(tmp_path):
    assert C.manual_events(tmp_path).empty                                 # no file -> nothing invented
    (tmp_path / "manual_events.csv").write_text("time_utc,event,importance,source\n2026-03-11 12:30,CPI,high,operator\n")
    assert C.manual_events(tmp_path).event.iat[0] == "CPI"
    (tmp_path / "bad.csv").write_text("x\n1\n")
    fr = C.freshness(tmp_path, now=pd.Timestamp("2026-03-20", tz="UTC"))
    assert fr["manual_events.csv"]["status"] == "ok" and fr["DGS10.parquet"]["status"] == "UNAVAILABLE"
    (tmp_path / "manual_events.csv").write_text("when,what\n1,2\n")
    with pytest.raises(ValueError):
        C.manual_events(tmp_path)
