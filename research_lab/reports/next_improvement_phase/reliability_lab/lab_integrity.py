"""RELIABILITY LAB - research fix for internal parquet corruption (2026-12-10). Research copy only.

Code under test: prod_snapshot/ with the RESEARCH changes in xr/data/store.py (page checksums on write, full read-back,
verified reads, explicit fallback event + alert) and agents/doctor.py (full-read integrity check of every file and of
every .prev copy). Originals: snapshot_originals/. Disposable temp roots only.

I1 footer intact, flipped bytes inside a data page -> Doctor detects (was the failing lab test)
I2 single-byte flips: how often does a file WITHOUT page checksums decode to SILENTLY WRONG data, vs one WITH them
I3 truncated / zero-filled -> detected
I4 damaged .prev fallback copy -> reported as "fallback copy damaged"
I5 every fallback is reported: in-process record + CRITICAL line in notifications.jsonl (deduplicated 6 h)
I6 opt-in auto-repair with full verification: from .prev / newest valid backup; damaged backup skipped; broken copy kept
I7 restart: a new Store / process reads the repaired data; no further fallback events
I8 overhead: Doctor integrity check old (footer-only, snapshot_originals) vs new (full read) on a copy of NEXT data
Usage: python lab_integrity.py"""

import importlib.util
import json
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

LAB = Path(__file__).resolve().parent
sys.path.insert(0, str(LAB))
import lab_lifecycle as LL                           # noqa: E402  (prod_snapshot first on sys.path)
from agents.doctor import Doctor                     # noqa: E402
from xr.data import store as S                       # noqa: E402
from xr.data.store import Store                      # noqa: E402

RES = {}


def rec(name, ok, **info):
    RES[name] = {"PASS": bool(ok), **info}
    print(name, "PASS" if ok else "FAIL", {k: v for k, v in info.items() if k != "trace"}, flush=True)


def tmp():
    return Path(tempfile.mkdtemp(prefix="lab_int_"))


def m1(days):
    a = pd.Timestamp("2026-07-27", tz="UTC")
    return LL.bars("M1", a, a + pd.Timedelta(days=days)).reset_index(drop=True)


def same(a, b):
    return len(a) == len(b) and (a.time.values == b.time.values).all() and (a.close.values == b.close.values).all()


def doc(root, repair=False):
    d = Doctor(LL.settings_for(root), LL.DB(root / "d.sqlite"), fix=True)
    if repair:
        d.cfg["auto_repair"] = True
    return d


def flip(f, start, n=64):
    b = bytearray(f.read_bytes())
    for k in range(start, start + n):
        b[k] ^= 0xFF
    f.write_bytes(bytes(b))


def notif(root):
    f = root / "logs" / "notifications.jsonl"
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []


def run(name, fn):
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        rec(name, False, error=repr(e), trace=traceback.format_exc()[-1000:])


