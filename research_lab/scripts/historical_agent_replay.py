"""HISTORICAL AUTONOMOUS AGENT REPLAY ($500) - 2026-12-08. Historical simulation ONLY.

Runs the PRODUCTION paper agent (DecisionEngine -> RiskEngine (paper profile) -> TraderAgent -> paper_broker()
SimBroker parity model -> R1 expiry / R2 switches -> journal / health) chronologically over the stored XAUUSD history,
on a SEPARATE replay database in reports/historical_agent_replay_500/. Nothing in production is modified: no
settings, no research DB writes, no live control files, no broker / MT5 access.

Replay-only adaptations (each needed to replay faithfully, none changes a rule):
  CachedStore     the same parquet bars held in memory (identical rows; Store.read semantics start <= t < end)
  eligible()      the production candidate list (read-only snapshot of RegimeLab.candidates() from the research DB),
                  with the production status / quarantine logic against the replay DB
  calibrated()    AS-OF: only backtest trades that had already CLOSED before the decision time (and pre-OOS, as in
                  production) - production uses all pre-OOS trades, which would be future information in 2014-2023
  cycles          the agent decides at the first M1 bar of each new M15 block (+1 min), exactly like run_paper.
                  Cycles where no candidate can have a fresh signal are WAIT "C3" without calling decide (proved
                  by a sampled equivalence check); cycles while a position is open are WAIT "max_open_positions"
                  (the RiskEngine always rejects a 2nd position) without calling decide.
"""

import argparse
import json
import sqlite3
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agents.decision_engine import TF_MIN, AsOfStore, DecisionEngine          # noqa: E402
from agents.health_agent import HealthAgent                                   # noqa: E402
from agents.trader_agent import TraderAgent, paper_broker, replay            # noqa: E402
from strategies import library                                                # noqa: E402
from xr import config                                                         # noqa: E402
from xr.broker import load_spec                                               # noqa: E402
from xr.data.store import Store                                               # noqa: E402
from xr.db import DB                                                          # noqa: E402
from xr.risk import RiskEngine                                                # noqa: E402

OUT = ROOT / "reports" / "historical_agent_replay_500"


class CachedStore:
    """Read-only in-memory view of the parquet store (same rows, same [start, end) semantics)."""

    def __init__(self, store):
        self.store, self.cache = store, {}

    def frame(self, tf):
        if tf not in self.cache:
            df = self.store.read(tf).reset_index(drop=True)
            key = df.time.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy().astype("datetime64[ns]")
            self.cache[tf] = (df, key)
        return self.cache[tf][0]

    @staticmethod
    def _k(t):
        t = pd.Timestamp(t)
        t = t.tz_convert("UTC").tz_localize(None) if t.tzinfo else t
        return np.datetime64(t.to_datetime64(), "ns")

    def read(self, tf, start=None, end=None):
        df = self.frame(tf)
        key = self.cache[tf][1]
        a = 0 if start is None else int(np.searchsorted(key, self._k(start), "left"))
        b = len(df) if end is None else int(np.searchsorted(key, self._k(end), "left"))
        return df.iloc[a:b].reset_index(drop=True)


def frozen_candidates(s) -> list:
    from agents.regime_lab import RegimeLab
    ro = DB(s.path("database"))                     # RegimeLab.candidates() only reads
    return [dict(c) for c in RegimeLab(s, ro).candidates()]


