"""Decision-brain gates (RESEARCH COPY ONLY, 2026-12-09). Advisory layers that can only turn a BUY/SELL into WAIT;
they can never create a trade, enlarge a size, move a stop or override the RiskEngine (which stays the final risk
authority and already rejects a trade whose minimum lot exceeds the risk budget).

Components
  G1 data_integrity_gate   - stale / duplicated / out-of-order / gapped bars -> WAIT (fail closed)
  G2 expected_net_r        - expected R after the EXTRA live costs the lab model did not include; < min -> WAIT
  G3 ExecutionQuality      - fills journal (planned vs fill, spread, slippage, latency, rejects); if fills deteriorate
                             against the model, entries_allowed() is False -> WAIT. Never blocks for lack of fills.
  apply_gates              - post-processes a DecisionEngine record. cfg["enabled"] False -> the record is returned
                             UNCHANGED (parity with the old engine on identical inputs).
  classify_trade           - post-mortem label (journal only; never converted to a rule automatically)
  DecisionJournal          - append-only JSONL, each line chained by sha256 so edits/deletions are detectable

Lab R values are already net of the MODEL costs (spread, slippage_entry/stop, swap, see settings [costs]); G2 therefore
subtracts only what live conditions add on top of the model, so the same trade is not charged twice."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import pandas as pd

DEFAULTS = {"enabled": False, "min_net_r": 0.05, "max_bar_age_min": 90, "max_gap_min": 180,
            "check_bars": 48, "contract_size": 100.0}


# ----------------------------------------------------------------------------------------------- G1 data integrity
def data_integrity_gate(bars: pd.DataFrame, now, tf_minutes: int, max_bar_age_min: float = 90,
                        max_gap_min: float = 180, check_bars: int = 48) -> tuple:
    """(ok, reasons). Checks the last `check_bars` bars: empty, duplicated or non-increasing times, NaN/non-positive
    prices, high<low, a gap > max_gap_min that is not a weekend / daily break, and the age of the last closed bar."""
    r = []
    if bars is None or len(bars) == 0:
        return False, ["G1 no bars"]
    b = bars.tail(check_bars).reset_index(drop=True)          # positional index (input index may repeat)
    t = pd.to_datetime(b.time, utc=True)
    if t.duplicated().any():
        r.append("G1 duplicated bar times")
    if not t.is_monotonic_increasing:
        r.append("G1 bar times out of order")
    px = b[["open", "high", "low", "close"]]
    if px.isna().any().any() or (px <= 0).any().any():
        r.append("G1 missing or non-positive prices")
    if (b.high < b.low).any():
        r.append("G1 high below low")
    d = t.diff().dt.total_seconds().div(60).iloc[1:]
    big = d[d > max(max_gap_min, tf_minutes * 1.5)]
    for i in big.index:
        start = t.iloc[i - 1]
        # market closures, not data faults (parity run 2026-12-09 found US-holiday early closes and Good Friday):
        evening = 17 <= start.hour <= 22
        weekend = start.weekday() >= 4 and d.loc[i] <= 72 * 60                  # Fri close -> Sun/Mon open
        daily = evening and d.loc[i] <= 6 * 60                                  # daily break / holiday early close
        holiday = evening and (d.loc[i] <= 30 * 60 or                          # Christmas / New Year day
                               (start.weekday() >= 3 and d.loc[i] <= 4 * 24 * 60))  # Thu/Fri -> long weekend
        if not (weekend or daily or holiday):
            r.append(f"G1 data gap {d.loc[i]:.0f} min after {start}")
            break
    now = pd.Timestamp(now)
    age = (now - (t.iloc[-1] + pd.Timedelta(minutes=tf_minutes))).total_seconds() / 60
    if age > max_bar_age_min and now.weekday() < 5:
        r.append(f"G1 last bar {age:.0f} min old")
    return (not r), r


# ----------------------------------------------------------------------------------------------- G2 expected net R
def expected_net_r(lab_exp_r: float, entry: float, stop: float, live_spread: float, model_spread: float,
                   extra_slippage: float = 0.0, extra_swap_usd_per_lot: float = 0.0, nights: float = 0.0,
                   contract_size: float = 100.0) -> dict:
    """Expected R after the live costs above the model. All prices in USD per oz; swap in USD per 1.00 lot per night."""
    risk = abs(entry - stop)
    if lab_exp_r is None or risk <= 0:
        return {"net_r": None, "extra_cost_r": None, "reason": "no calibrated expectancy or zero stop distance"}
    extra = max(0.0, live_spread - model_spread) + max(0.0, extra_slippage) \
        + max(0.0, -extra_swap_usd_per_lot) / contract_size * max(0.0, nights)
    extra_r = extra / risk
    return {"net_r": round(lab_exp_r - extra_r, 4), "extra_cost_r": round(extra_r, 4), "lab_exp_r": lab_exp_r}


# ----------------------------------------------------------------------------------------------- G3 execution quality
@dataclass
class Fill:
    ts_utc: str
    side: int
    planned: float
    filled: float | None              # None = rejected / not filled
    spread: float
    latency_ms: float
    model_spread: float
    model_slippage: float

    @property
    def slippage(self):               # adverse slippage in USD/oz (positive = worse than planned)
        return None if self.filled is None else (self.filled - self.planned) * self.side


@dataclass
class ExecutionQuality:
    """Rolling comparison of real (DEMO) fills against the lab model. Blocks NEW entries when, over the last `window`
    fills (at least `min_fills`): mean adverse slippage > model x slip_mult, or reject rate > max_reject_rate, or mean
    spread > model x spread_mult, or median latency > max_latency_ms. With fewer fills it reports NO_EVIDENCE and does
    not block (absence of fills is not deterioration); the RiskEngine's per-fill slippage limit still applies."""
    window: int = 20
    min_fills: int = 10
    slip_mult: float = 2.0
    spread_mult: float = 1.5
    max_reject_rate: float = 0.20
    max_latency_ms: float = 2000.0
    fills: list = field(default_factory=list)

    def record(self, f: Fill):
        self.fills.append(f)

    def stats(self) -> dict:
        w = self.fills[-self.window:]
        done = [f for f in w if f.filled is not None]
        if len(w) < self.min_fills:
            return {"status": "NO_EVIDENCE", "n": len(w)}
        s = pd.Series([f.slippage for f in done], dtype=float)
        return {"status": "OK", "n": len(w), "reject_rate": round(1 - len(done) / len(w), 3),
                "mean_slip": round(float(s.mean()), 4) if len(s) else None,
                "model_slip": round(float(pd.Series([f.model_slippage for f in w]).mean()), 4),
                "mean_spread": round(float(pd.Series([f.spread for f in w]).mean()), 4),
                "model_spread": round(float(pd.Series([f.model_spread for f in w]).mean()), 4),
                "median_latency_ms": float(pd.Series([f.latency_ms for f in w]).median())}

    def entries_allowed(self) -> tuple:
        st = self.stats()
        if st["status"] == "NO_EVIDENCE":
            return True, []
        r = []
        if st["reject_rate"] > self.max_reject_rate:
            r.append(f"G3 reject rate {st['reject_rate']:.0%}")
        if st["mean_slip"] is not None and st["mean_slip"] > max(st["model_slip"], 0.01) * self.slip_mult:
            r.append(f"G3 slippage {st['mean_slip']} vs model {st['model_slip']}")
        if st["mean_spread"] > st["model_spread"] * self.spread_mult:
            r.append(f"G3 spread {st['mean_spread']} vs model {st['model_spread']}")
        if st["median_latency_ms"] > self.max_latency_ms:
            r.append(f"G3 latency {st['median_latency_ms']:.0f} ms")
        return (not r), r


