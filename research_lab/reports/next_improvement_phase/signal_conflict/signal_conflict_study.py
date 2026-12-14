"""Signal-conflict study (operator request 2026-12-10, research only - production untouched).

Question: when a strategy's trade hit SL, which OTHER strategies had given an OPPOSITE-side signal while it was open?
When it hit TP, which gave a SAME-side signal? Full data 2004-01-01 .. now, all 20 validated candidates.

Fair checks (no hindsight):
  * a signal counts only if it became actionable (its entry_utc = fill time) strictly AFTER the anchor's entry and
    strictly BEFORE the anchor's exit (known while the trade was open);
  * warning value: P(SL | opposite signal seen) vs P(SL | none), Fisher exact test;
  * actionable test: "close the anchor at the first opposite signal" -> R at that moment (mark at the other
    strategy's fill price) minus the anchor's final R. Positive mean = closing early would have helped;
  * discovery 2004-2018 vs check 2019-2026 (out of sample) - a pair must hold in BOTH; Holm correction over pairs.
Reads the production bar store (read-only) through the production backtester; writes only into this folder."""

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

PROD = Path(r"<HOME>/XAUUSD_AI_RESEARCH")
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROD))

import math  # noqa: E402


def fisher_exact(tab):
    """Two-sided Fisher exact test (no scipy): sum of hypergeometric probabilities <= the observed one."""
    (a, b), (c, d) = tab
    r1, c1, n = a + b, a + c, a + b + c + d

    def lp(x):
        return (math.lgamma(r1 + 1) - math.lgamma(x + 1) - math.lgamma(r1 - x + 1) + math.lgamma(n - r1 + 1)
                - math.lgamma(c1 - x + 1) - math.lgamma(n - r1 - c1 + x + 1) - math.lgamma(n + 1) + math.lgamma(c1 + 1)
                + math.lgamma(n - c1 + 1))
    obs = lp(a)
    lo, hi = max(0, c1 - (n - r1)), min(r1, c1)
    return None, min(1.0, sum(math.exp(lp(x)) for x in range(lo, hi + 1) if lp(x) <= obs + 1e-9))


class _T:
    def __init__(self, p):
        self.pvalue = p


def ttest_1samp(x, mu=0.0):
    """Two-sided one-sample t test, normal approximation (all event counts used here are large or flagged)."""
    x = np.asarray(x, float)
    n = len(x)
    sd = x.std(ddof=1)
    if n < 3 or sd == 0:
        return _T(float("nan"))
    z = (x.mean() - mu) / (sd / math.sqrt(n))
    return _T(math.erfc(abs(z) / math.sqrt(2)))

from agents.regime_lab import RegimeLab  # noqa: E402
from xr import config  # noqa: E402
from xr.db import DB  # noqa: E402

START, END = "2004-01-01", str((pd.Timestamp.now(tz="UTC") + pd.Timedelta(days=1)).date())
SPLIT = pd.Timestamp("2019-01-01", tz="UTC")
CACHE = OUT / "trades_full"
CACHE.mkdir(exist_ok=True)


def load_trades():
    s = config.load()
    rl = RegimeLab(s, DB(s.path("database")))
    out = {}
    for c in rl.candidates():
        name = f"{c['family']} {c['tf']}"
        f = CACHE / f"{c['family']}_{c['tf']}.parquet"
        if not f.exists():
            t0 = time.time()
            t = rl.bt.trades(c["family"], c["params"], c["tf"], START, END)
            t.to_parquet(f, index=False)
            print(f"{name}: {len(t)} trades {time.time() - t0:.0f}s", flush=True)
        t = pd.read_parquet(f)
        t["entry_utc"] = pd.to_datetime(t.entry_utc, utc=True)
        t["exit_utc"] = pd.to_datetime(t.exit_utc, utc=True)
        out[name] = t.sort_values("entry_utc").reset_index(drop=True)
    return out


def pair_events(A: pd.DataFrame, B: pd.DataFrame):
    """For every anchor trade: first opposite / first same-side B signal strictly inside (entry, exit)."""
    bt = B.entry_utc.dt.tz_convert("UTC").dt.tz_localize(None).to_numpy("datetime64[ns]")
    bd, be = B.direction.to_numpy(), B.entry.to_numpy()
    rows = []
    for a in A.itertuples():
        ea = np.datetime64(a.entry_utc.tz_convert("UTC").tz_localize(None), "ns")
        xa = np.datetime64(a.exit_utc.tz_convert("UTC").tz_localize(None), "ns")
        lo, hi = np.searchsorted(bt, ea, "right"), np.searchsorted(bt, xa, "left")
        opp = same = None
        for j in range(lo, hi):
            if bd[j] == -a.direction and opp is None:
                opp = j
            if bd[j] == a.direction and same is None:
                same = j
            if opp is not None and same is not None:
                break
        risk = abs(a.entry - a.stop) or np.nan
        rows.append({"entry_utc": a.entry_utc, "reason": a.reason, "r": a.r, "opp": opp is not None,
                     "same": same is not None,
                     "r_at_opp": (be[opp] - a.entry) * a.direction / risk if opp is not None else np.nan})
    return pd.DataFrame(rows)