class ReplayDE(DecisionEngine):
    def __init__(self, s, db, store, risk, health, cands, lab_trades):
        super().__init__(s, db, store, risk, health)
        self._cands, self._lab = cands, lab_trades

    def _eligible_base(self, mode):
        k = self.s.root / "knowledge" / "edge_proof.json"
        proven = json.loads(k.read_text(encoding="utf-8")).get("proven", []) if k.exists() else []
        out = []
        for c in self._cands:
            name = f"{c['family']} {c['tf']}"
            status = "PROVEN" if name in proven else "UNPROVEN"
            if status == "UNPROVEN" and not (mode == "paper" and self.cfg["allow_unproven_in_paper"]):
                continue
            if self.health is not None and self.health.blocked(name):
                continue
            out.append({**c, "name": name, "status": status})
        return out

    def calibrated(self, strategy, cell):
        """Production calibrated() restricted AS-OF the decision time (trades closed before now, pre-OOS)."""
        now = getattr(self, "_now", None)
        tr, lb = self._lab.get(strategy, (None, None))
        if tr is None:
            return {"win_rate": None, "n": 0}
        oos = pd.Timestamp(self.s.splits["oos"][0], tz="UTC")
        lim = min(oos, now) if now is not None else oos
        tr = tr[(tr.exit_utc < lim)]
        if tr.empty:
            return {"win_rate": None, "n": 0}
        m = pd.merge_asof(tr.sort_values("entry_utc"), lb, left_on="entry_utc", right_on="avail", direction="backward")
        g = m[(m.regime_dir + "/" + m.vol) == cell]
        if len(g) < 20:
            return {"win_rate": None, "n": int(len(g))}
        return {"win_rate": round(float((g.r > 0).mean()), 3), "n": int(len(g)), "exp_r": round(float(g.r.mean()), 3)}

    def decide(self, now=None, **kw):
        self._now = pd.Timestamp(now)
        return super().decide(now=now, **kw)

    # ---------------------------------------------------------------- NEXT-phase experiments (research copy)
    exp = {}
    regimes = None

    def eligible(self, mode):
        out = self._eligible_base(mode)
        allow = self.exp.get("allow")
        return out if allow is None else [c for c in out if c["name"] in allow]

    def signals(self, st, cands):
        out = super().signals(st, cands)
        f = self.exp.get("regime_filter")
        if not f or not out:
            return out
        reg = regime_asof(self.regimes, self._now)
        keep = []
        for x in out:
            ok, why = regime_allows(f, reg, x["strategy"], int(x["side"]))
            if ok:
                keep.append(x)
            else:
                self.regime_blocked = getattr(self, "regime_blocked", 0) + 1
                self.db.insert("trade_journal", kind="regime_filtered", ref=str(self._now), ts_utc=str(self._now),
                               strategy=x["strategy"], regime=reg.get("label"), plan_json={"side": int(x["side"])},
                               outcome_json={"why": why}, added_utc=str(pd.Timestamp.now(tz="UTC")))
        return keep


TREND_UP, TREND_DOWN = ("strong_up", "weak_up"), ("strong_down", "weak_down")


def regime_table(s):
    r = pd.read_parquet(s.root / "data" / "processed" / "regime_lab" / "regimes_H4.parquet")
    r["avail"] = pd.to_datetime(r.avail, utc=True)
    r = r.sort_values("avail").reset_index(drop=True)
    cls = np.where(r.direction.isin(TREND_UP), "bull", np.where(r.direction.isin(TREND_DOWN), "bear", "range"))
    r["cls"] = cls
    r["transition"] = pd.Series(cls).ne(pd.Series(cls).shift(1)).rolling(6, min_periods=1).max().astype(bool).to_numpy()
    r["key"] = r.avail.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy().astype("datetime64[ns]")
    return r


def regime_asof(r, now):
    """Regime of the last H4 bar AVAILABLE at `now` (avail <= now): no look-ahead."""
    k = np.datetime64(pd.Timestamp(now).tz_convert("UTC").tz_localize(None).to_datetime64(), "ns")
    i = int(np.searchsorted(r.key.to_numpy(), k, "right")) - 1
    if i < 0:
        return {"cls": None, "label": None}
    x = r.iloc[i]
    return {"cls": x.cls, "vol": x.vol, "transition": bool(x.transition), "label": f"{x.cls}/{x.vol}",
            "direction": x.direction}


def regime_allows(f, reg, strategy, side):
    if reg.get("cls") is None:
        return False, "no regime available"
    if f["type"] == "align":                               # trade only with the as-of H4 trend, never in range / transition
        if reg["transition"]:
            return False, "transition"
        if reg["cls"] == "range":
            return False, "range"
        if (side == 1) != (reg["cls"] == "bull"):
            return False, f"{'BUY' if side == 1 else 'SELL'} against {reg['cls']}"
        return True, ""
    if f["type"] == "cells":                               # per-strategy regime cells fitted on TRAIN lab trades only
        cells = f["cells"].get(strategy)
        cell = f"{reg['cls']}/{reg['vol']}/{'BUY' if side == 1 else 'SELL'}"
        if cells is None or cell not in cells:
            return False, f"cell {cell} not allowed"
        return True, ""
    raise ValueError(f["type"])


def load_lab(s, cands):
    lab = s.root / "data" / "processed" / "regime_lab"
    lb = pd.read_parquet(lab / "regimes_H4.parquet")[["avail", "direction", "vol"]].rename(columns={"direction": "regime_dir"})
    lb = lb.assign(avail=pd.to_datetime(lb.avail, utc=True).astype("datetime64[us, UTC]")).sort_values("avail")
    out = {}
    for c in cands:
        name = f"{c['family']} {c['tf']}"
        f = lab / f"trades_{name.replace(' ', '_').replace(':', '_')}.parquet"
        if f.exists():
            t = pd.read_parquet(f)
            t = t.assign(entry_utc=pd.to_datetime(t.entry_utc, utc=True).astype("datetime64[us, UTC]"),
                         exit_utc=pd.to_datetime(t.exit_utc, utc=True).astype("datetime64[us, UTC]"))
            out[name] = (t, lb)
    return out


