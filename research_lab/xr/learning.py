"""CONTROLLED SELF-LEARNING (research copy, 2026-12-09).

LearningLedger - every proposed change moves through fixed stages, in order, each with evidence:
  OBSERVE -> DIAGNOSE -> HYPOTHESIS -> RESEARCH -> BACKTEST -> WALK_FORWARD -> OUT_OF_SAMPLE -> PAPER_FORWARD
  -> VALIDATE -> PROPOSE_ACTIVATION -> ACTIVE
  * a stage can't be skipped; REJECTED is terminal from any stage;
  * PAPER_FORWARD needs >= min_forward_trades forward trades in its evidence;
  * ACTIVE needs an explicit operator approval record (name + date) - the agent can never approve itself;
  * events are an append-only, hash-chained journal; if the chain is broken the ledger FAILS CLOSED
    (nothing is treated as ACTIVE) until a human repairs it.

SituationPlaybook - versioned knowledge base of market situations (one immutable JSON file per version + a CURRENT
pointer). Only entries with status VALIDATED_ACTIVE influence decisions; CANDIDATE_FORWARD entries are matched and
logged ("would have") for forward evidence. Rollback = point CURRENT to an earlier version. A damaged version file
falls back to the previous readable version; with none readable the playbook is empty (fail closed)."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

from xr.decision_gates import DecisionJournal

STAGES = ("OBSERVE", "DIAGNOSE", "HYPOTHESIS", "RESEARCH", "BACKTEST", "WALK_FORWARD", "OUT_OF_SAMPLE",
          "PAPER_FORWARD", "VALIDATE", "PROPOSE_ACTIVATION", "ACTIVE")
TERMINAL = ("REJECTED",)


class LedgerError(Exception):
    pass


class LearningLedger:
    def __init__(self, path, min_forward_trades: int = 30):
        self.j = DecisionJournal(path)
        self.min_forward = min_forward_trades

    def _events(self) -> list:
        ok, _ = self.j.verify()
        if not ok:
            raise LedgerError("ledger hash chain broken - fail closed")
        if not self.j.path.exists():
            return []
        with open(self.j.path, encoding="utf-8") as f:
            return [json.loads(x)["record"] for x in f if x.strip()]

    def state(self) -> dict:
        st = {}
        for e in self._events():
            st[e["item"]] = {**st.get(e["item"], {}), "stage": e["stage"], "version": e["version"],
                             "history": st.get(e["item"], {}).get("history", []) + [e["stage"]]}
        return st

    def active_items(self) -> list:
        try:
            return [k for k, v in self.state().items() if v["stage"] == "ACTIVE"]
        except LedgerError:
            return []                                    # fail closed

    def advance(self, item: str, stage: str, reason: str, evidence: dict, expected_benefit: str = "",
                failure_scenarios: str = "", rollback: str = "", operator_approval: dict | None = None) -> dict:
        st = self.state().get(item)
        cur = st["stage"] if st else None
        if cur in TERMINAL or cur == "ACTIVE" and stage != "REJECTED":
            raise LedgerError(f"{item} is {cur}; open a new version instead")
        if stage == "REJECTED":
            pass
        elif stage not in STAGES:
            raise LedgerError(f"unknown stage {stage}")
        else:
            want = STAGES[0] if cur is None else STAGES[STAGES.index(cur) + 1]
            if stage != want:
                raise LedgerError(f"{item}: next stage must be {want}, not {stage} (no skipping)")
        if not evidence:
            raise LedgerError("every stage needs evidence")
        if stage == "PAPER_FORWARD" and int(evidence.get("forward_trades", 0)) < self.min_forward:
            raise LedgerError(f"PAPER_FORWARD needs >= {self.min_forward} forward trades")
        if stage == "ACTIVE":
            if not operator_approval or not operator_approval.get("approved_by") or not operator_approval.get("date"):
                raise LedgerError("ACTIVE requires an explicit operator approval record")
            if operator_approval.get("approved_by", "").lower() in ("agent", "claude", "system", "auto"):
                raise LedgerError("the agent cannot approve its own change")
        version = (st or {}).get("version", 0) + (1 if stage == "OBSERVE" else 0) or 1
        rec = {"item": item, "stage": stage, "version": version, "reason": reason, "evidence": evidence,
               "expected_benefit": expected_benefit, "failure_scenarios": failure_scenarios, "rollback": rollback,
               "operator_approval": operator_approval}
        self.j.append(rec)
        return rec


@dataclass
class Situation:
    sid: str
    conditions: dict                    # as-of feature -> list of allowed values
    warning_signs: list = field(default_factory=list)
    suitable_strategies: list = field(default_factory=list)
    avoid_strategies: list = field(default_factory=list)
    buy_conditions: str = ""
    sell_conditions: str = ""
    wait_conditions: str = ""
    sizing_constraints: str = "RiskEngine limits only (1 % cap, min-lot skip)"
    exit_rules: str = "validated max-hold expiry; broker SL/TP"
    action: str = "INFO"                # WAIT / ALLOW / INFO - what an ACTIVE entry does to a new entry
    confidence: dict = field(default_factory=dict)   # n, mean_R, CI - measured, never invented
    evidence: str = ""
    limitations: str = ""
    status: str = "CANDIDATE_FORWARD"   # REJECTED | CANDIDATE_FORWARD | VALIDATED_ACTIVE

    def applies(self, snap: dict) -> bool:
        for k, allowed in self.conditions.items():
            if snap.get(k) is None or snap.get(k) not in allowed:
                return False
        return True


class SituationPlaybook:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.ptr = self.root / "CURRENT"

    def _file(self, v: int) -> Path:
        return self.root / f"v{v:04d}.json"

    def versions(self) -> list:
        return sorted(int(p.stem[1:]) for p in self.root.glob("v*.json"))

    def current_version(self) -> int:
        try:
            return int(self.ptr.read_text().strip())
        except (OSError, ValueError):
            vs = self.versions()
            return vs[-1] if vs else 0

    def load(self, version: int | None = None) -> tuple:
        """-> (version actually loaded, [Situation]). Damaged file -> previous readable version; none -> (0, [])."""
        v = version or self.current_version()
        for cand in [x for x in reversed(self.versions()) if x <= v]:
            try:
                doc = json.loads(self._file(cand).read_text(encoding="utf-8"))
                return cand, [Situation(**s) for s in doc["situations"]]
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return 0, []

    def save(self, situations: list, reason: str, evidence: str) -> int:
        v = (self.versions()[-1] if self.versions() else 0) + 1
        doc = {"version": v, "reason": reason, "evidence": evidence, "previous": self.current_version(),
               "situations": [asdict(s) for s in situations]}
        tmp = self._file(v).with_suffix(".tmp")
        tmp.write_text(json.dumps(doc, indent=1), encoding="utf-8")
        os.replace(tmp, self._file(v))
        self._point(v)
        return v

    def rollback(self, to_version: int):
        if to_version not in self.versions():
            raise ValueError(f"no version {to_version}")
        self._point(to_version)

    def _point(self, v: int):
        tmp = self.ptr.with_suffix(".tmp")
        tmp.write_text(str(v))
        os.replace(tmp, self.ptr)

    def match(self, snap: dict) -> dict:
        v, sits = self.load()
        hits = [s for s in sits if s.status != "REJECTED" and s.applies(snap)]
        return {"version": v, "active": [s for s in hits if s.status == "VALIDATED_ACTIVE"],
                "candidates": [s for s in hits if s.status == "CANDIDATE_FORWARD"]}
