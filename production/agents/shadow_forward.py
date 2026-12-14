"""PAPER SHADOW forward test (operator approval 2026-12-14: "permission granted").

The 4 post-hoc candidates of the 2026-12-14 research (NEXT reports/next_improvement_phase/combos, prereg bbf4aa5b, and
the grand-sweep near-miss cross-check) are tracked FORWARD from `start`, with exactly the study's rules:

  * trades  = BacktestAgent.trades(family, DEFAULT params, H4, ...) with the grand-sweep costs (spread floor $0.15,
              slippage 0.05 / 0.10, conservative same-bar ambiguity, 1-bar delay, broker swap) - grand_sweep/sweep.py
  * combo A|B = an A trade is kept only if the latest B trade entered at / before A's entry is still open at A's
              entry and has the same direction (combos/combos.py, crosscheck_combos.py). No H4 bias filter.
  * single  = H4 bias filter as in grand_sweep/analyze.py: last closed H4 bar close vs EMA50 and EMA20 vs EMA50 with
              ADX(14) >= 20, and the last closed H1 bar agrees; trade direction must equal the bias.
  * account = ONE position per candidate (an entry while the previous taken trade is open is skipped);
              $ = r_net x $100 (1 % of $10,000, fixed, no compounding). The 15 % latch is not modelled (report note).

LOG ONLY: no broker order, no Telegram, no effect on the PAPER / DEMO traders. Load: recomputed only when a NEW H4
bar has closed (about 6 times a day) over a short window (start - lookback .. now). Never raises into the caller.
Outputs: data/shadow/forward_trades.csv, data/shadow/forward_summary.json, reports/SHADOW_FORWARD.md."""

import json

import numpy as np
import pandas as pd

DEFAULT_CANDIDATES = ["ema_stack_pullback|force_index H4", "sr_break_retest|ema_stack_pullback H4",
                      "atr_breakout H4", "macd_cross H4"]
RISK_USD = 100.0                     # 1 % of the $10,000 study account
LOOKBACK_DAYS = 30                   # covers a confirming trade opened before `start` (max_hold 48 x H4 = 8 days)


def _ema(x, n):
    return pd.Series(x).ewm(span=n, adjust=False).mean().to_numpy()


def _adx(h, l, c, n=14):
    """Same formula as the study (t2_scalp_study.adx, Wilder smoothing via ewm alpha 1/n)."""
    up, dn = np.diff(h, prepend=h[0]), -np.diff(l, prepend=l[0])
    pdm = np.where((up > dn) & (up > 0), up, 0.0)
    mdm = np.where((dn > up) & (dn > 0), dn, 0.0)
    tr = np.maximum.reduce([h - l, np.abs(h - np.roll(c, 1)), np.abs(l - np.roll(c, 1))])
    tr[0] = h[0] - l[0]
    w = lambda x: pd.Series(x).ewm(alpha=1 / n, adjust=False).mean().to_numpy()   # noqa: E731
    atr = w(tr)
    pdi, mdi = 100 * w(pdm) / atr, 100 * w(mdm) / atr
    dx = 100 * np.abs(pdi - mdi) / np.maximum(pdi + mdi, 1e-9)
    return w(dx)


def bias_table(store, start) -> pd.DataFrame:
    """grand_sweep/analyze.py bias_table() on the live store (from start - 700 days: EWM warm-up converged)."""
    out = []
    for tf, hrs in (("H4", 4), ("H1", 1)):
        d = store.read(tf, start - pd.Timedelta(days=700))
        d = d.sort_values("time").drop_duplicates("time").reset_index(drop=True)
        c = d.close.to_numpy(float)
        e20, e50 = _ema(c, 20), _ema(c, 50)
        b = np.where((c > e50) & (e20 > e50), 1, np.where((c < e50) & (e20 < e50), -1, 0))
        if tf == "H4":
            b = np.where(_adx(d.high.to_numpy(float), d.low.to_numpy(float), c) >= 20, b, 0)
        t = pd.to_datetime(d.time, utc=True) + pd.Timedelta(hours=hrs)
        out.append(pd.DataFrame({"avail": t.astype("datetime64[ns, UTC]"), f"b_{tf}": b}).sort_values("avail"))
    t = pd.merge_asof(out[1], out[0], on="avail")
    t["bias"] = np.where(t.b_H4 == t.b_H1, t.b_H4, 0)
    return t[["avail", "bias"]]


def _costs(settings):
    from xr.engine import Costs
    r = settings.raw.get("costs_realistic") or {}
    return Costs(0.15, 0.05, 0.10, 100, 0.0, ambiguity="conservative", delay_bars=int(r.get("delay_bars", 1)),
                 swap_long=r.get("swap_long_usd_per_lot", 0.0), swap_short=r.get("swap_short_usd_per_lot", 0.0),
                 triple_swap_weekday=r.get("triple_swap_weekday", 2))


