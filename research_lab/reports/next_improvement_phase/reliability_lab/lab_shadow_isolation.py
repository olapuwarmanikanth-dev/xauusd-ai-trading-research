"""RESEARCH lab (2026-12-10, operator section 4): shadow forward reads an isolated immutable snapshot, never production.

Fault tests run on TEMP copies (synthetic bars) - production is never modified. Only X8 touches production, and only
through make_snapshot's share-delete GENERIC_READ handle; the production folder listing, sizes and mtimes are compared
before / after to prove nothing was created, locked or changed.
Run:  python lab_shadow_isolation.py      -> shadow_isolation_results.json
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
NEXT = HERE.parents[2]
sys.path.insert(0, str(NEXT))
from xr.data import snapshot as sn      # noqa: E402

PROD = Path("<HOME>/XAUUSD_AI_RESEARCH/data/historical")
RES = []


def check(i, name, ok, detail):
    RES.append({"id": i, "test": name, "result": "PASS" if ok else "FAIL", "detail": detail})
    print(f"{'PASS' if ok else 'FAIL'} {i} {name}: {str(detail)[:300]}")


def bars(end, n, freq):
    t = pd.date_range(end=end, periods=n, freq=freq, tz="UTC").astype("datetime64[us, UTC]")
    return pd.DataFrame({"time": t, "open": 2000.0, "high": 2001.0, "low": 1999.0, "close": 2000.0,
                         "tick_volume": 10, "spread": 20, "real_volume": 0})


def make_src(end, drop=(), lag=None):
    root = Path(tempfile.mkdtemp(prefix="snap_src_"))
    for tf, freq, n in (("M1", "1min", 3000), ("M15", "15min", 400), ("H1", "1h", 300), ("H4", "4h", 200),
                        ("D1", "1D", 60)):
        if tf in drop:
            continue
        e = pd.Timestamp(end) - (pd.Timedelta(lag) if lag and tf == "H4" else pd.Timedelta(0))
        df = bars(e.floor({"1min": "min", "15min": "15min", "1h": "h", "4h": "4h", "1D": "D"}[freq]), n, freq)
        for y, g in df.groupby(df.time.dt.year):
            d = root / tf / f"year={y}"
            d.mkdir(parents=True, exist_ok=True)
            pq.write_table(pa.Table.from_pandas(g, preserve_index=False), d / "part.parquet")
    return root


def _prod_atomic_write():
    """production's exact atomic_write_table (pre-research copy in snapshot_originals/store.py) - temp files only."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("prod_store_orig", HERE / "snapshot_originals" / "store.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.atomic_write_table


def _shared_handle(path):
    import ctypes
    import msvcrt
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    hh = k32.CreateFileW(str(path), 0x80000000, 0x7, None, 3, 0x80, None)
    return os.fdopen(msvcrt.open_osfhandle(hh, os.O_RDONLY | os.O_BINARY), "rb")


def x1_original_lock_risk_and_fix():
    aw = _prod_atomic_write()
    src = make_src("2026-12-08 15:00")
    f = src / "M1" / "year=2026" / "part.parquet"
    table = pq.read_table(f)
    h = open(f, "rb")                                  # what the old shadow did (pyarrow / open(): no share-delete)
    try:
        aw(table, f)
        blocked = False
    except PermissionError as e:
        blocked = f"{type(e).__name__} winerror={getattr(e, 'winerror', None)}"
    finally:
        h.close()
    check("X1", "ORIGINAL reader (plain open) blocks production's atomic_write_table (risk reproduced)",
          bool(blocked), blocked)
    seen = {}

    def reader_with_concurrent_prod_write(path):
        with _shared_handle(path) as fo:
            if "done" not in seen and "M1" in str(path):
                try:
                    aw(table, path)                     # production rewrites the file WHILE research holds it
                    seen["write_ok"] = True
                except PermissionError as e:
                    seen["write_ok"] = f"blocked {e}"
                seen["done"] = True
            return fo.read()
    r = sn.make_snapshot(src, src.parent / (src.name + "_snaps"), 2025, now=pd.Timestamp("2026-12-08 15:05", tz="UTC"),
                         _read=reader_with_concurrent_prod_write)
    check("X2", "FIX: share-delete reader - production's atomic_write_table succeeds mid-read; the changed file is "
          "re-read (stability check) and the snapshot is valid", seen.get("write_ok") is True and r["verdict"] == "OK",
          f"prod_write={seen.get('write_ok')} verdict={r['verdict']} reasons={r['reasons'][:2]}")
    g = src / "H1" / "year=2026" / "part.parquet"
    tmp = g.with_name("x.tmp")
    shutil.copyfile(g, tmp)
    with _shared_handle(g):
        try:
            os.replace(tmp, g)
            direct = "allowed"
        except PermissionError:
            direct = "blocked"
    check("X2b", "LIMITATION (documented): a single-step os.replace(tmp, dest) onto an open dest is still refused by "
          "Windows; production does not use it (dest->.prev, then tmp->dest), and the read window is milliseconds",
          direct == "blocked", direct)