# ------------------------------------------------------------------------------------------------ cycle schedule
def signal_closes(s, cs, cands, start):
    """PREFILTER ONLY: bar closes where a candidate's full-history generate() has a signal. The agent itself still
    decides at these times with its own as-of signals(); the prefilter only skips cycles that cannot have a fresh
    signal (checked by `prefilter_check`)."""
    out = {}
    for c in cands:
        df = cs.read(c["tf"], pd.Timestamp(start) - pd.Timedelta(days=600))
        p = {**library.DEFAULTS.get(c["family"].split(":")[-1].split("+")[0], library.COMMON), **c["params"]}
        for o in library.generate(df, c["family"], p, c["tf"]):
            t = pd.Timestamp(o.time)
            if t >= pd.Timestamp(start):
                out.setdefault(t, set()).add(c["tf"])
    return out


def build_cycles(closes, m1t):
    """Cycle = first M1 bar of a 15-min block (+1 min), as run_paper does. For each signal close S: the block starting
    at S, and for H1 / H4 signals also the next block (age 16 min <= signal_max_age 20 min)."""
    blocks = set()
    for S, tfs in closes.items():
        blocks.add(S)
        if tfs - {"M15"}:
            blocks.add(S + pd.Timedelta(minutes=15))
    key = m1t
    cyc = []
    for B in sorted(blocks):
        b = np.datetime64(B.tz_convert("UTC").tz_localize(None).to_datetime64(), "ns")
        i = int(np.searchsorted(key, b, "left"))
        if i < len(key) and key[i] < b + np.timedelta64(15, "m"):
            cyc.append(i)
    return sorted(set(cyc))