def i1():
    root = tmp()
    try:
        st = Store(root / "hist")
        st.write_year("M1", 2026, m1(1))
        st.write_year("M1", 2026, m1(2))
        f = root / "hist/M1/year=2026/part.parquet"
        flip(f, f.stat().st_size // 3)
        pq.read_metadata(f)                                   # footer still fine
        d = doc(root)
        d.check_data_integrity()
        rec("I1_internal_corruption_footer_intact_detected", any(b["kind"] == "data file damaged" for b in d.bugs),
            note=d.notes[-1]["status"])
    finally:
        shutil.rmtree(root, ignore_errors=True)


def i2():
    """Flip ONE byte at 300 evenly spaced positions inside the data region; classify each read."""
    root = tmp()
    try:
        data = m1(2)
        out = {}
        for label, crc in (("without_page_crc", False), ("with_page_crc", True)):
            f = root / f"{label}.parquet"
            with open(f, "wb") as fh:
                pq.write_table(__import__("pyarrow").Table.from_pandas(data, preserve_index=False), fh,
                               compression="zstd", write_page_checksum=crc)
            raw = f.read_bytes()
            meta_len = int.from_bytes(raw[-8:-4], "little")
            data_end = len(raw) - 8 - meta_len
            silent = raised = same_data = 0
            positions = [4 + int(k * (data_end - 5) / 300) for k in range(300)]
            for pos in positions:
                b = bytearray(raw)
                b[pos] ^= 0x01
                f.write_bytes(bytes(b))
                try:
                    got = pq.read_table(f, page_checksum_verification=True).to_pandas()
                    if same(got, data) and got.equals(data):
                        same_data += 1
                    else:
                        silent += 1
                except Exception:  # noqa: BLE001
                    raised += 1
            f.write_bytes(raw)
            out[label] = {"flips": len(positions), "detected_raise": raised, "SILENT_WRONG_DATA": silent,
                          "no_effect": same_data}
        rec("I2_page_checksums_eliminate_silent_wrong_data", out["with_page_crc"]["SILENT_WRONG_DATA"] == 0, **out)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def i3():
    for kind in ("truncated", "zero_filled"):
        root = tmp()
        try:
            st = Store(root / "hist")
            st.write_year("M1", 2026, m1(1))
            f = root / "hist/M1/year=2026/part.parquet"
            b = f.read_bytes()
            f.write_bytes(b[: len(b) // 2] if kind == "truncated" else b"PAR1" + b"\0" * (len(b) - 4))
            d = doc(root)
            d.check_data_integrity()
            rec(f"I3_{kind}_detected", any(x["kind"] == "data file damaged" for x in d.bugs))
        finally:
            shutil.rmtree(root, ignore_errors=True)


def i4():
    root = tmp()
    try:
        st = Store(root / "hist")
        st.write_year("M1", 2026, m1(1))
        st.write_year("M1", 2026, m1(2))
        p = root / "hist/M1/year=2026/part.parquet.prev"
        flip(p, p.stat().st_size // 3)
        d = doc(root)
        d.check_data_integrity()
        rec("I4_damaged_prev_reported", any(x["kind"] == "fallback copy damaged" for x in d.bugs),
            note=d.notes[-1]["status"])
    finally:
        shutil.rmtree(root, ignore_errors=True)


def i5():
    root = tmp()
    try:
        st = Store(root / "hist")
        st.write_year("M1", 2026, m1(1))
        st.write_year("M1", 2026, m1(2))
        f = root / "hist/M1/year=2026/part.parquet"
        flip(f, f.stat().st_size // 3)
        S.FALLBACK_EVENTS.clear()
        for _ in range(3):
            got = st.read("M1")
        alerts = [x for x in notif(root) if x.get("kind") == "data_fallback"]
        ok = (same(got, m1(1)) and len(S.FALLBACK_EVENTS) == 3 and len(alerts) == 1 and
              alerts[0]["severity"] == "CRITICAL")
        rec("I5_fallback_never_silent", ok, reads_falling_back=len(S.FALLBACK_EVENTS), alert_lines=len(alerts),
            alert=alerts[0]["text"] if alerts else None)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def i6_i7():
    root = tmp()
    try:
        st = Store(root / "hist")
        st.write_year("M1", 2026, m1(2))
        f = root / "hist/M1/year=2026/part.parquet"
        (f.parent / "part.parquet.prev").unlink(missing_ok=True)
        rel = f.relative_to(root)
        good = root / "backups/full_20260301_000000" / rel
        good.parent.mkdir(parents=True)
        shutil.copyfile(f, good)
        badb = root / "backups/full_20260401_000000" / rel     # newest backup: footer ok, data damaged
        badb.parent.mkdir(parents=True)
        shutil.copyfile(f, badb)
        flip(badb, badb.stat().st_size // 3)
        flip(f, f.stat().st_size // 3)                          # live file: footer ok, data damaged
        d = doc(root, repair=True)
        d.check_data_integrity()
        kept = list((root / "backups/corrupt_auto").rglob("part.parquet"))
        S.FALLBACK_EVENTS.clear()
        st2 = Store(root / "hist")                              # "restart": a new reader
        got = st2.read("M1")
        rec("I6_repair_skips_internally_damaged_backup_and_keeps_broken_copy",
            same(got, m1(2)) and len(kept) == 1 and "AUTO-REPAIRED" in d.notes[-1]["status"],
            note=d.notes[-1]["status"])
        rec("I7_after_repair_restart_reads_clean_no_fallback", same(got, m1(2)) and not S.FALLBACK_EVENTS)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def i8():
    root = tmp()
    try:
        shutil.copytree(LL.NEXT / "data/historical", root / "hist")
        new = doc(root)
        t = time.time()
        new.check_data_integrity()
        t_new = time.time() - t
        spec = importlib.util.spec_from_file_location("doctor_orig", LAB / "snapshot_originals/doctor.py")
        orig = importlib.util.module_from_spec(spec)
        sys.modules["doctor_orig"] = orig
        spec.loader.exec_module(orig)
        old = orig.Doctor(LL.settings_for(root), LL.DB(root / "d2.sqlite"), fix=True)
        t = time.time()
        old.check_data_integrity()
        t_old = time.time() - t
        rec("I8_overhead_measured", True, files=new.notes[-1]["status"], seconds_old_footer_only=round(t_old, 2),
            seconds_new_full_read=round(t_new, 2), clean_data_bugs=len(new.bugs))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def main():
    for name, fn in (("I1", i1), ("I2", i2), ("I3", i3), ("I4", i4), ("I5", i5), ("I6_I7", i6_i7), ("I8", i8)):
        run(name, fn)
    (LAB / "integrity_results.json").write_text(json.dumps(RES, indent=1, default=str), encoding="utf-8")
    print(f"{sum(v['PASS'] for v in RES.values())}/{len(RES)} PASS")


if __name__ == "__main__":
    main()
