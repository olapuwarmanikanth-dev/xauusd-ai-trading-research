"""AGENT 14 - Edge proof (Step 2, 2026-12-07). A configuration is PROVEN only when it passes the 11 base validation
checks AND every gate below. Thresholds live in settings [proof] (justified in docs/STATISTICAL_STANDARDS.md); they
are never lowered by code. Gates run cheapest first and stop at the first failure (expensive random benchmarks only
run for configurations that survived the cheap gates). Every result is appended to `edge_proofs`.

Gates
  base_validation   all 11 checks of agents/validation_agent passed (stored result)
  min_trades        >= min_eval_trades in validation + OOS, >= min_forward_trades in the clean forward period
  deflated_sharpe   train per-trade Sharpe beats the luck benchmark of ALL optimisation trials (DSR >= dsr_min)
  ci_expectancy     bootstrap CI lower bound of expectancy (R, net of swap) on validation + OOS > 0
  realistic_costs   profit factor >= 1 with broker swap + 1 bar latency + spread / slippage x2 (validation + OOS)
  bounds            conservative AND optimistic same-bar rules both keep expectancy > 0 (gap reported)
  forward_holdout   2026 forward period (never used for any choice) expectancy > 0
  random_entry      p <= random_p_max vs random entry times with the same risk geometry
  random_direction  p <= random_p_max vs the same entry times with random direction
  pbo               (selection-level) PBO of the candidate set <= pbo_max - reported for the whole process
Research evidence only - passing is not a profitability claim."""

import json

import numpy as np
import pandas as pd

from agents.regime_lab import RegimeLab, _ns
from agents.validation_agent import monte_carlo
from xr.db import now
from xr.engine import Order, simulate, to_frame
from xr.stats import bootstrap_ci, deflated_sharpe, pbo_cscv, profit_factor

DEFAULTS = {"dsr_min": 0.95, "random_p_max": 0.05, "pbo_max": 0.5, "ci_level": 0.95, "min_eval_trades": 100,
            "min_forward_trades": 30, "random_runs": 100, "min_checks_for_candidates": 8}
EVAL = ("validation", "oos")


