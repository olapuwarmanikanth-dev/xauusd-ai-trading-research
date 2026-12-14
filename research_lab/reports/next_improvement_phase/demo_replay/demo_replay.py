"""COMPLETE historical replay of the CURRENT DEMO agent (2026-12-11, research only; production untouched).

Runs the PRODUCTION code (DecisionEngine C0-C11 + discipline + news, RiskEngine mode "demo" = deterministic profile
1 % / 3 % day / 6 % week / 15 % DD latch / streak pause on the $10k virtual capital, TraderAgent mode "demo", R1 expiry,
health quarantine) over the stored XAUUSD history with the DEMO configuration:
  strategies   [execution] demo_strategies = ema_stack_pullback H4 only (status DEMO_ALLOWLIST)
  sizing       $10,000 virtual, 1 %, risk engine never above the DemoBroker 0.10 lot cap
  broker       SimBroker backtest-parity fills (paper_broker conventions incl. swap) - NO MT5, NO orders
  gate         --gate on|off : [discipline] d1_trend_gate (C11) true / false - the only difference between the two runs
Replay mechanics are the production replay's (scripts/historical_agent_replay.py): in-memory store, as-of calibration,
cycles at the first M1 bar after a strategy signal close, M1 bars replayed while a position is open.
Separate DB + control dir under --out. Telegram variables are removed from this process (no external messages)."""

import argparse
NO_QUARANTINE = False
import copy
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

for k in ("XAU_TG_BOT_TOKEN", "XAU_TG_CHAT_ID"):
    os.environ.pop(k, None)
PROD = Path(r"<HOME>/XAUUSD_AI_RESEARCH")
sys.path.insert(0, str(PROD))
sys.path.insert(0, str(PROD / "scripts"))

import historical_agent_replay as har                                       # noqa: E402
from agents.health_agent import HealthAgent                                  # noqa: E402
from agents.trader_agent import TraderAgent, paper_broker, replay           # noqa: E402
from execution.demo_broker import MAX_LOTS_PER_ORDER                         # noqa: E402
from xr import config                                                        # noqa: E402
from xr.broker import load_spec                                              # noqa: E402
from xr.data.store import Store                                              # noqa: E402
from xr.db import DB                                                         # noqa: E402
from xr.risk import RiskEngine                                               # noqa: E402

ESP = "ema_stack_pullback H4"


class DemoReplayDE(har.ReplayDE):
    def eligible(self, mode):
        allow = set((self.s.raw.get("execution") or {}).get("demo_strategies") or [])
        out = []
        for c in self._cands:
            name = f"{c['family']} {c['tf']}"
            if name not in allow:
                continue
            if self.health is not None and self.health.state(name) == "QUARANTINED":
                continue
            out.append({**c, "name": name, "status": "DEMO_ALLOWLIST"})
        return out


