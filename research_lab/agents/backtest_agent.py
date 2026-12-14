"""AGENT 5 - Backtesting: one strategy configuration over a date range, one year at a time (8 GB RAM).
Signals on the strategy timeframe (with warm-up from the previous year), execution on M1 with costs.
Every run is stored (backtest_runs + trades). An identical configuration (same hash) is not re-run."""

import hashlib
import json

import pandas as pd

from strategies import library
from xr.data.store import Store
from xr.db import DB, now
from xr.engine import Costs, simulate, to_frame
from xr.metrics import summary

WARMUP_BARS = 400


def config_hash(cfg: dict) -> str:
    return hashlib.sha256(json.dumps(cfg, sort_keys=True, default=str).encode()).hexdigest()[:16]


class BacktestAgent:
    name = "backtest"

    def __init__(self, settings, db: DB, store: Store = None):
        self.s, self.db = settings, db
        self.store = store or Store(settings.path("historical"))

    def costs(self, spread_mult: float = 1.0, slip_mult: float = 1.0, realistic: bool = False,
              ambiguity: str = None) -> Costs:
        """Default = the costs every stored result used. realistic=True adds the verified broker swap and one bar of
        latency (Step 3); ambiguity overrides the same-bar SL/TP rule ("optimistic" bound)."""
        c = self.s["costs"]
        k = {}
        if realistic:
            r = self.s.raw.get("costs_realistic") or {}
            k = {"swap_long": r.get("swap_long_usd_per_lot", 0.0), "swap_short": r.get("swap_short_usd_per_lot", 0.0),
                 "triple_swap_weekday": r.get("triple_swap_weekday", 2), "delay_bars": r.get("delay_bars", 0),
                 "ambiguity": r.get("ambiguity", "conservative")}
        if ambiguity:
            k["ambiguity"] = ambiguity
        return Costs(c["spread_floor"] * spread_mult, c["slippage_entry"] * slip_mult, c["slippage_stop"] * slip_mult,
                     c["contract_size"], c["commission_per_lot"], **k)

    def trades(self, family, params, tf, start, end, costs: Costs = None) -> pd.DataFrame:
        costs = costs or self.costs()
        p = {**library.DEFAULTS.get(family.split(":")[-1].split("+")[0], library.COMMON), **params}
        start, end = pd.Timestamp(start, tz="UTC"), pd.Timestamp(end, tz="UTC")
        frames = []
        for y in range(start.year, end.year + 1):
            lo, hi = max(start, pd.Timestamp(f"{y}-01-01", tz="UTC")), min(end, pd.Timestamp(f"{y + 1}-01-01", tz="UTC"))
            if lo >= hi:
                continue
            bars = self.store.read(tf, lo - pd.Timedelta(days=400 if tf in ("H4", "D1") else 60), hi)
            if bars.empty:
                continue
            warm = bars[bars.time < lo].tail(WARMUP_BARS)
            df = pd.concat([warm, bars[bars.time >= lo]], ignore_index=True)
            orders = [o for o in library.generate(df, family, p, tf) if lo <= o.time < hi]
            if not orders:
                continue
            m1 = self.store.read("M1", lo, hi + pd.Timedelta(days=10))
            frames.append(to_frame(simulate(orders, m1, costs), self.s["costs"]["min_lot"], costs))
        return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(
            columns=["entry_utc", "exit_utc", "direction", "entry", "exit", "stop", "target", "reason", "r", "tag",
                     "pnl_usd"])

    def run(self, family, params, tf, start, end, split=None, strategy_version_id=None, spread_mult=1.0,
            slip_mult=1.0, save_trades=True, reuse=True) -> dict:
        cfg = {"family": family, "params": params, "tf": tf, "start": str(start), "end": str(end),
               "spread_mult": spread_mult, "slip_mult": slip_mult, "costs": self.s["costs"]}
        h = config_hash(cfg)
        if reuse:
            old = self.db.query("SELECT id, metrics_json FROM backtest_runs WHERE config_hash=? AND status='done' "
                                "ORDER BY id DESC LIMIT 1", (h,))
            if old:
                return {"run_id": old[0]["id"], "metrics": json.loads(old[0]["metrics_json"]), "reused": True}
        rid = self.db.insert("backtest_runs", strategy_version_id=strategy_version_id, config_json=cfg, config_hash=h,
                             split=split, status="running", started_utc=now())
        try:
            tr = self.trades(family, params, tf, start, end, self.costs(spread_mult, slip_mult))
            m = summary(tr, self.s["account"]["start_balance"])
            if save_trades and not tr.empty:
                rows = [(rid, str(r.entry_utc), str(r.exit_utc), int(r.direction), r.entry, r.exit, r.stop, r.target,
                         self.s["costs"]["min_lot"], r.pnl_usd, r.r, r.reason) for r in tr.itertuples()]
                with self.db.tx() as c:
                    c.executemany("INSERT INTO trades (run_id, entry_utc, exit_utc, direction, entry, exit, stop, "
                                  "target, lots, pnl_usd, r_multiple, exit_reason) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                                  rows)
            with self.db.tx() as c:
                c.execute("UPDATE backtest_runs SET status='done', metrics_json=?, finished_utc=? WHERE id=?",
                          (json.dumps(m, default=str), now(), rid))
            self.db.log(self.name, f"run {rid} {family} {tf} {start}..{end}: {m.get('trades')} trades, "
                                   f"net {m.get('net_profit')}")
            return {"run_id": rid, "metrics": m, "reused": False, "trades_df": tr}
        except Exception as e:
            with self.db.tx() as c:
                c.execute("UPDATE backtest_runs SET status='error', metrics_json=?, finished_utc=? WHERE id=?",
                          (json.dumps({"error": f"{type(e).__name__}: {e}"}), now(), rid))
            self.db.log(self.name, f"run {rid} failed: {type(e).__name__}: {e}", "ERROR")
            raise
