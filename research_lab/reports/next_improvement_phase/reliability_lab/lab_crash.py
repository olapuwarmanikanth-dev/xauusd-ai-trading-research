"""RELIABILITY LAB - crash / data-integrity / recovery tests (research copy only, 2026-12-10).

Staged production code (prod_snapshot/), disposable temp roots, real NEXT M1 bars. Production data, DB and processes
are never touched; nothing here deletes anything outside its own temp folder.

C1 interrupted atomic write (crash before / between the two renames)       -> data readable, nothing lost
C2 damaged year files: truncated, zero-filled, flipped bytes inside a data page -> read result, Doctor detection
C3 Doctor auto-repair (opt-in): from .prev, from newest backups/full_*, no copy  -> repaired / reported, broken copy kept
C4 power cut with an OPEN trade: M1 file destroyed (no .prev) -> loop errors -> Doctor repairs from a backup ->
   new trader process from the DB -> outcome identical to the uninterrupted run, no duplicate order
C5 feed / internet outage covering the stop hit -> bars arrive late in one batch -> exit at the true bar time / price
Usage: python lab_crash.py"""

import json
import os
import shutil
import sys
import tempfile
import traceback
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

LAB = Path(__file__).resolve().parent
sys.path.insert(0, str(LAB))
import lab_lifecycle as LL                           # noqa: E402  (puts prod_snapshot first on sys.path)
from agents.doctor import Doctor                     # noqa: E402
from xr.data import store as store_mod              # noqa: E402
from xr.data.store import Store                      # noqa: E402

RES = {}


def rec(name, ok, **info):
    RES[name] = {"PASS": bool(ok), **info}
    print(name, "PASS" if ok else "FAIL", {k: v for k, v in info.items() if k != "trace"})


def tmp():
    return Path(tempfile.mkdtemp(prefix="lab_crash_"))


def real_m1(days=3):
    a = pd.Timestamp("2026-07-27", tz="UTC")
    return LL.bars("M1", a, a + pd.Timedelta(days=days)).reset_index(drop=True)


def same(a, b):
    return len(a) == len(b) and (a.time.values == b.time.values).all() and (a.close.values == b.close.values).all()


# ------------------------------------------------------------------ C1
def c1():
    for where in ("before_renames", "between_renames"):
        root = tmp()
        try:
            st = Store(root / "hist")
            old, new = real_m1(1), real_m1(2)
            st.write_year("M1", 2026, old)
            calls = {"n": 0}
            real_replace = os.replace

            def boom(a, b):
                calls["n"] += 1
                if where == "before_renames" or calls["n"] == 2:
                    raise OSError("simulated power cut")
                return real_replace(a, b)
            store_mod.os.replace = boom
            try:
                st.write_year("M1", 2026, new)
            except OSError:
                pass
            finally:
                store_mod.os.replace = real_replace
            got = st.read("M1")
            d = Doctor(LL.settings_for(root), LL.DB(root / "d.sqlite"), fix=False)
            d.check_data_integrity()
            note = d.notes[-1]["status"]
            st.write_year("M1", 2026, new)                       # the next normal write recovers fully
            after = st.read("M1")
            rec(f"C1_interrupted_write_{where}", same(got, old) and same(after, new) and "1 leftover .tmp" in note,
                read_during=("old data intact" if same(got, old) else "WRONG"), doctor=note,
                next_write_ok=same(after, new))
        except Exception as e:  # noqa: BLE001
            rec(f"C1_interrupted_write_{where}", False, error=repr(e), trace=traceback.format_exc()[-800:])
        finally:
            shutil.rmtree(root, ignore_errors=True)