def _norm(t: pd.DataFrame) -> pd.DataFrame:
    if t is None or not len(t) or "r_net" not in t:
        return pd.DataFrame(columns=["entry_utc", "exit_utc", "direction", "entry", "exit", "stop", "target",
                                     "reason", "r_net", "pnl_usd"])
    t = t.copy()
    t["entry_utc"] = pd.to_datetime(t.entry_utc, utc=True)
    t["exit_utc"] = pd.to_datetime(t.exit_utc, utc=True)
    return t.sort_values("entry_utc").reset_index(drop=True)


def combo_filter(a: pd.DataFrame, b: pd.DataFrame) -> pd.DataFrame:
    """combos.py rule: latest B entry <= A entry, B exit > A entry, same direction."""
    if not len(a) or not len(b):
        return a.iloc[0:0]
    ea = a.entry_utc.astype("int64").to_numpy()
    eb, xb = b.entry_utc.astype("int64").to_numpy(), b.exit_utc.astype("int64").to_numpy()
    i = np.searchsorted(eb, ea, side="right") - 1
    j = np.where(i >= 0, i, 0)
    ok = (i >= 0) & (xb[j] > ea) & (b.direction.to_numpy()[j] == a.direction.to_numpy())
    return a[ok].reset_index(drop=True)


def bias_filter(a: pd.DataFrame, bt: pd.DataFrame) -> pd.DataFrame:
    if not len(a):
        return a
    a = a.sort_values("entry_utc").copy()
    a["_k"] = a.entry_utc.astype("datetime64[ns, UTC]")
    bt = bt.assign(avail=bt.avail.astype("datetime64[ns, UTC]"))
    m = pd.merge_asof(a, bt, left_on="_k", right_on="avail")
    return m[m.direction == m.bias].drop(columns=["_k", "avail", "bias"]).reset_index(drop=True)


def one_position(t: pd.DataFrame) -> pd.DataFrame:
    keep, busy = [], None
    for k, r in t.iterrows():
        if busy is not None and r.entry_utc < busy:
            continue
        keep.append(k)
        busy = r.exit_utc
    return t.loc[keep].reset_index(drop=True)


