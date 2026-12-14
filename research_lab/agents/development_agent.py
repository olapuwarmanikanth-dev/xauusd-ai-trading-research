"""AGENT 3 - Strategy development: a structured spec becomes a VERSIONED configuration of a vetted library family
(strategies/library.py). Code from videos is never executed; a concept without a library family is reported as
"needs a new family" (a developer adds it with tests). Configurations are validated before any backtest."""

import json

from strategies import library
from xr.db import now


class DevelopmentAgent:
    name = "development"

    def __init__(self, settings, db):
        self.s, self.db = settings, db

    def build(self, strategy_version_id: int, timeframes=("M15", "H1")) -> list:
        row = self.db.query("SELECT v.*, s.name FROM strategy_versions v JOIN strategies s ON s.id=v.strategy_id "
                            "WHERE v.id=?", (strategy_version_id,))
        if not row:
            return [{"error": "unknown strategy version"}]
        spec = json.loads(row[0]["spec_json"])
        fams = [f for f in spec.get("candidate_families", []) if f in library.FAMILIES]
        if not fams:
            self.db.log(self.name, f"{row[0]['name']}: no library family matches - needs a new family", "WARN")
            return [{"strategy_version_id": strategy_version_id, "status": "needs new family",
                     "missing": spec.get("missing")}]
        out = []
        for fam in fams:
            params = dict(library.DEFAULTS[fam])
            errs = library.validate_params(fam, params)
            for tf in timeframes:
                out.append({"strategy_version_id": strategy_version_id, "family": fam, "tf": tf, "params": params,
                            "status": "invalid" if errs else "ready", "errors": errs})
        with self.db.tx() as c:
            c.execute("UPDATE strategy_versions SET code_ref=? WHERE id=?",
                      (json.dumps([f"strategies.library:{f}" for f in fams]), strategy_version_id))
        self.db.log(self.name, f"version {strategy_version_id}: {len(out)} configurations")
        return out

    def register_library(self) -> int:
        """Independent (non-video) strategies: one strategy + version 1 per library family."""
        n = 0
        for fam, p in library.DEFAULTS.items():
            name = f"library:{fam}"
            if self.db.query("SELECT 1 FROM strategies WHERE name=?", (name,)):
                continue
            src = library.SOURCES3.get(fam)
            sid = self.db.insert("strategies", name=name, family=fam, origin=f"github:{src[0]}" if src and "github"
                                 in src[0] else f"public:{src[0]}" if src else "library", source_video_id=None,
                                 description=f"original rule: {src[1]}" if src else library.FAMILIES[fam][0].__doc__,
                                 added_utc=now())
            self.db.insert("strategy_versions", strategy_id=sid, version=1, spec_json={"family": fam, "params": p},
                           missing_rules_json=[], code_ref=f"strategies.library:{fam}", added_utc=now())
            n += 1
        return n