# ----------------------------------------------------------------------------------------------- gate application
def apply_gates(rec: dict, cfg: dict | None = None, bars: pd.DataFrame | None = None, tf_minutes: int = 60,
                lab_exp_r: float | None = None, live_spread: float | None = None, model_spread: float = 0.24,
                exec_q: ExecutionQuality | None = None, now=None) -> dict:
    """Return a NEW record. Disabled -> deep-equal copy of rec. Enabled -> a BUY/SELL becomes WAIT when a gate fails;
    a WAIT stays WAIT (gates never create trades). Gate evidence is added under rec['gates']."""
    cfg = {**DEFAULTS, **(cfg or {})}
    out = json.loads(json.dumps(rec, default=str))
    if not cfg["enabled"]:
        return out
    reasons, ev = [], {}
    now = now or rec.get("ts_utc")
    ok, r = data_integrity_gate(bars, now, tf_minutes, cfg["max_bar_age_min"], cfg["max_gap_min"], cfg["check_bars"])
    ev["G1"] = {"ok": ok, "reasons": r}
    reasons += r
    plan = rec.get("plan") or {}
    if rec.get("action") in ("BUY", "SELL"):
        e = expected_net_r(lab_exp_r, plan.get("entry", 0), plan.get("stop", 0),
                           live_spread if live_spread is not None else model_spread, model_spread)
        ev["G2"] = e
        if e["net_r"] is None:
            reasons.append("G2 " + e["reason"])
        elif e["net_r"] < cfg["min_net_r"]:
            reasons.append(f"G2 expected net R {e['net_r']} < {cfg['min_net_r']}")
    if exec_q is not None:
        ok3, r3 = exec_q.entries_allowed()
        ev["G3"] = {"ok": ok3, "reasons": r3, "stats": exec_q.stats()}
        reasons += r3
    out["gates"] = ev
    if out.get("action") in ("BUY", "SELL") and reasons:
        out["action"], out["plan"] = "WAIT", None
        out["wait"] = list(out.get("wait") or []) + reasons
    return out