def stats(ev: pd.DataFrame) -> dict:
    sl, tp = ev[ev.reason == "SL"], ev[ev.reason == "TP"]
    out = {"n_sl": len(sl), "n_tp": len(tp),
           "opp_in_sl_pct": round(100 * sl.opp.mean(), 1) if len(sl) else np.nan,
           "opp_in_tp_pct": round(100 * tp.opp.mean(), 1) if len(tp) else np.nan,
           "same_in_tp_pct": round(100 * tp.same.mean(), 1) if len(tp) else np.nan,
           "same_in_sl_pct": round(100 * sl.same.mean(), 1) if len(sl) else np.nan}
    st = ev[ev.reason.isin(["SL", "TP"])]
    a, b = st[st.opp], st[~st.opp]
    out["p_sl_given_opp"] = round(float((a.reason == "SL").mean()), 3) if len(a) else np.nan
    out["p_sl_no_opp"] = round(float((b.reason == "SL").mean()), 3) if len(b) else np.nan
    if len(a) and len(b):
        out["fisher_p_opp"] = float(fisher_exact([[int((a.reason == "SL").sum()), int((a.reason == "TP").sum())],
                                                  [int((b.reason == "SL").sum()), int((b.reason == "TP").sum())]])[1])
    c, d = st[st.same], st[~st.same]
    out["p_tp_given_same"] = round(float((c.reason == "TP").mean()), 3) if len(c) else np.nan
    out["p_tp_no_same"] = round(float((d.reason == "TP").mean()), 3) if len(d) else np.nan
    x = ev.dropna(subset=["r_at_opp"])
    delta = (x.r_at_opp - x.r).to_numpy()
    out["n_exit_events"] = len(delta)
    out["exit_at_opp_mean_dR"] = round(float(delta.mean()), 3) if len(delta) else np.nan
    out["exit_at_opp_sum_dR"] = round(float(delta.sum()), 1) if len(delta) else np.nan
    out["exit_at_opp_p"] = float(ttest_1samp(delta, 0).pvalue) if len(delta) > 2 else np.nan
    return out


def main():
    T = load_trades()
    names = sorted(T)
    rows = []
    for an in names:
        for bn in names:
            if an == bn:
                continue
            ev = pair_events(T[an], T[bn])
            full = stats(ev)
            iso = stats(ev[ev.entry_utc < SPLIT])
            oos = stats(ev[ev.entry_utc >= SPLIT])
            rows.append({"anchor": an, "other": bn, **full,
                         "is_dR": iso["exit_at_opp_mean_dR"], "is_p": iso["exit_at_opp_p"],
                         "oos_dR": oos["exit_at_opp_mean_dR"], "oos_p": oos["exit_at_opp_p"], "oos_n": oos["n_exit_events"],
                         "is_psl_opp": iso["p_sl_given_opp"], "is_psl_no": iso["p_sl_no_opp"],
                         "oos_psl_opp": oos["p_sl_given_opp"], "oos_psl_no": oos["p_sl_no_opp"]})
        print("anchor done", an, flush=True)
    R = pd.DataFrame(rows)
    # Holm over all pairs for the actionable exit test (full-period p)
    p = R.exit_at_opp_p.fillna(1.0).to_numpy()
    order = np.argsort(p)
    m = len(p)
    holm = np.empty(m)
    run = 0.0
    for k, i in enumerate(order):
        run = max(run, min(1.0, (m - k) * p[i]))
        holm[i] = run
    R["exit_at_opp_p_holm"] = holm
    R["robust_exit_help"] = (R.exit_at_opp_p_holm < 0.05) & (R.is_dR > 0) & (R.oos_dR > 0) & (R.oos_p < 0.05)
    R.to_csv(OUT / "pair_results.csv", index=False)
    summary = {"period": [START, END], "split": str(SPLIT.date()), "strategies": names,
               "trades": {k: int(len(v)) for k, v in T.items()},
               "pairs": int(len(R)), "robust_exit_help_pairs": R[R.robust_exit_help][["anchor", "other", "exit_at_opp_mean_dR",
                                                                                    "is_dR", "oos_dR", "n_exit_events"]].to_dict("records")}
    (OUT / "summary.json").write_text(json.dumps(summary, indent=1, default=str), encoding="utf-8")
    print("DONE pairs", len(R), "robust", int(R.robust_exit_help.sum()), flush=True)


if __name__ == "__main__":
    main()
