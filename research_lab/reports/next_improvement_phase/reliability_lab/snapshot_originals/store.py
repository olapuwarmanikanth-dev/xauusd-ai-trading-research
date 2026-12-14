"""Year-partitioned parquet store: data/historical/<TF>/year=YYYY/part.parquet.

Bars are indexed by their OPEN time in UTC; columns open/high/low/close (BID), tick_volume, spread (points, MT5
per-bar minimum), real_volume. Reading is always by year range so an 8 GB PC never loads 22 years of M1 at once.
"""

import logging
import os
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

COLUMNS = ["time", "open", "high", "low", "close", "tick_volume", "spread", "real_volume"]
TF_MINUTES = {"M1": 1, "M5": 5, "M15": 15, "H1": 60, "H4": 240, "D1": 1440}
log = logging.getLogger(__name__)


def atomic_write_table(table: pa.Table, dest: Path, compression: str = "zstd") -> Path:
    """Power-cut-safe parquet write (2026-12-09, after the 2026-12-08 power cut left six zero-filled year files):
    1. write <dest>.tmp and fsync it - the bytes are on disk BEFORE any rename (without fsync, NTFS can persist the
       rename but not the data -> a zero-filled file);
    2. the current good file becomes <dest>.prev (kept as the fallback copy);
    3. the tmp file becomes <dest>.
    A power cut at any moment leaves either a valid <dest> or a valid <dest>.prev (read_table_safe falls back)."""
    dest = Path(dest)
    tmp, prev = dest.with_name(dest.name + ".tmp"), dest.with_name(dest.name + ".prev")
    with open(tmp, "wb") as fh:
        pq.write_table(table, fh, compression=compression)
        fh.flush()
        os.fsync(fh.fileno())
    pq.read_metadata(tmp)                       # refuse to install a file that does not read back
    if dest.exists():
        os.replace(dest, prev)
    os.replace(tmp, dest)
    return dest


def read_table_safe(path: Path, **kw) -> pa.Table:
    """Read a parquet file; if it is damaged or missing, fall back to the <file>.prev copy (logged as an ERROR)."""
    path = Path(path)
    try:
        return pq.read_table(path, **kw)
    except (OSError, pa.ArrowInvalid) as e:
        prev = path.with_name(path.name + ".prev")
        if prev.exists():
            log.error(f"{path} unreadable ({type(e).__name__}: {e}) - using the previous copy {prev.name}")
            return pq.read_table(prev, **kw)
        raise


class Store:
    def __init__(self, root: Path):
        self.root = Path(root)

    def tf_dir(self, tf: str) -> Path:
        return self.root / tf

    def years(self, tf: str) -> list:
        d = self.tf_dir(tf)
        return sorted(int(p.name.split("=")[1]) for p in d.glob("year=*")) if d.exists() else []

    def write_year(self, tf: str, year: int, df: pd.DataFrame) -> Path:
        """Replace one year file atomically and power-cut safe (atomic_write_table). df: COLUMNS, time tz-aware UTC."""
        out = self.tf_dir(tf) / f"year={year}"
        out.mkdir(parents=True, exist_ok=True)
        return atomic_write_table(pa.Table.from_pandas(df[COLUMNS], preserve_index=False), out / "part.parquet")

    def read(self, tf: str, start=None, end=None) -> pd.DataFrame:
        """Bars with start <= time < end (UTC), reading only the needed year files."""
        start = pd.Timestamp(start, tz="UTC") if start is not None and pd.Timestamp(start).tz is None else \
            (pd.Timestamp(start) if start is not None else None)
        end = pd.Timestamp(end, tz="UTC") if end is not None and pd.Timestamp(end).tz is None else \
            (pd.Timestamp(end) if end is not None else None)
        ys = [y for y in self.years(tf) if (start is None or y >= start.year) and (end is None or y <= end.year)]
        if not ys:
            return pd.DataFrame(columns=COLUMNS)
        df = pd.concat([read_table_safe(self.tf_dir(tf) / f"year={y}" / "part.parquet").to_pandas() for y in ys],
                       ignore_index=True)
        if start is not None:
            df = df[df.time >= start]
        if end is not None:
            df = df[df.time < end]
        return df.reset_index(drop=True)

    def iter_years(self, tf: str, start_year=None, end_year=None):
        for y in self.years(tf):
            if (start_year is None or y >= start_year) and (end_year is None or y <= end_year):
                yield y, read_table_safe(self.tf_dir(tf) / f"year={y}" / "part.parquet").to_pandas()