# ----------------------------------------------------------------------------------------------- post-mortem
POSTMORTEM_CLASSES = ("WIN", "EXECUTION_FAILURE", "INVALID_THESIS", "POOR_ENTRY", "REGIME_CHANGE",
                      "STOP_TARGET_EFFECT", "NORMAL_VARIANCE")


def classify_trade(t: dict, max_slip: float = 0.50, fast_stop_min: float = 60) -> dict:
    """Label one closed trade. Fields used (missing ones are skipped): r, mfe_r, mae_r, minutes, slippage,
    side, regime_entry_dir (+1/-1/0), regime_exit_dir, exit_reason. Order matters: the first matching cause wins.
    Labels are journal evidence only; turning a label pattern into a rule needs a separate pre-registered study."""
    r = float(t.get("r", 0.0))
    if r > 0:
        return {"label": "WIN", "why": "closed in profit"}
    slip = t.get("slippage")
    if slip is not None and slip > max_slip:
        return {"label": "EXECUTION_FAILURE", "why": f"adverse slippage {slip:.2f} > {max_slip}"}
    side, re_in, re_out = t.get("side"), t.get("regime_entry_dir"), t.get("regime_exit_dir")
    if side and re_in is not None and re_in == -side:
        return {"label": "INVALID_THESIS", "why": "entered against the as-of H4 regime direction"}
    mfe, mins = t.get("mfe_r"), t.get("minutes")
    if mfe is not None and mfe < 0.2 and mins is not None and mins <= fast_stop_min:
        return {"label": "POOR_ENTRY", "why": f"never moved {mfe:.2f}R in favour; stopped in {mins:.0f} min"}
    if side and re_in is not None and re_out is not None and re_in != re_out and re_out == -side:
        return {"label": "REGIME_CHANGE", "why": "as-of regime flipped against the trade before exit"}
    if mfe is not None and mfe >= 1.0:
        return {"label": "STOP_TARGET_EFFECT", "why": f"was +{mfe:.2f}R before reversing (exit design question)"}
    return {"label": "NORMAL_VARIANCE", "why": "loss inside the strategy's normal distribution"}


# ----------------------------------------------------------------------------------------------- decision journal
class DecisionJournal:
    """Append-only JSONL. Each line stores prev_hash and its own hash (sha256 of prev_hash + canonical record)."""

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _last_hash(self) -> str:
        if not self.path.exists():
            return "0" * 64
        last = None
        with open(self.path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    last = line
        return json.loads(last)["hash"] if last else "0" * 64

    def append(self, record: dict) -> str:
        prev = self._last_hash()
        body = json.dumps(record, sort_keys=True, default=str)
        h = hashlib.sha256((prev + body).encode()).hexdigest()
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"prev_hash": prev, "hash": h, "record": json.loads(body)}, sort_keys=True) + "\n")
        return h

    def verify(self) -> tuple:
        prev, n = "0" * 64, 0
        if not self.path.exists():
            return True, 0
        with open(self.path, encoding="utf-8") as f:
            for n, line in enumerate((x for x in f if x.strip()), 1):
                row = json.loads(line)
                body = json.dumps(row["record"], sort_keys=True, default=str)
                if row["prev_hash"] != prev or hashlib.sha256((prev + body).encode()).hexdigest() != row["hash"]:
                    return False, n
                prev = row["hash"]
        return True, n


def fill_to_dict(f: Fill) -> dict:
    return {**asdict(f), "slippage": f.slippage}
