"""Trade-management study (skill 11): does breakeven / trailing / partial exits improve a validated configuration?

For one optimised configuration (family, tf, params) the same entries are re-simulated with each management variant
on train / validation / OOS. Variants are FIXED (not optimised) so the comparison cannot overfit; a variant is only
called better when it improves expectancy (R) in all three splits. Configurations whose base has expectancy <= 0 in
both validation and OOS are skipped (management cannot create an edge that the entries do not have).
Research only: results are evidence, never a claim of profitability."""

import json

from agents.backtest_agent import BacktestAgent
from xr.db import now

VARIANTS = {
    "base": {},
    "be_1r": {"be_r": 1.0},
    "trail_1r": {"trail_r": 1.0},
    "trail_1.5r": {"trail_r": 1.5},
    "partial_1r": {"partial_r": 1.0, "partial_frac": 0.5},
    "partial_1r+be": {"partial_r": 1.0, "partial_frac": 0.5, "be_r": 1.0},
}
SPLITS = ("train", "validation", "oos")


class ManageStudy:
    name = "manage_study"

    def __init__(self, settings, db, bt: BacktestAgent = None):
        self.s, self.db = settings, db
        self.bt = bt or BacktestAgent(settings, db)

    def _m(self, family, params, tf, split):
        sp = self.s.splits[split]
        m = self.bt.run(family, params, tf, *sp, split=f"manage:{split}", save_trades=False)["metrics"]
        return {k: m.get(k) for k in ("trades", "expectancy_r", "profit_factor", "max_dd_pct", "net_profit")}

    def run(self, family: str, tf: str, params: dict) -> dict:
        base = {s: self._m(family, params, tf, s) for s in SPLITS}
        if all((base[s].get("expectancy_r") or 0) <= 0 for s in ("validation", "oos")):
            out = {"family": family, "tf": tf, "skipped": "base expectancy <= 0 in validation and OOS"}
            self.db.log(self.name, f"{family} {tf}: skipped (no edge in the entries)")
            return out
        rows = {"base": base}
        for name, extra in VARIANTS.items():
            if name != "base":
                rows[name] = {s: self._m(family, {**params, **extra}, tf, s) for s in SPLITS}
        better = [n for n in rows if n != "base" and all(
            (rows[n][s].get("expectancy_r") or -9) > (base[s].get("expectancy_r") or -9) for s in SPLITS)]
        out = {"family": family, "tf": tf, "params": params, "results": rows, "better_all_splits": better}
        self._write(out)
        self.db.log(self.name, f"{family} {tf}: better in all splits = {better or 'none'}")
        return out

    def _write(self, out):
        d = self.s.root / "reports" / "research" / "manage"
        d.mkdir(parents=True, exist_ok=True)
        lines = [f"# Trade management - {out['family']} {out['tf']} ({now()[:16]} UTC)", "",
                 f"Params: `{json.dumps(out['params'], sort_keys=True)}`", "",
                 "| Variant | " + " | ".join(f"{s} trades / expR / PF / DD%" for s in SPLITS) + " |",
                 "|---|" + "---|" * len(SPLITS)]
        for n, r in out["results"].items():
            lines.append(f"| {n} | " + " | ".join(
                f"{r[s]['trades']} / {r[s]['expectancy_r']} / {r[s]['profit_factor']} / {r[s]['max_dd_pct']}"
                for s in SPLITS) + " |")
        lines += ["", f"Better expectancy in ALL three splits: {', '.join(out['better_all_splits']) or 'none'}",
                  "Research evidence only - not a profitability claim."]
        (d / f"{out['family']}_{out['tf']}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
