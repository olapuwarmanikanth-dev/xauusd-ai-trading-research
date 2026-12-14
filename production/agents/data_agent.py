"""AGENT 4 - Historical Data Agent: imports MT5 / lab history into the UTC store, checks quality, records
provenance, reports coverage. Never fabricates or fills missing bars."""

from pathlib import Path

from xr.config import Settings
from xr.data.importer import import_file
from xr.data.store import Store
from xr.db import DB

LAB_CLEAN = Path.home() / "Downloads" / "xau_strategy_lab" / "data" / "clean"


class DataAgent:
    name = "data"

    def __init__(self, settings: Settings, db: DB):
        self.s, self.db = settings, db
        self.store = Store(settings.path("historical"))

    def import_lab(self, folder: Path = LAB_CLEAN, timeframes=None) -> dict:
        """Read-only import of the lab project's exported MT5 history (server clock -> UTC)."""
        out = {}
        for tf in timeframes or self.s["data"]["timeframes"]:
            src = Path(folder) / f"XAUUSD_{tf}.parquet"
            if not src.exists():
                self.db.log(self.name, f"missing source {src}", "WARN")
                out[tf] = {"error": f"missing {src}"}
                continue
            out[tf] = import_file(src, tf, "lab_parquet", self.store, self.db, self.s["data"]["broker_clock"])
        return out

    def import_csv(self, path: Path, tf: str) -> dict:
        return import_file(path, tf, "mt5_csv", self.store, self.db, self.s["data"]["broker_clock"])

    def coverage(self) -> dict:
        """Per timeframe: years present + latest quality record."""
        cov = {}
        for tf in self.s["data"]["timeframes"]:
            last = self.db.query("SELECT first_utc, last_utc, rows, quality_json FROM datasets WHERE timeframe=? "
                                 "ORDER BY id DESC LIMIT 1", (tf,))
            cov[tf] = {"years": self.store.years(tf), "latest_import": last[0] if last else None}
        return cov