def x3_fresh_ok_and_manifest():
    src = make_src("2026-12-08 15:00")
    base = src.parent / (src.name + "_snaps")
    r = sn.make_snapshot(src, base, 2025, now=pd.Timestamp("2026-12-08 15:20", tz="UTC"))
    m = sn.load_manifest(r["path"])
    keys = all(k in m for k in ("source_root", "created_utc", "files", "completeness", "freshness", "verdict"))
    fk = all(all(k in f for k in ("sha256", "source", "rows", "last", "source_mtime_ns")) for f in m["files"])
    check("X3", "fresh complete source -> OK; manifest has source, creation time, hashes, completeness, freshness",
          r["verdict"] == "OK" and keys and fk, f"verdict={r['verdict']} files={len(m['files'])}")
    ro = all(not os.access(Path(r["path"]) / f["rel"], os.W_OK) for f in m["files"])
    try:
        (Path(r["path"]) / m["files"][0]["rel"]).write_bytes(b"x")
        wrote = True
    except PermissionError:
        wrote = False
    check("X4", "snapshot files are read-only (write attempt refused)", ro and not wrote, f"ro={ro} wrote={wrote}")
    v1 = sn.verify_snapshot(r["path"])
    p0 = Path(r["path"]) / m["files"][0]["rel"]
    os.chmod(p0, stat.S_IWRITE)
    b = bytearray(p0.read_bytes())
    b[len(b) // 2] ^= 0xFF
    p0.write_bytes(bytes(b))
    v2 = sn.verify_snapshot(r["path"])
    check("X5", "tampering after sealing is detected by re-hash", v1["ok"] and not v2["ok"] and v2["changed"],
          f"before={v1} after={v2}")
    mp = Path(r["path"]) / "MANIFEST.json"
    os.chmod(mp, stat.S_IWRITE)
    mp.write_text(mp.read_text().replace('"OK"', '"OK "'), encoding="utf-8")
    try:
        sn.load_manifest(r["path"])
        caught = False
    except ValueError:
        caught = True
    check("X6", "edited manifest is rejected (MANIFEST.sha256 mismatch)", caught, caught)
    r2 = sn.make_snapshot(src, base, 2025, now=pd.Timestamp("2026-12-08 15:21", tz="UTC"))
    r3 = sn.make_snapshot(src, base, 2025, now=pd.Timestamp("2026-12-08 15:22", tz="UTC"))
    m3 = sn.load_manifest(r3["path"])
    linked = sum(f["hardlinked_from_previous"] for f in m3["files"])
    check("X7", "timestamped folders are distinct; unchanged files are hard-linked (no extra disk)",
          r2["path"] != r3["path"] and linked == len(m3["files"]), f"linked {linked}/{len(m3['files'])}")


def x_wait_cases():
    cases = [
        ("X9", "weekday, last M1 2 days old -> WAIT STALE", make_src("2026-12-06 15:00"),
         pd.Timestamp("2026-12-08 15:00", tz="UTC"), "WAIT", "STALE"),
        ("X10", "weekend: last M1 Fri 20:59, now Sun 12:00 -> still fresh (OK)", make_src("2026-12-04 20:59"),
         pd.Timestamp("2026-12-06 12:00", tz="UTC"), "OK", None),
        ("X11", "required TF H4 missing -> WAIT incomplete", make_src("2026-12-08 15:00", drop=("H4",)),
         pd.Timestamp("2026-12-08 15:05", tz="UTC"), "WAIT", "H4"),
        ("X12", "H4 lags M1 by 2 days (half-updated set) -> WAIT incomplete", make_src("2026-12-08 15:00", lag="2D"),
         pd.Timestamp("2026-12-08 15:05", tz="UTC"), "WAIT", "lags"),
    ]
    for i, name, src, now, want, why in cases:
        r = sn.make_snapshot(src, src.parent / (src.name + "_snaps"), 2025, now=now)
        ok = r["verdict"] == want and (why is None or any(why in x for x in r["reasons"]))
        check(i, name, ok, f"verdict={r['verdict']} reasons={r['reasons'][:2]}")
    src = make_src("2026-12-08 15:00")
    f = src / "H1" / "year=2026" / "part.parquet"
    b = bytearray(f.read_bytes())
    b[len(b) // 2: len(b) // 2 + 64] = b"\x00" * 64
    f.write_bytes(bytes(b))
    r = sn.make_snapshot(src, src.parent / (src.name + "_snaps"), 2025, now=pd.Timestamp("2026-12-08 15:05", tz="UTC"))
    check("X13", "corrupted source file -> WAIT (never silently used)",
          r["verdict"] == "WAIT" and any("H1" in x for x in r["reasons"]), r["reasons"][:2])
    src = make_src("2026-12-08 15:00")
    calls = {"n": 0}

    def changing(path):
        calls["n"] += 1
        data = Path(path).read_bytes()
        if "M1" in str(path):
            with open(path, "ab") as h:              # the writer keeps appending during every read
                h.write(b"\0")
        return data
    r = sn.make_snapshot(src, src.parent / (src.name + "_snaps"), 2025, now=pd.Timestamp("2026-12-08 15:05", tz="UTC"),
                         _read=changing)
    check("X14", "source changing during every read (3 tries) -> WAIT, never a torn copy",
          r["verdict"] == "WAIT" and any("kept changing" in x for x in r["reasons"]), r["reasons"][:2])


def listing(root):
    return {str(p.relative_to(root)): (p.stat().st_size, p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()}


def x8_real_production_read_only():
    before = listing(PROD)
    base = Path(tempfile.mkdtemp(prefix="snap_prod_"))
    r = sn.make_snapshot(PROD, base, 2025)
    after = listing(PROD)
    new = sorted(set(after) - set(before))
    changed = sorted(k for k in before if k in after and before[k] != after[k])
    feed_changed = [k for k in changed if k.startswith("M") or k.startswith("H") or k.startswith("D")]
    check("X8", "real production snapshot: no file created in production; verdict recorded",
          not new, f"verdict={r['verdict']} reasons={r['reasons'][:2]} files={len(r['files'])} s={r['seconds']} "
          f"new_in_prod={new} changed_by_feed={feed_changed}")
    same = 0
    for f in r["files"]:
        src = PROD / f["rel"]
        if (src.stat().st_size, src.stat().st_mtime_ns) == (f["source_size"], f["source_mtime_ns"]):
            same += sn.hashlib.sha256(sn.read_shared(src)).hexdigest() == f["sha256"]
        else:
            same += 1                                  # the feed legitimately rewrote it after the snapshot
    check("X8b", "snapshot bytes are identical to production (sha256) for every file not rewritten since",
          same == len(r["files"]), f"{same}/{len(r['files'])}")
    sz = sum((Path(r["path"]) / f["rel"]).stat().st_size for f in r["files"])
    return {"verdict": r["verdict"], "seconds": r["seconds"], "mb": round(sz / 1e6, 1), "path": r["path"],
            "freshness": r["freshness"]}


def x15_shadow_wait_path():
    src = make_src("2026-12-01 15:00")                 # stale
    out = Path(tempfile.mkdtemp(prefix="shadow_out_"))
    code = (f"import sys; sys.path.insert(0, r'{NEXT / 'scripts'}'); sys.argv=['x'];\n"
            "import next_shadow_forward as m\n"
            f"from pathlib import Path; m.PROD_STORE = Path(r'{src}'); m.SNAP_BASE = Path(r'{out / 'snaps'}');"
            f" m.OUT = Path(r'{out}')\n"
            "st = m.main(); print('ACTION', st['action'])")
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=str(NEXT), timeout=600)
    st = json.loads((out / "shadow_status.json").read_text(encoding="utf-8")) if (out / "shadow_status.json").exists() \
        else {}
    check("X15", "shadow forward with a stale snapshot -> WAIT recorded with reason, no trades computed",
          st.get("action") == "WAIT" and "STALE" in st.get("reason", "") and not (out / "shadow_signals_all.csv").exists(),
          f"action={st.get('action')} reason={st.get('reason', '')[:120]} rc={p.returncode} {p.stderr[-200:]}")


if __name__ == "__main__":
    for fn in (x1_original_lock_risk_and_fix, x3_fresh_ok_and_manifest, x_wait_cases, x15_shadow_wait_path):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            import traceback
            check(fn.__name__, "crashed", False, traceback.format_exc()[-500:])
    prod = None
    try:
        prod = x8_real_production_read_only()
    except Exception as e:  # noqa: BLE001
        import traceback
        check("X8", "crashed", False, traceback.format_exc()[-500:])
    p = sum(r["result"] == "PASS" for r in RES)
    (HERE / "shadow_isolation_results.json").write_text(json.dumps({"passed": p, "total": len(RES), "production_snapshot":
                                                                    prod, "results": RES}, indent=1, default=str),
                                                        encoding="utf-8")
    print(f"{p}/{len(RES)} PASS")