def run(start, end, out: Path, gate: bool):
    out.mkdir(parents=True, exist_ok=True)
    s0 = config.load()
    raw = copy.deepcopy(s0.raw)
    assert (raw.get("safety") or {}).get("LIVE_TRADING") is False
    raw.setdefault("discipline", {})["d1_trend_gate"] = bool(gate)
    raw.setdefault("trader", {})["paper_balance"] = 10000.0          # SimBroker balance = the $10k virtual account
    assert float(raw["trader"]["risk_capital_usd"]) == 10000.0
    assert raw["execution"]["demo_strategies"] == [ESP]
    s = config.Settings(raw, s0.root)
    spec = load_spec(s.root / "data" / "context" / "broker_spec.json")
    rspec = dict(spec, volume_max=min(float(spec["volume_max"]), MAX_LOTS_PER_ORDER))
    cs = har.CachedStore(Store(s.path("historical")))
    for tf in ("M15", "H1", "H4", "D1"):
        cs.frame(tf)
    db = DB(out / "replay.sqlite")
    cands = [c for c in har.frozen_candidates(s) if f"{c['family']} {c['tf']}" == ESP]
    assert len(cands) == 1
    (out / "candidates_snapshot.json").write_text(json.dumps(cands, indent=1, default=str), encoding="utf-8")
    lab = har.load_lab(s, cands)
    ctl = out / "control"
    ctl.mkdir(exist_ok=True)
    risk = RiskEngine(s, rspec, db, control_dir=ctl, mode="demo")
    assert risk.evidence is False
    health = HealthAgent(s, db)
    if NO_QUARANTINE:   # research only: observe the strategy across all years (RiskEngine limits stay in force)
        health.cfg.update({"max_streak": 10 ** 9, "dd_mult": 1e9, "t_quarantine": 1e9})
    de = DemoReplayDE(s, db, cs, risk, health, cands, lab)
    assert de.cfg["d1_trend_gate"] is bool(gate)
    broker = paper_broker(s, spec)
    tr = TraderAgent(s, db, cs, de, risk, broker, health, "demo", state_dir=out / "state")
    tr.control, tr.notify_file = ctl, out / "notifications.jsonl"
    floor = s["costs"]["spread_floor"]
    m1 = cs.store.read("M1", pd.Timestamp(start) - pd.Timedelta(days=2), end).reset_index(drop=True)
    m1t = m1.time.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy().astype("datetime64[ns]")
    closes = {k: v for k, v in har.signal_closes(s, cs, cands, start).items() if k < pd.Timestamp(end)}
    cyc = har.build_cycles(closes, m1t)
    eq_f = open(out / "equity_raw.csv", "w", encoding="utf-8")
    eq_f.write("time,balance,equity,open_positions\n")
    log = open(out / "replay_progress.log", "w", encoding="utf-8")
    t0 = time.time()
    ptr = 0

    def advance(upto):
        nonlocal ptr
        while ptr <= upto and broker.positions():
            b = min(ptr + 60, upto + 1)
            replay(tr, spec, m1.iloc[ptr:b], floor)
            ptr = b
            tr.do_reconcile()
            a = broker.account()
            eq_f.write(f"{m1.time.iat[b - 1] + pd.Timedelta(minutes=1)},{a['balance']},{a['equity']},{a['positions']}\n")
        ptr = max(ptr, upto + 1)

    for k, i in enumerate(cyc):
        advance(i)
        T = m1.time.iat[i] + pd.Timedelta(minutes=1)
        spread = max(float(m1.spread.iat[i]) * spec["point"], floor)
        px = float(m1.close.iat[i])
        if not broker.positions():
            broker.quote(T, px, spread)
            res = tr.cycle(T, price=px, spread=spread)
            tr.health_check(T, m1.time.iat[i])
            tr.risk_watch(T)
            a = broker.account()
            eq_f.write(f"{T},{a['balance']},{a['equity']},{a['positions']}\n")
            if res.get("execution"):
                log.write(f"{T} {res['decision']['action']} {json.dumps(res['execution'], default=str)}\n")
        if k % 100 == 0:
            eq_f.flush()
            log.write(f"{pd.Timestamp.now(tz='UTC')} cycle {k + 1}/{len(cyc)} at {T} bal={broker.account()['balance']} "
                      f"{time.time() - t0:.0f}s\n")
            log.flush()
    advance(len(m1) - 1)
    tr.do_reconcile()
    eq_f.close()
    log.write(f"{pd.Timestamp.now(tz='UTC')} finished {time.time() - t0:.0f}s cycles={len(cyc)}\n")
    log.close()
    print(f"done gate={gate} cycles={len(cyc)} balance={broker.account()['balance']} {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2005-01-01")
    ap.add_argument("--end", default="2026-12-11")
    ap.add_argument("--gate", choices=("on", "off"), required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--no-quarantine", action="store_true")
    a = ap.parse_args()
    NO_QUARANTINE = a.no_quarantine
    run(pd.Timestamp(a.start, tz="UTC"), pd.Timestamp(a.end, tz="UTC"), Path(a.out), a.gate == "on")
