"""Full backup + restore test (Step 12, 2026-12-07).

full_backup() writes backups/full_<UTC>/ with:
  database.sqlite3        online SQLite backup (consistent while agents keep writing)
  files.zip               knowledge/, config/, data/context, data/trader, data/processed, data/macro, PROGRESS / docs
  historical.zip          data/historical parquet store (only with include_history=True; weekly from the Doctor)
  MANIFEST.json           sha256 + size of every member and of the database copy
restore_test() unpacks a backup into a scratch folder and proves it is usable: manifest hashes match, the database
passes PRAGMA integrity_check and has the same table row counts as recorded, every parquet file opens.
Old full backups are pruned to `keep` only AFTER a newer one passed its restore test."""

import hashlib
import json
import shutil
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

FILE_DIRS = ("knowledge", "config", "data/context", "data/trader", "data/processed", "data/macro", "docs")
FILE_ROOT = ("PROGRESS.md", "main.py")


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _zip(root: Path, out: Path, rels, stored=False) -> dict:
    man = {}
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED) as z:
        for rel in rels:
            base = root / rel
            items = [base] if base.is_file() else sorted(x for x in base.rglob("*") if x.is_file()) if base.is_dir() else []
            for f in items:
                if "__pycache__" in f.parts or f.suffix in (".tmp", ".lock"):
                    continue
                arc = f.relative_to(root).as_posix()
                z.write(f, arc)
                man[arc] = {"sha256": _sha(f), "bytes": f.stat().st_size}
    return man


def full_backup(root: Path, db, dest: Path = None, include_history: bool = False) -> Path:
    root = Path(root)
    dest = Path(dest or root / "backups")
    need = sum(f.stat().st_size for f in (root / "database").glob("*.sqlite3")) * 1.5
    if shutil.disk_usage(dest.parent if dest.parent.exists() else root).free < need + 2e9:
        raise OSError("not enough free disk for a full backup (kept the old ones)")
    out = dest / f"full_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}"
    out.mkdir(parents=True)
    dbc = out / "database.sqlite3"
    if db.con.in_transaction:
        db.con.rollback()
    with closing(sqlite3.connect(dbc)) as c:
        db.con.backup(c)
    with closing(sqlite3.connect(dbc)) as c:
        c.execute("PRAGMA journal_mode=DELETE")            # self-contained single file (no -wal side file)
        tables = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        counts = {t: c.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables}
    man = {"created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "database": {"sha256": _sha(dbc), "bytes": dbc.stat().st_size, "counts": counts},
           "files": _zip(root, out / "files.zip", FILE_DIRS + FILE_ROOT)}
    if include_history:
        man["historical"] = _zip(root, out / "historical.zip", ("data/historical",), stored=True)
    (out / "MANIFEST.json").write_text(json.dumps(man, indent=1), encoding="utf-8")
    return out


def restore_test(backup_dir: Path) -> dict:
    b = Path(backup_dir)
    man = json.loads((b / "MANIFEST.json").read_text(encoding="utf-8"))
    errors = []
    if _sha(b / "database.sqlite3") != man["database"]["sha256"]:
        errors.append("database copy hash mismatch")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        shutil.copy2(b / "database.sqlite3", tmp / "db.sqlite3")
        with closing(sqlite3.connect(tmp / "db.sqlite3")) as c:
            if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                errors.append("restored database fails integrity_check")
            for t, n in man["database"]["counts"].items():
                if c.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] != n:
                    errors.append(f"row count differs in {t}")
        parquet = 0
        for zname, key in (("files.zip", "files"), ("historical.zip", "historical")):
            if key not in man:
                continue
            with zipfile.ZipFile(b / zname) as z:
                bad = z.testzip()
                if bad:
                    errors.append(f"{zname}: corrupt member {bad}")
                z.extractall(tmp / key)
            for arc, meta in man[key].items():
                f = tmp / key / arc
                if not f.exists() or _sha(f) != meta["sha256"]:
                    errors.append(f"{arc}: missing or hash mismatch")
                elif f.suffix == ".parquet":
                    import pandas as pd
                    pd.read_parquet(f)
                    parquet += 1
    return {"ok": not errors, "errors": errors[:20], "files": len(man["files"]),
            "historical_files": len(man.get("historical", {})), "parquet_opened": parquet,
            "db_tables": len(man["database"]["counts"])}


def prune(dest: Path, keep: int = 3) -> list:
    """Remove the oldest full backups beyond `keep` - only folders this module created (full_YYYYmmdd_HHMMSS)."""
    olds = sorted(p for p in Path(dest).glob("full_*") if p.is_dir() and (p / "MANIFEST.json").exists())[:-keep]
    for p in olds:
        shutil.rmtree(p)
    return [p.name for p in olds]
