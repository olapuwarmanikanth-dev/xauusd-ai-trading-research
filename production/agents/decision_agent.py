"""AGENT 8 - Master research decision: leaderboard, failures with reasons, recommendations, reports.
Ranking never uses win rate alone and never in-sample results alone: the score uses VALIDATION + OOS profit
factor and expectancy, penalised by drawdown; only strategies that passed validation can be 'recommended'."""

import json
from datetime import datetime, timezone

from xr.db import now


class DecisionAgent:
    name = "decision"

    def __init__(self, settings, db):
        self.s, self.db = settings, db

    def leaderboard(self, limit: int = 50) -> list:
        runs = self.db.query("SELECT id, config_json, split, metrics_json FROM backtest_runs WHERE status='done' "
                             "AND split IN ('train','validation','oos')")
        by = {}
        for r in runs:
            c, m = json.loads(r["config_json"]), json.loads(r["metrics_json"] or "{}")
            key = (c["family"], c["tf"], json.dumps(c["params"], sort_keys=True))
            by.setdefault(key, {})[r["split"]] = m
        rows = []
        for (fam, tf, params), sp in by.items():
            if not {"validation", "oos"} <= set(sp):
                continue
            v, o = sp["validation"], sp["oos"]
            pf = min(v.get("profit_factor") or 0, o.get("profit_factor") or 0)
            er = min(v.get("expectancy_r") or -9, o.get("expectancy_r") or -9)
            dd = max(v.get("max_dd_pct") or 0, o.get("max_dd_pct") or 0)
            score = round(er * 10 + (pf - 1) * 5 - dd / 20, 3)
            passed = bool(self.db.query(
                "SELECT 1 FROM validations WHERE json_extract(detail_json,'$.family')=? AND "
                "json_extract(detail_json,'$.tf')=? AND json_extract(detail_json,'$.vid') IS NOT NULL "
                "GROUP BY json_extract(detail_json,'$.vid') HAVING MIN(passed)=1 LIMIT 1", (fam, tf)))
            rows.append({"family": fam, "tf": tf, "params": json.loads(params), "score": score,
                         "train_pf": (sp.get("train") or {}).get("profit_factor"), "val_pf": v.get("profit_factor"),
                         "oos_pf": o.get("profit_factor"), "val_exp_r": v.get("expectancy_r"),
                         "oos_exp_r": o.get("expectancy_r"), "max_dd_pct": dd,
                         "trades": sum((x or {}).get("trades", 0) for x in sp.values()), "passed_validation": passed})
        return sorted(rows, key=lambda r: r["score"], reverse=True)[:limit]

    def failures(self) -> list:
        rows = self.db.query("SELECT reason, detail_json, added_utc FROM failed_strategies ORDER BY id DESC")
        out = []
        for r in rows:
            d = json.loads(r["detail_json"] or "{}")
            out.append({"family": d.get("family"), "tf": d.get("tf"), "reasons": r["reason"],
                        "yearly": d.get("yearly"), "when": r["added_utc"]})
        return out

    def recommendations(self) -> list:
        return [r for r in self.leaderboard() if r["passed_validation"]][:5]

    def already_tested(self, config_hash: str) -> bool:
        return bool(self.db.query("SELECT 1 FROM backtest_runs WHERE config_hash=? AND status='done'", (config_hash,)))

    def report(self, kind: str = "daily") -> str:
        lb, fails, recs = self.leaderboard(20), self.failures(), self.recommendations()
        c = self.db.counts()
        ts = datetime.now(timezone.utc)
        lines = [f"# XAUUSD research report ({kind}) - {ts:%Y-%m-%d %H:%M} UTC", "",
                 f"Videos {c.get('videos', 0)} | strategies {c.get('strategies', 0)} | runs {c.get('backtest_runs', 0)} "
                 f"| optimisation trials {c.get('optimization_trials', 0)} | failed {c.get('failed_strategies', 0)}",
                 "", "No result here is a profit promise; only validation + OOS-passing strategies are recommended.", "",
                 "## Recommended for demo forward testing", ""]
        lines += [f"- {r['family']} {r['tf']} {r['params']} (score {r['score']})" for r in recs] or ["- none passed"]
        lines += ["", "## Leaderboard (validation + OOS)", "",
                  "| # | Family | TF | Score | Val PF | OOS PF | Val R | OOS R | Max DD % | Passed |", "|---|---|---|---|---|---|---|---|---|---|"]
        lines += [f"| {i + 1} | {r['family']} | {r['tf']} | {r['score']} | {r['val_pf']} | {r['oos_pf']} | "
                  f"{r['val_exp_r']} | {r['oos_exp_r']} | {r['max_dd_pct']} | {'YES' if r['passed_validation'] else '-'} |"
                  for i, r in enumerate(lb)]
        prior = self.db.query("SELECT s.name, s.origin, v.spec_json FROM strategies s JOIN strategy_versions v ON "
                              "v.strategy_id=s.id WHERE s.origin LIKE 'prior:%' ORDER BY s.id")
        lines += ["", "## Prior research from the other projects (not re-tested blindly)", ""]
        lines += [f"- {r['name']} ({r['origin'][6:]}): {json.loads(r['spec_json']).get('verdict')} - "
                  f"{json.loads(r['spec_json']).get('results')}" for r in prior] or ["- none"]
        lines += ["", "## Failed strategies (latest 20)", ""]
        lines += [f"- {f['family']} {f['tf']}: {f['reasons']}" for f in fails[:20]] or ["- none"]
        folder = {"daily": "daily", "monthly": "monthly"}.get(kind, "rankings")
        path = self.s.path("reports") / folder / f"report_{ts:%Y%m%d_%H%M%S}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines), encoding="utf-8")
        self.db.insert("reports", kind=kind, path=str(path), summary=f"{len(lb)} ranked, {len(recs)} recommended",
                       added_utc=now())
        return str(path)