class ShadowForward:
    def __init__(self, settings, store=None, db=None):
        from xr.data.store import Store
        self.s = settings
        self.cfg = settings.raw.get("shadow") or {}
        self.store = store or Store(settings.path("historical"))
        self.db = db
        self.dir = settings.root / "data" / "shadow"
        self.report = settings.root / "reports" / "SHADOW_FORWARD.md"

    @property
    def enabled(self) -> bool:
        return bool(self.cfg.get("enabled", False))

    @property
    def start(self) -> pd.Timestamp:
        return pd.Timestamp(self.cfg.get("start", "2026-12-14T00:00:00Z")).tz_convert("UTC")

    @property
    def candidates(self) -> list:
        return list(self.cfg.get("candidates") or DEFAULT_CANDIDATES)

    def _state(self) -> dict:
        p = self.dir / "state.json"
        try:
            return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        except ValueError:
            return {}

    def _write(self, name, text):
        p = name if hasattr(name, "parent") else self.dir / name
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(p)

    def last_h4_close(self, now) -> str:
        h4 = self.store.read("H4", pd.Timestamp(now) - pd.Timedelta(days=5))
        if h4.empty:
            return ""
        t = pd.to_datetime(h4.time, utc=True) + pd.Timedelta(hours=4)
        t = t[t <= pd.Timestamp(now)]
        return str(t.iat[-1]) if len(t) else ""

    def maybe_update(self, now=None) -> dict:
        """Called from the PAPER loop each M15 cycle; does real work only when a new H4 bar has closed."""
        try:
            if not self.enabled:
                return {"skipped": "disabled"}
            now = pd.Timestamp(now if now is not None else pd.Timestamp.now(tz="UTC"))
            if now < self.start:
                return {"skipped": "before start"}
            h4 = self.last_h4_close(now)
            if not h4 or h4 == self._state().get("last_h4"):
                return {"skipped": "no new H4 bar"}
            res = self.update(now)
            self._write("state.json", json.dumps({"last_h4": h4, "updated_utc": str(now)}, indent=1))
            return res
        except Exception as e:                       # noqa: BLE001 - shadow must never disturb the trader
            return {"error": f"{type(e).__name__}: {e}"}

    def trades(self, now) -> pd.DataFrame:
        from agents.backtest_agent import BacktestAgent
        from strategies import library
        bt_agent = BacktestAgent(self.s, self.db, self.store)
        costs, lots = _costs(self.s), self.s["costs"]["min_lot"]
        lo = self.start - pd.Timedelta(days=LOOKBACK_DAYS)
        hi = pd.Timestamp(now) + pd.Timedelta(minutes=1)
        cache, rows = {}, []

        def leg(fam, tf):
            if (fam, tf) not in cache:
                if fam not in library.FAMILIES:
                    raise ValueError(f"unknown family {fam}")
                cache[(fam, tf)] = _norm(bt_agent.trades(fam, {}, tf, lo.tz_localize(None), hi.tz_localize(None),
                                                         costs))       # BacktestAgent localizes to UTC itself
            return cache[(fam, tf)]

        bias = None
        m1 = self.store.read("M1", pd.Timestamp(now) - pd.Timedelta(days=3))
        last_m1 = pd.to_datetime(m1.time, utc=True).iat[-1] if len(m1) else None
        for name in self.candidates:
            spec, tf = name.rsplit(" ", 1)
            if "|" in spec:
                fa, fb = spec.split("|")
                t = combo_filter(leg(fa, tf), leg(fb, tf))
            else:
                t = leg(spec, tf)
                if tf != "D1":
                    bias = bias if bias is not None else bias_table(self.store, lo)
                    t = bias_filter(t, bias)
            t = one_position(t)
            t = t[t.entry_utc >= self.start].copy()
            t["strategy"] = name
            # still open = simulated to the end of the data without SL / TP / expiry yet
            if last_m1 is None or not len(t):
                t["status"] = "CLOSED"
            else:
                t["status"] = np.where((t.reason == "EXPIRE") & (t.exit_utc >= last_m1) &
                                       (t.exit_utc < t.entry_utc + pd.Timedelta(hours=4 * 48)), "OPEN", "CLOSED")
            t["usd_1pct"] = t.r_net * RISK_USD
            rows.append(t)
        cols = ["strategy", "status", "entry_utc", "exit_utc", "direction", "entry", "exit", "stop", "target",
                "reason", "r_net", "usd_1pct"]
        out = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=cols)
        return out[[c for c in cols if c in out]]

    @staticmethod
    def summarize(t: pd.DataFrame, names: list) -> dict:
        out = {}
        for n in names:
            x = t[(t.strategy == n) & (t.status == "CLOSED")]
            r = x.r_net.astype(float)
            g, l_ = r[r > 0].sum(), -r[r < 0].sum()
            out[n] = {"closed": int(len(x)), "open": int(((t.strategy == n) & (t.status == "OPEN")).sum()),
                      "wins": int((r > 0).sum()), "R": round(float(r.sum()), 3),
                      "usd_1pct": round(float(r.sum() * RISK_USD), 2),
                      "pf": round(float(g / l_), 3) if l_ > 0 else None,
                      "mean_R": round(float(r.mean()), 3) if len(r) else None}
        return out

    def update(self, now) -> dict:
        t = self.trades(now)
        summ = self.summarize(t, self.candidates)
        self.dir.mkdir(parents=True, exist_ok=True)
        self._write("forward_trades.csv", t.to_csv(index=False))
        meta = {"updated_utc": str(now), "start_utc": str(self.start), "candidates": self.candidates,
                "summary": summ, "note": "PAPER SHADOW, log only; post-hoc candidates (selection from ~53k); "
                                         "no decision before >= 30 closed trades per candidate"}
        self._write("forward_summary.json", json.dumps(meta, indent=1, default=str))
        self._write(self.report, self.markdown(t, summ, now))
        return {"updated": str(now), "summary": summ}

    def markdown(self, t, summ, now) -> str:
        L = ["# PAPER SHADOW forward test (log only)", "",
             f"Start {self.start:%Y-%m-%d %H:%M} UTC (first market day after the study data, which ends 2026-12-11). "
             f"Updated {pd.Timestamp(now):%Y-%m-%d %H:%M} UTC.",
             "Rules exactly as the 2026-12-14 studies (combo: confirming strategy in a same-direction position; "
             "singles: H4+H1 bias with ADX >= 20); ONE position per candidate; $ = R x $100 (1 % of $10k, fixed). "
             "No orders, no Telegram, production C-checks NOT applied (that is the DEMO's job).", "",
             "These are POST-HOC picks (~53,000 tested). Do not judge before >= 30 closed trades each.", "",
             "| Candidate | Closed | Open | Wins | R | $ (1 %) | PF | mean R |", "|---|---|---|---|---|---|---|---|"]
        for n, s in summ.items():
            L.append(f"| {n} | {s['closed']} | {s['open']} | {s['wins']} | {s['R']:+.2f} | {s['usd_1pct']:+.2f} | "
                     f"{s['pf'] if s['pf'] is not None else '-'} | "
                     f"{s['mean_R'] if s['mean_R'] is not None else '-'} |")
        L += ["", "## Trades", ""]
        if len(t):
            L += ["| Candidate | Status | Entry UTC | Dir | Entry | Stop | Exit UTC | Exit | Reason | R |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
            for r in t.sort_values("entry_utc").itertuples():
                L.append(f"| {r.strategy} | {r.status} | {r.entry_utc:%Y-%m-%d %H:%M} | "
                         f"{'BUY' if r.direction == 1 else 'SELL'} | {r.entry:.2f} | {r.stop:.2f} | "
                         f"{'-' if r.status == 'OPEN' else f'{r.exit_utc:%Y-%m-%d %H:%M}'} | "
                         f"{'-' if r.status == 'OPEN' else f'{r.exit:.2f}'} | "
                         f"{'running' if r.status == 'OPEN' else r.reason} | "
                         f"{'-' if r.status == 'OPEN' else f'{r.r_net:+.2f}'} |")
        else:
            L.append("No trade yet.")
        return "\n".join(L) + "\n"