class ProofAgent:
    name = "proof"

    def __init__(self, settings, db):
        self.s, self.db = settings, db
        self.cfg = {**DEFAULTS, **(settings.raw.get("proof") or {})}
        self.lab = RegimeLab(settings, db)
        self.bt = self.lab.bt

    # ------------------------------------------------ helpers
    def base_passed(self, family, tf, params) -> bool:
        p = json.dumps(params, sort_keys=True)
        for (d,) in self.db.con.execute("SELECT detail_json FROM validations WHERE check_name='min_trades_train'"):
            j = json.loads(d)
            if j.get("family") == family and j.get("tf") == tf and json.dumps(j.get("params"), sort_keys=True) == p:
                vid = j.get("vid")
                rows = [r for r in self.db.con.execute("SELECT passed, detail_json FROM validations")
                        if json.loads(r[1]).get("vid") == vid]
                return bool(rows) and all(r[0] for r in rows)
        return False

    def split_trades(self, c, **cost_kw) -> pd.DataFrame:
        if not cost_kw:
            tr = self.lab.trades(c).copy()
        else:
            tr = self.bt.trades(c["family"], c["params"], c["tf"], "2014-01-01", str(self.lab.end.date()),
                                self.bt.costs(**cost_kw))
        if tr.empty:
            return tr
        tr["entry_utc"] = pd.to_datetime(tr.entry_utc, utc=True)
        tr["exit_utc"] = pd.to_datetime(tr.exit_utc, utc=True)
        tr["split"] = self.lab.split_of(tr.entry_utc)
        if "r_net" not in tr:
            tr["r_net"] = tr.r
        return tr

    def _random(self, tr: pd.DataFrame, mode: str, runs: int, seed: int = 21) -> dict:
        t = tr[tr.split.isin(["validation", "oos", "forward"])]
        if len(t) < 30:
            return {"p_value": None}
        a, b = t.entry_utc.min(), t.exit_utc.max() + pd.Timedelta(days=15)
        m1 = self.bt.store.read("M1", a, b)
        h4 = self.bt.store.read("H4", a, b)
        closes = _ns(h4.time + pd.Timedelta(hours=4))
        closes = closes[closes < _ns([t.entry_utc.max()])[0]]
        m1t = _ns(m1.time)
        ent = _ns(t.entry_utc)
        risk = (t.entry - t.stop).abs().to_numpy()
        tgt = (t.target - t.entry).abs().to_numpy()
        hold = float(np.percentile((t.exit_utc - t.entry_utc).dt.total_seconds(), 95))
        dirs = t.direction.to_numpy()
        rng = np.random.default_rng(seed)
        real = float(t.r.mean())
        costs = self.bt.costs()
        means = []
        for _ in range(runs):
            orders = []
            for k in range(len(t)):
                c64 = rng.choice(closes) if mode == "entry" else ent[k]
                d = int(dirs[rng.integers(len(dirs))]) if mode == "entry" else int(rng.choice([-1, 1]))
                i = np.searchsorted(m1t, c64)
                if i >= len(m1):
                    continue
                ts = pd.Timestamp(c64).tz_localize("UTC")
                px = float(m1.open.iat[i])
                tg = px + d * tgt[k] if np.isfinite(tgt[k]) and tgt[k] > 0 else None
                orders.append(Order(time=ts, direction=d, stop=px - d * risk[k], target=tg,
                                    expire=ts + pd.Timedelta(seconds=hold)))
            fr = to_frame(simulate(sorted(orders, key=lambda o: o.time), m1, costs), 0.01, costs)
            means.append(float(fr.r.mean()) if len(fr) else 0.0)
        means = np.array(means)
        return {"real_mean_r": round(real, 3), "random_mean_r": round(float(means.mean()), 3),
                "random_p95_r": round(float(np.percentile(means, 95)), 3),
                "p_value": round(float((means >= real).mean()), 3), "runs": runs}

    # ------------------------------------------------ one configuration
    def prove(self, c: dict, n_trials: int, var_sr: float) -> dict:
        cfg, checks, detail = self.cfg, {}, {}
        tr = self.split_trades(c)
        ev, fw, trn = tr[tr.split.isin(EVAL)], tr[tr.split == "forward"], tr[tr.split == "train"]

        def gate(name, ok, info):
            checks[name] = bool(ok)
            detail[name] = info
            return bool(ok)

        steps = [
            lambda: gate("base_validation", self.base_passed(c["family"], c["tf"], c["params"]),
                         "all 11 stored validation checks"),
            lambda: gate("min_trades", len(ev) >= cfg["min_eval_trades"] and len(fw) >= cfg["min_forward_trades"],
                         {"eval_trades": len(ev), "forward_trades": len(fw)}),
            lambda: (lambda d: gate("deflated_sharpe", (d.get("dsr") or 0) >= cfg["dsr_min"], d))(
                deflated_sharpe(trn.r.to_numpy(), n_trials, var_sr)),
            lambda: (lambda ci: gate("ci_expectancy", (ci.get("lo") or -1) > 0, ci))(
                bootstrap_ci(ev.r_net.to_numpy(), level=cfg["ci_level"])),
        ]

        def realistic():
            st = self.split_trades(c, spread_mult=2.0, slip_mult=2.0, realistic=True)
            e = st[st.split.isin(EVAL)]
            pf = profit_factor(e.r_net.to_numpy()) if len(e) else 0.0
            return gate("realistic_costs", pf >= 1.0, {"pf_net": round(pf, 3), "trades": len(e),
                                                        "swap_usd": round(float(e.get("swap_usd", pd.Series(0.0)).sum()), 2)})

        def bounds():
            from xr.tickcheck import resolve
            co = self.split_trades(c, ambiguity="conservative")
            op = self.split_trades(c, ambiguity="optimistic")
            e_c, e_o = co[co.split.isin(EVAL)].r.mean(), op[op.split.isin(EVAL)].r.mean()
            recent = co[co.exit_utc >= pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=360)]
            ticks = resolve(recent) if int(recent.get("ambiguous", pd.Series(dtype=bool)).sum()) else {"ambiguous": 0}
            return gate("bounds", e_c > 0 and e_o > 0, {"conservative_exp_r": round(float(e_c), 4),
                                                        "optimistic_exp_r": round(float(e_o), 4),
                                                        "ambiguous_trades": int(co.ambiguous.sum()),
                                                        "tick_resolution_last_12m": ticks})

        steps += [realistic, bounds,
                  lambda: gate("forward_holdout", len(fw) > 0 and fw.r_net.mean() > 0,
                               {"trades": len(fw), "exp_r": round(float(fw.r_net.mean()), 4) if len(fw) else None,
                                "pf": round(profit_factor(fw.r_net.to_numpy()), 3) if len(fw) else None}),
                  lambda: (lambda r: gate("random_entry", r.get("p_value") is not None and
                                          r["p_value"] <= cfg["random_p_max"], r))(
                      self._random(tr, "entry", cfg["random_runs"])),
                  lambda: (lambda r: gate("random_direction", r.get("p_value") is not None and
                                          r["p_value"] <= cfg["random_p_max"], r))(
                      self._random(tr, "direction", cfg["random_runs"]))]
        stopped = None
        diagnostics_only = not self.base_passed(c["family"], c["tf"], c["params"])
        for i, st in enumerate(steps):
            ok = st()
            # base failures still get the cheap diagnostics (gates 2-4) for the research report, never the
            # expensive random benchmarks
            if diagnostics_only and i >= 3:
                stopped = "base_validation"
                break
            if not ok and not diagnostics_only:
                stopped = list(checks)[-1]
                break
        mc = monte_carlo(tr[tr.split.isin(EVAL + ("forward",))].r_net.to_numpy() * 5.0,
                         self.s["account"]["start_balance"], 500)
        passed = all(checks.values()) and len(checks) == 10
        rec = {"strategy": f"{c['family']} {c['tf']}", "passed": passed, "stopped_at": stopped, "checks": checks,
               "detail": {**detail, "monte_carlo_1pct_risk": mc}}
        self.db.insert("edge_proofs", family=c["family"], tf=c["tf"], params_json=c["params"], passed=int(passed),
                       checks_json=checks, detail_json=rec["detail"], added_utc=now())
        return rec

    # ------------------------------------------------ all candidates
    def run(self, min_checks: int = None) -> dict:
        cands = self.lab.candidates(min_checks or self.cfg["min_checks_for_candidates"])
        n_trials = self.db.con.execute("SELECT COUNT(*) FROM optimization_trials").fetchone()[0]
        var_sr = self.lab._sr_var_per_trade()
        res = [self.prove(c, n_trials, var_sr) for c in cands]
        monthly = {}
        for c in cands:                                   # PBO on monthly R of the candidate set (train + validation)
            tr = self.split_trades(c)
            tr = tr[tr.split.isin(["train", "validation"])]
            monthly[f"{c['family']} {c['tf']}"] = tr.groupby(tr.exit_utc.dt.strftime("%Y-%m")).r.sum()
        m = pd.DataFrame(monthly).fillna(0.0).sort_index()
        pbo = pbo_cscv(m.to_numpy(), 8) if len(m.columns) > 1 else {"pbo": None}
        out = {"created_utc": now(), "n_trials": n_trials, "var_sr": round(var_sr, 5), "pbo": pbo,
               "pbo_ok": pbo.get("pbo") is not None and pbo["pbo"] <= self.cfg["pbo_max"],
               "thresholds": self.cfg, "results": res, "proven": [r["strategy"] for r in res if r["passed"]]}
        self.write(out)
        return out

    def write(self, out):
        (self.s.root / "knowledge" / "edge_proof.json").write_text(json.dumps(out, indent=1, default=str),
                                                                  encoding="utf-8")
        names = ["base_validation", "min_trades", "deflated_sharpe", "ci_expectancy", "realistic_costs", "bounds",
                 "forward_holdout", "random_entry", "random_direction"]
        L = [f"# Edge proof ({out['created_utc'][:16]} UTC)", "",
             "A configuration is PROVEN only if every gate passes. Gates stop at the first failure (cheap first);",
             "configurations that failed base validation get diagnostics only. Research evidence, not a profit claim.",
             "", f"Optimisation trials behind the selection: {out['n_trials']}; variance of per-trade Sharpe across "
             f"tried configurations {out['var_sr']}.",
             f"PBO of the candidate set (CSCV, 8 blocks, monthly R, train+validation): {out['pbo'].get('pbo')} "
             f"({'ok' if out['pbo_ok'] else 'TOO HIGH - selection likely overfit'}; max {out['thresholds']['pbo_max']}).",
             "", f"**Proven: {', '.join(out['proven']) or 'none'}**", "",
             "| Strategy | " + " | ".join(names) + " | stopped at |", "|---|" + "---|" * (len(names) + 1)]
        for r in out["results"]:
            cells = ["PASS" if r["checks"].get(n) else ("fail" if n in r["checks"] else "-") for n in names]
            L.append(f"| {r['strategy']} | " + " | ".join(cells) + f" | {r['stopped_at'] or '-'} |")
        L += ["", "## Key numbers", "", "| Strategy | DSR | CI exp R (lo..hi) | forward exp R / trades |", "|---|---|---|---|"]
        for r in out["results"]:
            d = r["detail"]
            ds = d.get("deflated_sharpe", {})
            ci = d.get("ci_expectancy", {})
            fw = d.get("forward_holdout", {})
            L.append(f"| {r['strategy']} | {ds.get('dsr', '-')} | {ci.get('lo', '-')}..{ci.get('hi', '-')} | "
                     f"{fw.get('exp_r', '-') if isinstance(fw, dict) else '-'} / "
                     f"{fw.get('trades', '-') if isinstance(fw, dict) else '-'} |")
        txt = "\n".join(L) + "\n"
        (self.s.root / "docs" / "EDGE_PROOF.md").write_text(txt, encoding="utf-8")
        d = self.s.root / "reports" / "research" / "proof"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"edge_proof_{out['created_utc'][:10]}.md").write_text(txt, encoding="utf-8")