# ------------------------------------------------------------------------------------------------ the replay
def run(start, end, out: Path, fresh: bool, exp: dict = None):
    exp = exp or {}
    out.mkdir(parents=True, exist_ok=True)
    s = config.load()
    assert (s.raw.get("safety") or {}).get("LIVE_TRADING") is False
    spec = load_spec(s.root / "data" / "context" / "broker_spec.json")
    cs = CachedStore(Store(s.path("historical")))
    for tf in ("M15", "H1", "H4", "D1"):
        cs.frame(tf)
    dbf = out / "replay.sqlite"
    if fresh and dbf.exists():
        raise SystemExit(f"{dbf} exists - refusing to overwrite (use a new --out or resume without --fresh)")
    db = DB(dbf)
    cands = frozen_candidates(s)
    (out / "candidates_snapshot.json").write_text(json.dumps(cands, indent=1, default=str), encoding="utf-8")
    lab = load_lab(s, cands)
    ctl = out / "control"
    ctl.mkdir(exist_ok=True)
    (out / "experiment.json").write_text(json.dumps(exp, indent=1, default=str), encoding="utf-8")
    rk = exp.get("risk")
    if rk:
        from xr.research_risk import ResearchRiskEngine
        risk = ResearchRiskEngine(s, spec, db, control_dir=ctl, sizing=rk.get("sizing", "fixed_min"),
                                  risk_pct=rk.get("risk_pct"), account_guard=rk.get("account_guard", False),
                                  dd_stop_pct=rk.get("dd_stop_pct"))
    elif exp.get("multi"):                    # research-only E7: up to 3 legs + heat cap (xr/research_multi.py)
        from xr.research_multi import MultiPositionRiskEngine
        mu = exp["multi"]
        risk = MultiPositionRiskEngine(s, spec, db, control_dir=ctl, mode="paper", max_open=mu.get("max_open", 3),
                                       heat_pct=mu.get("heat_pct", 5.0))
    else:
        risk = RiskEngine(s, spec, db, control_dir=ctl, mode="paper")
    max_open = int((exp.get("multi") or {}).get("max_open", 1))
    if exp.get("lifecycle"):
        from agents.strategy_lifecycle import LifecycleHealth
        health = LifecycleHealth(s, db, s.root / "data" / "processed" / "regime_lab", exp.get("stable") or {},
                                 exp.get("life") or {})
    else:
        health = HealthAgent(s, db)
    de = ReplayDE(s, db, cs, risk, health, cands, lab)
    de.exp = exp
    de.regimes = regime_table(s) if exp.get("regime_filter") else None
    broker = paper_broker(s, spec)
    tr = TraderAgent(s, db, cs, de, risk, broker, health, "paper", state_dir=out / "state")
    tr.control, tr.notify_file = ctl, out / "notifications.jsonl"
    floor = s["costs"]["spread_floor"]

    m1 = cs.store.read("M1", pd.Timestamp(start) - pd.Timedelta(days=2), end).reset_index(drop=True)
    m1t = m1.time.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy().astype("datetime64[ns]")
    closes = signal_closes(s, cs, cands, start)
    closes = {k: v for k, v in closes.items() if k < pd.Timestamp(end)}
    cyc = build_cycles(closes, m1t)
    st = tr._load()
    done_i = int(st.get("replay_i", -1))
    ptr = int(st.get("replay_ptr", 0))
    if done_i >= 0:
        assert tr.restore_broker(), "resume: no broker snapshot"
    eq_f = open(out / "equity_raw.csv", "a", encoding="utf-8")
    if eq_f.tell() == 0:
        eq_f.write("time,balance,equity,open_positions\n")
    log = open(out / "replay_progress.log", "a", encoding="utf-8")
    t0, n_dec, n_skip_open = time.time(), 0, 0
    todo = [i for i in cyc if i > done_i]
    log.write(f"{pd.Timestamp.now(tz='UTC')} start cycles={len(cyc)} todo={len(todo)} resume_from={done_i}\n")
    log.flush()

    def advance(upto):                       # replay bars ptr..upto (inclusive) while a position is open
        nonlocal ptr
        while ptr <= upto and broker.positions():
            b = min(ptr + 60, upto + 1)
            replay(tr, spec, m1.iloc[ptr:b], floor)
            ptr = b
            tr.do_reconcile()
            a = broker.account()
            eq_f.write(f"{m1.time.iat[b - 1] + pd.Timedelta(minutes=1)},{a['balance']},{a['equity']},{a['positions']}\n")
        ptr = max(ptr, upto + 1)

    for k, i in enumerate(todo):
        advance(i)
        T = m1.time.iat[i] + pd.Timedelta(minutes=1)
        spread = max(float(m1.spread.iat[i]) * spec["point"], floor)
        px = float(m1.close.iat[i])
        guard = getattr(risk, "guard", None)
        if guard is not None and not broker.positions() and guard._load().get("dd_latched") \
                and not (ctl / guard.RESUME_FILE).exists():
            tr.update_state(replay_skip_halted=int(tr._load().get("replay_skip_halted", 0)) + 1)
            n_skip_open += 0                 # account DD stop latched: every entry is rejected, no decide call
        elif len(broker.positions()) >= max_open:
            n_skip_open += 1                 # RiskEngine would reject (max_open_positions): WAIT, no decide call
        else:
            broker.quote(T, px, spread)
            res = tr.cycle(T, price=px, spread=spread)
            tr.health_check(T, m1.time.iat[i])
            tr.daily_review(T)
            n_dec += 1
            a = broker.account()
            eq_f.write(f"{T},{a['balance']},{a['equity']},{a['positions']}\n")
            if res.get("execution"):
                log.write(f"{T} {res['decision']['action']} {json.dumps(res['execution'], default=str)}\n")
        tr.update_state(replay_i=int(i), replay_ptr=int(ptr), replay_skip_open=int(st.get("replay_skip_open", 0)) + n_skip_open,
                        replay_decide_calls=int(st.get("replay_decide_calls", 0)) + n_dec)
        st_n = n_skip_open, n_dec
        if k % 50 == 0:
            eq_f.flush()
            log.write(f"{pd.Timestamp.now(tz='UTC')} cycle {k + 1}/{len(todo)} at {T} decide={n_dec} skip_open={n_skip_open} "
                      f"bal={broker.account()['balance']} {time.time() - t0:.0f}s\n")
            log.flush()
        n_skip_open, n_dec = 0, 0
        st = tr._load()
    # after the last cycle: keep managing an open position to the end of the data (mark-to-market at the end)
    advance(len(m1) - 1)
    tr.do_reconcile()
    tr.update_state(replay_finished_utc=str(pd.Timestamp.now(tz="UTC")), replay_end_bar=str(m1.time.iat[-1]),
                    replay_cycles_total=len(cyc))
    eq_f.close()
    log.write(f"{pd.Timestamp.now(tz='UTC')} finished {time.time() - t0:.0f}s\n")
    log.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2014-01-01")
    ap.add_argument("--end", default="2026-12-07")
    ap.add_argument("--out", default=str(OUT / "run"))
    ap.add_argument("--fresh", action="store_true")
    ap.add_argument("--exp", default=None, help="experiment JSON file (research copy)")
    a = ap.parse_args()
    exp = json.loads(Path(a.exp).read_text(encoding="utf-8")) if a.exp else None
    run(pd.Timestamp(a.start, tz="UTC"), pd.Timestamp(a.end, tz="UTC"), Path(a.out), a.fresh, exp)