# ------------------------------------------------------------------ C2 + C3
def damage(f, kind):
    b = bytearray(f.read_bytes())
    if kind == "truncated":
        f.write_bytes(bytes(b[: len(b) // 2]))
    elif kind == "zero_filled":
        f.write_bytes(b"PAR1" + b"\0" * (len(b) - 4))
    elif kind == "flipped_bytes_in_data":
        mid = len(b) // 3
        for k in range(mid, mid + 64):
            b[k] ^= 0xFF
        f.write_bytes(bytes(b))


def c2_c3():
    for kind in ("truncated", "zero_filled", "flipped_bytes_in_data"):
        root = tmp()
        try:
            st = Store(root / "hist")
            v1, v2 = real_m1(1), real_m1(2)
            st.write_year("M1", 2026, v1)
            st.write_year("M1", 2026, v2)                          # .prev = v1
            f = root / "hist/M1/year=2026/part.parquet"
            damage(f, kind)
            try:
                got = st.read("M1")
                read = "fell back to .prev (older copy)" if same(got, v1) else (
                    "SILENT WRONG DATA" if not same(got, v2) else "read current OK")
            except Exception as e:  # noqa: BLE001
                read = f"raised {type(e).__name__}"
            d = Doctor(LL.settings_for(root), LL.DB(root / "d.sqlite"), fix=True)   # production default: report only
            d.check_data_integrity()
            detected = any(b["kind"] == "data file damaged" for b in d.bugs)
            untouched = not (root / "backups/corrupt_auto").exists()
            rec(f"C2_{kind}_detect_report_only", detected and untouched, store_read=read, doctor_detected=detected,
                file_untouched=untouched)
            d = Doctor(LL.settings_for(root), LL.DB(root / "d.sqlite"), fix=True)
            d.cfg["auto_repair"] = True
            d.check_data_integrity()
            try:
                ok_after = same(st.read("M1"), v1)
            except Exception:  # noqa: BLE001
                ok_after = False
            kept = list((root / "backups/corrupt_auto").rglob("part.parquet"))
            rec(f"C3_{kind}_auto_repair_from_prev", detected and ok_after and len(kept) == 1,
                repaired_to_prev=ok_after, broken_copy_kept=len(kept) == 1, note=d.notes[-1]["status"])
        except Exception as e:  # noqa: BLE001
            rec(f"C2_C3_{kind}", False, error=repr(e), trace=traceback.format_exc()[-800:])
        finally:
            shutil.rmtree(root, ignore_errors=True)
    # no .prev: newest valid full backup wins; nothing valid -> reported, file left as is
    root = tmp()
    try:
        st = Store(root / "hist")
        st.write_year("M1", 2026, real_m1(2))
        f = root / "hist/M1/year=2026/part.parquet"
        (root / "hist/M1/year=2026/part.parquet.prev").unlink(missing_ok=True)
        rel = f.relative_to(root)
        for name, n in (("full_20260101_000000", 1), ("full_20260301_000000", 2)):
            b = root / "backups" / name / rel
            b.parent.mkdir(parents=True)
            real_m1(n).to_parquet(b, index=False)
        bad = root / "backups/full_20260401_000000" / rel            # newest backup is itself damaged
        bad.parent.mkdir(parents=True)
        bad.write_bytes(b"PAR1" + b"\0" * 500)
        damage(f, "zero_filled")
        d = Doctor(LL.settings_for(root), LL.DB(root / "d.sqlite"), fix=True)
        d.cfg["auto_repair"] = True
        d.check_data_integrity()
        rec("C3_no_prev_uses_newest_VALID_backup", same(st.read("M1"), real_m1(2)), note=d.notes[-1]["status"])
        damage(f, "zero_filled")
        shutil.rmtree(root / "backups/full_20260101_000000")
        shutil.rmtree(root / "backups/full_20260301_000000")
        before = f.read_bytes()
        d = Doctor(LL.settings_for(root), LL.DB(root / "d.sqlite"), fix=True)
        d.cfg["auto_repair"] = True
        d.check_data_integrity()
        rec("C3_no_valid_copy_reported_not_touched", f.read_bytes() == before and
            any("NO valid .prev" in b["error"] for b in d.bugs), bugs=[b["error"] for b in d.bugs])
    except Exception as e:  # noqa: BLE001
        rec("C3_backup_paths", False, error=repr(e), trace=traceback.format_exc()[-800:])
    finally:
        shutil.rmtree(root, ignore_errors=True)


# ------------------------------------------------------------------ C4 + C5 (open trade)
def setup_case(cid):
    ref = LL._row(pd.read_csv(LL.REF).set_index("client_id"), cid)
    root = tmp()
    ent, ext = pd.Timestamp(ref.entry_utc), pd.Timestamp(ref.exit_utc)
    a, b = ent.floor("D") - pd.Timedelta(days=6), ext + pd.Timedelta(days=1)
    m1, h1 = LL.bars("M1", a, b), LL.bars("H1", a - pd.Timedelta(days=5), b)
    st = Store(root / "hist")
    for tf, df in (("M1", m1), ("H1", h1)):
        for y, g in df.groupby(df.time.dt.year):
            st.write_year(tf, int(y), g.reset_index(drop=True))
    side = 1 if ref.side == "BUY" else -1
    plan = {"side": side, "entry": float(ref.planned_entry), "stop": float(ref.stop), "target": float(ref.target),
            "strategy": ref.strategy, "expire": str(pd.Timestamp(ref.expire)), "tf": ref.tf, "max_hold": int(ref.max_hold)}
    slot = (ent - pd.Timedelta(minutes=1)).floor("15min")
    m1 = st.read("M1", a, b)
    k0 = int((m1.time < slot - pd.Timedelta(minutes=15)).sum())
    return ref, root, st, plan, slot, m1, k0


def closed_outcome(db):
    j = db.query("SELECT outcome_json FROM trade_journal WHERE kind='closed'")
    return [json.loads(r["outcome_json"]) for r in j], db.query("SELECT client_id, status FROM orders")


def c4():
    ref, root, st, plan, slot, m1, k0 = setup_case(LL.CASES["SL"])
    try:
        tr, de, db, s = LL.build(root, plan, slot)
        state = {}
        mid = int((m1.time < pd.Timestamp(ref.entry_utc) + pd.Timedelta(hours=20)).sum())
        LL.run_window(tr, m1, k0, mid, state)
        assert len(tr.broker.positions()) == 1
        # backup taken earlier (like the nightly full backup), then the power cut destroys the live M1 file
        y = int(m1.time.iat[mid].year)
        f = root / f"hist/M1/year={y}/part.parquet"
        bdir = root / "backups/full_20260729_030000" / f.relative_to(root)
        bdir.parent.mkdir(parents=True)
        st_backup = m1[m1.time < m1.time.iat[mid] - pd.Timedelta(hours=6)]
        st_backup[st_backup.time.dt.year == y].to_parquet(bdir, index=False)
        for p in f.parent.glob("part.parquet.prev"):
            p.unlink()                                        # worst case: no .prev either
        damage(f, "zero_filled")
        del tr, de
        tr, de, db, s = LL.build(root, plan, slot, db=db)       # restarted process
        tr.restore_broker()
        errors = 0
        try:
            st.read("M1")
        except Exception:  # noqa: BLE001
            errors += 1                                       # the live loop would count errors and exit after 20
        d = Doctor(LL.settings_for(root), LL.DB(root / "d.sqlite"), fix=True)
        d.cfg["auto_repair"] = True
        d.check_data_integrity()
        repaired = st.read("M1")
        refill = m1[m1.time.dt.year == y]                    # the MT5 feed refills the missing recent bars
        merged = pd.concat([repaired, refill]).drop_duplicates("time").sort_values("time").reset_index(drop=True)
        st.write_year("M1", y, merged)
        tr, de, db, s = LL.build(root, plan, slot, again=state["last_m1"].floor("15min") + pd.Timedelta(minutes=15),
                                 db=db)
        restored = tr.restore_broker()
        LL.run_window(tr, m1, mid, len(m1), state)
        outs, orders = closed_outcome(db)
        o = outs[-1] if outs else {}
        ok = (errors == 1 and restored and len(orders) == 1 and o.get("reason") == ref.reason and
              pd.Timestamp(o.get("exit_utc")) == pd.Timestamp(ref.exit_utc) and abs(o.get("exit") - ref.exit) <= 0.02)
        rec("C4_power_cut_with_open_trade_repair_restart_same_outcome", ok, read_error_before_repair=errors == 1,
            doctor=d.notes[-1]["status"], restored=restored, orders=orders,
            exit=[o.get("reason"), o.get("exit_utc"), o.get("exit")], reference=[ref.reason, str(ref.exit_utc), ref.exit])
    except Exception as e:  # noqa: BLE001
        rec("C4_power_cut_with_open_trade", False, error=repr(e), trace=traceback.format_exc()[-1200:])
    finally:
        shutil.rmtree(root, ignore_errors=True)


def c5():
    ref, root, st, plan, slot, m1, k0 = setup_case(LL.CASES["SL"])
    try:
        tr, de, db, s = LL.build(root, plan, slot)
        state = {}
        x = pd.Timestamp(ref.exit_utc)
        out_a = int((m1.time < x - pd.Timedelta(hours=4)).sum())
        out_b = int((m1.time < x + pd.Timedelta(hours=2)).sum())
        LL.run_window(tr, m1, k0, out_a, state)
        # outage: no cycles, no bars for 6 h (the stop is hit inside it); then everything arrives in ONE batch
        LL.ta.replay(tr, LL.SPEC, m1.iloc[out_a:out_b], tr.s.raw["costs"]["spread_floor"])
        state["last_m1"] = m1.time.iat[out_b - 1]
        tr.persist()
        tr.cycle(state["last_m1"] + pd.Timedelta(minutes=1), price=float(m1.close.iat[out_b - 1]), spread=0.3)
        state["last_m15"] = str(state["last_m1"].floor("15min"))
        LL.run_window(tr, m1, out_b, len(m1), state)
        outs, orders = closed_outcome(db)
        o = outs[-1] if outs else {}
        ok = (len(orders) == 1 and o.get("reason") == ref.reason and pd.Timestamp(o.get("exit_utc")) == x and
              abs(o.get("exit") - ref.exit) <= 0.02)
        rec("C5_feed_outage_over_stop_hit_exit_at_true_bar", ok, exit=[o.get("reason"), o.get("exit_utc"), o.get("exit")],
            reference=[ref.reason, str(ref.exit_utc), ref.exit], orders=orders)
    except Exception as e:  # noqa: BLE001
        rec("C5_feed_outage", False, error=repr(e), trace=traceback.format_exc()[-1200:])
    finally:
        shutil.rmtree(root, ignore_errors=True)


def main():
    c1()
    c2_c3()
    c4()
    c5()
    (LAB / "crash_results.json").write_text(json.dumps(RES, indent=1, default=str), encoding="utf-8")
    print(f"{sum(v['PASS'] for v in RES.values())}/{len(RES)} PASS")


if __name__ == "__main__":
    main()
