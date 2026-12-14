"""Doctor data-integrity check (2026-12-09): damaged parquet files are reported (never modified)."""
import pandas as pd

from agents.doctor import Doctor
from tests.test_atomic_store import _bars
from xr import config
from xr.data.store import Store
from xr.db import DB


def _doc(tmp_path):
    s = config.load()
    s = config.Settings({**s.raw, "paths": {**s.raw["paths"], "historical": str(tmp_path / "hist")}}, tmp_path)
    return Doctor(s, DB(tmp_path / "d.sqlite"), fix=False), s


def test_clean_store_reports_no_damage(tmp_path):
    d, s = _doc(tmp_path)
    Store(s.path("historical")).write_year("M1", 2026, _bars(50))
    d.check_data_integrity()
    assert not d.bugs and "0 damaged" in d.notes[-1]["status"]


def test_zero_filled_file_is_reported_with_prev_info_and_not_modified(tmp_path):
    d, s = _doc(tmp_path)
    st = Store(s.path("historical"))
    st.write_year("M1", 2026, _bars(5))
    st.write_year("M1", 2026, _bars(8))
    f = s.path("historical") / "M1" / "year=2026" / "part.parquet"
    broken = b"PAR1" + b"\0" * (f.stat().st_size - 4)
    f.write_bytes(broken)
    d.check_data_integrity()
    assert len(d.bugs) == 1 and "valid .prev" in d.bugs[0]["error"]
    assert f.read_bytes() == broken                          # the doctor never repairs data by itself


def test_duplicate_times_are_reported(tmp_path):
    d, s = _doc(tmp_path)
    now = pd.Timestamp.now(tz="UTC").floor("min")
    b = _bars(10, start=str(now - pd.Timedelta(minutes=20)))
    b = pd.concat([b, b.iloc[[3]]]).sort_values("time")
    pq_dir = s.path("historical") / "M1" / f"year={now.year}"
    pq_dir.mkdir(parents=True)
    b.to_parquet(pq_dir / "part.parquet", index=False)
    d.check_data_integrity()
    assert any(x["kind"] == "data order" for x in d.bugs)


# ---------------------------------------------------------------- 2026-12-09 audit must-have 3: self-heal
def _fixdoc(tmp_path):
    d, s = _doc(tmp_path)
    d.fix = True
    d.cfg["auto_repair"] = True          # 2026-12-10: repair is opt-in ([doctor] auto_repair), OFF in production
    return d, s


def test_fix_mode_without_auto_repair_only_reports(tmp_path):
    d, s = _doc(tmp_path)
    d.fix = True                         # production default: auto_repair absent -> report, never touch the file
    st = Store(s.path("historical"))
    st.write_year("M1", 2026, _bars(5))
    st.write_year("M1", 2026, _bars(8))
    f = s.path("historical") / "M1" / "year=2026" / "part.parquet"
    _break(f)
    before = f.read_bytes()
    d.check_data_integrity()
    assert f.read_bytes() == before and any(b["kind"] == "data file damaged" for b in d.bugs)
    assert not (tmp_path / "backups" / "corrupt_auto").exists()


def _break(f):
    f.write_bytes(b"PAR1" + b"\0" * (f.stat().st_size - 4))


def test_fix_mode_repairs_from_prev_and_keeps_the_broken_copy(tmp_path):
    d, s = _fixdoc(tmp_path)
    st = Store(s.path("historical"))
    st.write_year("M1", 2026, _bars(5))
    st.write_year("M1", 2026, _bars(8))
    f = s.path("historical") / "M1" / "year=2026" / "part.parquet"
    _break(f)
    d.check_data_integrity()
    assert not [b for b in d.bugs if b["kind"] == "data file damaged"]
    assert len(pd.read_parquet(f)) == 5                                   # the .prev copy is back in place
    kept = list((tmp_path / "backups" / "corrupt_auto").rglob("part.parquet"))
    assert len(kept) == 1 and kept[0].read_bytes()[:4] == b"PAR1"         # broken copy moved, never deleted
    assert "AUTO-REPAIRED" in d.notes[-1]["status"]


def test_fix_mode_repairs_from_newest_full_backup_when_no_prev(tmp_path):
    d, s = _fixdoc(tmp_path)
    Store(s.path("historical")).write_year("H4", 2026, _bars(7))
    f = s.path("historical") / "H4" / "year=2026" / "part.parquet"
    rel = f.relative_to(tmp_path)
    for name, n in (("full_20261201_000000", 3), ("full_20261208_000000", 6)):
        b = tmp_path / "backups" / name / rel
        b.parent.mkdir(parents=True)
        _bars(n).to_parquet(b, index=False)
    _break(f)
    d.check_data_integrity()
    assert len(pd.read_parquet(f)) == 6                                   # newest backup wins
    assert not [b for b in d.bugs if b["kind"] == "data file damaged"]


def test_fix_mode_without_any_valid_copy_reports_and_leaves_file(tmp_path):
    d, s = _fixdoc(tmp_path)
    Store(s.path("historical")).write_year("H1", 2026, _bars(4))
    f = s.path("historical") / "H1" / "year=2026" / "part.parquet"
    _break(f)
    before = f.read_bytes()
    d.check_data_integrity()
    assert any(b["kind"] == "data file damaged" for b in d.bugs) and f.read_bytes() == before


def test_failed_jobs_grouped_and_acknowledged(tmp_path):
    d, s = _doc(tmp_path)
    db = d.db
    for i in range(50):
        db.insert("jobs", kind="analyze", payload_json='{"slot": "x"}', status="failed", created_utc="t",
                  error="Traceback (most recent call last):\npyarrow.lib.ArrowInvalid: Could not open Parquet")
    d.check_failed()
    assert len(d.bugs) == 1 and d.bugs[0]["job"].startswith("50x") and "ArrowInvalid" in d.bugs[0]["error"]
    with db.tx() as c:
        c.execute("INSERT INTO meta(key, value) VALUES ('failed_ack_upto', '50')")
    d.bugs, d.notes = [], []
    d.check_failed()
    assert d.bugs == [] and "50 older acknowledged" in d.notes[-1]["status"]


def test_scheduler_does_not_flood_a_failing_job(tmp_path):
    from agents.scheduler import Scheduler
    d, s = _doc(tmp_path)
    sch = Scheduler.__new__(Scheduler)
    sch.db = d.db
    ids = set()
    for _ in range(10):
        j = sch.enqueue("analyze", {"slot": "2026-12-08 08"})
        ids.add(j)
        with d.db.tx() as c:
            c.execute("UPDATE jobs SET status='failed' WHERE id=?", (j,))
    assert len(ids) == 3
    assert d.db.query("SELECT COUNT(*) n FROM jobs")[0]["n"] == 3
