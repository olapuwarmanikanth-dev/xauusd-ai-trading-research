"""Power-cut safety of the bar store (2026-12-09): fsync before rename, .prev fallback copy."""
import pandas as pd

from xr.data.store import COLUMNS, Store


def _bars(n, start="2026-01-05"):
    t = pd.date_range(start, periods=n, freq="1min", tz="UTC")
    return pd.DataFrame({"time": t, "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5, "tick_volume": 1,
                         "spread": 10, "real_volume": 0})[COLUMNS]


def test_write_keeps_previous_copy_and_no_tmp(tmp_path):
    st = Store(tmp_path)
    st.write_year("M1", 2026, _bars(5))
    st.write_year("M1", 2026, _bars(8))
    d = tmp_path / "M1" / "year=2026"
    assert (d / "part.parquet.prev").exists() and not (d / "part.parquet.tmp").exists()
    assert len(st.read("M1")) == 8


def test_zero_filled_file_falls_back_to_previous_copy(tmp_path):
    st = Store(tmp_path)
    st.write_year("M1", 2026, _bars(5))
    st.write_year("M1", 2026, _bars(8))
    f = tmp_path / "M1" / "year=2026" / "part.parquet"
    size = f.stat().st_size
    f.write_bytes(b"PAR1" + b"\0" * (size - 4))          # what the 2026-12-08 power cut left behind
    assert len(st.read("M1")) == 5                      # the previous good copy, not a crash
    st.write_year("M1", 2026, _bars(9))                 # the next write repairs the year file
    assert len(st.read("M1")) == 9


def test_missing_file_after_cut_between_renames(tmp_path):
    st = Store(tmp_path)
    st.write_year("M1", 2026, _bars(5))
    st.write_year("M1", 2026, _bars(8))
    (tmp_path / "M1" / "year=2026" / "part.parquet").unlink()   # cut after dest -> prev, before tmp -> dest
    assert len(st.read("M1")) == 5
