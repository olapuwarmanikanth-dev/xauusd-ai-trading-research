"""AGENT 13 - Regime lab ("driverless-car" training, operator 2026-12-07). Research only, no orders.

Steps (each cached, resumable, all causal - a value is used only after its `avail` time):
  labels    H4 regime per bar: trend (up / down / range from EMA200 side + EMA50 slope + ADX), volatility tercile
            (ATR% ranked in the PAST 500 bars only), shock (an H1 range >= 3 x ATR in the last 4 h), news window
            (FOMC / NFP within -2 h .. +2 h; scheduled events are public in advance).
  trades    full 2014..now trade lists of the candidate configurations (the near misses of the validation queue).
  odd       per-strategy operating domain chosen on TRAIN only: a (trend x vol) cell is allowed when it has >= 20
            train trades with expectancy > 0; unknown cells -> NO_TRADE; news windows blocked if train says so.
  router    all candidates together, one position at a time, a trade is taken only inside its domain.
  edge      named crises + the 10 largest daily moves in the data + FOMC / NFP windows: behaviour of each strategy.
  meta      meta-labeling: logistic model (numpy, L2) on entry context -> TAKE / SKIP, fitted on TRAIN only.
  disengage novelty (Mahalanobis distance beyond the train 99th percentile) + losing-streak pause -> WAIT.
  lucky     deflated Sharpe ratio (selection over all optimisation trials) + random-entry benchmark.
Splits: train / validation / oos / forward. The candidates were ranked with validation + OOS results, so the
FORWARD period (2026, never used anywhere) is the only fully clean judge; reports say so.
Risk unit: 1 R = $5 (1 % of the $500 demo balance). Evidence only - never a profitability claim."""

import json
import math

import numpy as np
import pandas as pd

from agents.backtest_agent import BacktestAgent
from xr import indicators as ind
from xr.db import now
from xr.engine import Order, simulate, to_frame
from xr.stats import deflated_sharpe  # noqa: F401  (moved to xr.stats, Step 2)

R_USD = 5.0
MIN_CELL = 20
EDGE_WINDOWS = {
    "SNB franc shock 2015": ("2015-01-14", "2015-01-24"),
    "Brexit vote 2016": ("2016-06-22", "2016-07-01"),
    "US election 2016": ("2016-11-07", "2016-11-17"),
    "COVID crash 2020": ("2020-02-20", "2020-04-16"),
    "Gold record + crash Aug 2020": ("2020-08-03", "2020-09-01"),
    "Rate-hike cycle 2022": ("2022-03-01", "2022-12-01"),
    "SVB bank crisis 2023": ("2023-03-08", "2023-03-25"),
}
NUM_FEATS = ["align", "vol_pct", "adx", "ext_atr", "news", "shock", "dxy_fav", "ry_fav", "cot_fav", "recent_r",
             "s_asia", "s_london", "s_ny"]


# ---------------------------------------------------------------- helpers
def _ns(s) -> np.ndarray:
    """tz-aware UTC series -> naive datetime64[ns] array (numpy maths on tz-aware data gives objects)."""
    return pd.to_datetime(pd.Series(s), utc=True).dt.tz_convert(None).to_numpy().astype("datetime64[ns]")


from xr.regime import adx, classify, past_rank  # noqa: E402,F401  (one regime definition, Step 7)


def stats_r(r: pd.Series) -> dict:
    r = pd.Series(r, dtype=float).dropna()
    if r.empty:
        return {"trades": 0, "exp_r": None, "pf": None, "net_usd": 0.0, "max_dd_r": 0.0, "win": None}
    gp, gl = r[r > 0].sum(), -r[r <= 0].sum()
    eq = r.cumsum()
    dd = float((eq.cummax().clip(lower=0) - eq).max())
    return {"trades": int(len(r)), "exp_r": round(float(r.mean()), 3), "pf": round(gp / gl, 2) if gl > 0 else None,
            "net_usd": round(float(r.sum()) * R_USD, 0), "max_dd_r": round(dd, 1),
            "win": round(100 * float((r > 0).mean()), 1)}


class Logit:
    """Plain L2 logistic regression (Newton steps) - sklearn is not installed and not needed."""

    def __init__(self, lam: float = 1.0):
        self.lam = lam

    def fit(self, x: np.ndarray, y: np.ndarray):
        self.mu, self.sd = x.mean(0), x.std(0) + 1e-9
        z = np.c_[np.ones(len(x)), (x - self.mu) / self.sd]
        w = np.zeros(z.shape[1])
        reg = self.lam * np.eye(len(w))
        reg[0, 0] = 0
        for _ in range(50):
            p = 1 / (1 + np.exp(-z @ w))
            g = z.T @ (p - y) + reg @ w
            h = (z * (p * (1 - p))[:, None]).T @ z + reg
            step = np.linalg.solve(h, g)
            w -= step
            if np.abs(step).max() < 1e-8:
                break
        self.w = w
        return self

    def proba(self, x: np.ndarray) -> np.ndarray:
        z = np.c_[np.ones(len(x)), (x - self.mu) / self.sd]
        return 1 / (1 + np.exp(-z @ self.w))


# ---------------------------------------------------------------- the lab
class RegimeLab:
    name = "regime_lab"

    def __init__(self, settings, db, store=None):
        self.s, self.db = settings, db
        self.bt = BacktestAgent(settings, db, store)
        self.store = self.bt.store
        self.dir = settings.root / "data" / "processed" / "regime_lab"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.ctx = settings.root / "data" / "context"
        self.sp = {k: (pd.Timestamp(a, tz="UTC"), pd.Timestamp(b, tz="UTC")) for k, (a, b) in settings.splits.items()}
        self.end = pd.Timestamp.now(tz="UTC").floor("D")

    def split_of(self, t: pd.Series) -> pd.Series:
        out = pd.Series("none", index=t.index)
        for k, (a, b) in self.sp.items():
            out[(t >= a) & (t < b)] = k
        return out

    # ------------------------------------------------ labels
    def labels(self, force: bool = False) -> pd.DataFrame:
        f = self.dir / "regimes_H4.parquet"
        if f.exists() and not force:
            return pd.read_parquet(f)
        h4 = self.store.read("H4", "2013-01-01", self.end + pd.Timedelta(days=1))
        h1 = self.store.read("H1", "2013-01-01", self.end + pd.Timedelta(days=1))
        cal = self.calendar()
        b = classify(h4, h1, cal.time if len(cal) else None)
        keep = ["time", "avail", "close", "trend", "vol", "vol_pct", "adx", "ext_atr", "shock", "atr", "direction",
                "vol_change", "abnormal", "er"]
        b = b[keep].dropna(subset=["vol_pct"]).reset_index(drop=True)
        b.to_parquet(f, index=False)
        return b

    def calendar(self) -> pd.DataFrame:
        f = self.ctx / "calendar.parquet"
        return pd.read_parquet(f) if f.exists() else pd.DataFrame(columns=["time", "event"])

    # ------------------------------------------------ candidates + trades
    def candidates(self, min_checks: int = 8) -> list:
        g = {}
        for name, p, d in self.db.con.execute("SELECT check_name, passed, detail_json FROM validations"):
            j = json.loads(d)
            k = j.get("vid")
            if not k:                                           # early runs had no run id - cannot be grouped
                continue
            g.setdefault(k, {"family": j["family"], "tf": j["tf"], "params": j["params"], "n": 0})
            g[k]["n"] += int(p)
        best = {}
        for c in g.values():                                    # one (best) configuration per family x tf
            key = (c["family"], c["tf"])
            if c["n"] >= min_checks and (key not in best or c["n"] > best[key]["n"]):
                best[key] = c
        return sorted(best.values(), key=lambda c: -c["n"])

    def trades(self, cand: dict) -> pd.DataFrame:
        f = self.dir / f"trades_{cand['family'].replace(':', '_')}_{cand['tf']}.parquet"
        if f.exists():
            return pd.read_parquet(f)
        tr = self.bt.trades(cand["family"], cand["params"], cand["tf"], "2014-01-01", str(self.end.date()))
        tr = tr[["entry_utc", "exit_utc", "direction", "entry", "stop", "target", "r", "pnl_usd"]].copy()
        tr.to_parquet(f, index=False)
        return tr

    def labelled(self, cand: dict) -> pd.DataFrame:
        tr = self.trades(cand).sort_values("entry_utc").reset_index(drop=True)
        if tr.empty:
            return tr
        tr["entry_utc"] = pd.to_datetime(tr.entry_utc, utc=True).astype("datetime64[us, UTC]")
        tr["exit_utc"] = pd.to_datetime(tr.exit_utc, utc=True).astype("datetime64[us, UTC]")
        lab = self.labels()
        lab = lab.assign(avail=lab.avail.astype("datetime64[us, UTC]"))
        tr = pd.merge_asof(tr, lab.drop(columns=["time", "close"]), left_on="entry_utc", right_on="avail")
        cal = self.calendar()
        ev = np.sort(_ns(cal.time)) if len(cal) else np.array([])
        if len(ev):
            e = _ns(tr.entry_utc)
            i = np.searchsorted(ev, e)
            nxt = np.where(i < len(ev), ev[np.minimum(i, len(ev) - 1)], np.datetime64("NaT", "ns"))
            prv = np.where(i > 0, ev[np.maximum(i - 1, 0)], np.datetime64("NaT", "ns"))
            dn = (nxt - e) / np.timedelta64(1, "h")
            dp = (e - prv) / np.timedelta64(1, "h")
            tr["news"] = ((np.nan_to_num(dn, nan=99) <= 2) | (np.nan_to_num(dp, nan=99) <= 2)).astype(int)
        else:
            tr["news"] = 0
        tr["split"] = self.split_of(tr.entry_utc)
        tr["cell"] = tr.trend.astype(str) + "/" + tr.vol.astype(str)
        tr["align"] = np.where(tr.trend == "up", 1, np.where(tr.trend == "down", -1, 0)) * tr.direction
        tr["strategy"] = f"{cand['family']} {cand['tf']}"
        return tr

    # ------------------------------------------------ ODD + router
    def odd(self, tr: pd.DataFrame) -> dict:
        t = tr[tr.split == "train"]
        cells = {}
        for c, g in t.groupby("cell"):
            cells[c] = {"trades": int(len(g)), "exp_r": round(float(g.r.mean()), 3),
                        "allowed": bool(len(g) >= MIN_CELL and g.r.mean() > 0)}
        nw = t[t.news == 1]
        block_news = bool(len(nw) >= MIN_CELL and nw.r.mean() <= 0)
        return {"cells": cells, "block_news": block_news, "news_train": stats_r(nw.r)}

    @staticmethod
    def in_domain(tr: pd.DataFrame, dom: dict) -> pd.Series:
        ok = tr.cell.map(lambda c: dom["cells"].get(c, {}).get("allowed", False)).astype(bool)
        if dom["block_news"]:
            ok &= tr.news == 0
        return ok

    @staticmethod
    def one_at_a_time(tr: pd.DataFrame, prio: str = "prio") -> pd.DataFrame:
        tr = tr.sort_values(["entry_utc", prio], ascending=[True, False])
        keep, busy_until = [], pd.Timestamp("1970-01-01", tz="UTC")
        for row in tr.itertuples():
            if row.entry_utc >= busy_until:
                keep.append(row.Index)
                busy_until = row.exit_utc
        return tr.loc[keep]

    def by_split(self, tr: pd.DataFrame) -> dict:
        return {k: stats_r(tr[tr.split == k].r) for k in ("train", "validation", "oos", "forward")}

    # ------------------------------------------------ edge cases
    def edge(self, all_tr: pd.DataFrame) -> dict:
        d1 = self.store.read("D1", "2014-01-01", self.end + pd.Timedelta(days=1))
        d1["move"] = (d1.close / d1.close.shift() - 1) * 100
        big = d1.reindex(d1.move.abs().sort_values(ascending=False).index).head(10)
        windows = dict(EDGE_WINDOWS)
        for r in big.itertuples():
            day = r.time.normalize()
            windows[f"Big day {day:%Y-%m-%d} ({r.move:+.1f}%)"] = (str(day.date()),
                                                                  str((day + pd.Timedelta(days=2)).date()))
        out = {}
        for name, (a, b) in windows.items():
            a, b = pd.Timestamp(a, tz="UTC"), pd.Timestamp(b, tz="UTC")
            w = all_tr[(all_tr.entry_utc < b) & (all_tr.exit_utc > a)]
            out[name] = {"all": stats_r(w.r), "worst_trade_r": round(float(w.r.min()), 2) if len(w) else None,
                         "by_strategy": {s: round(float(g.r.sum()), 2) for s, g in w.groupby("strategy")}}
        for ev in ("FOMC", "NFP"):
            cal = self.calendar()
            ts = cal[cal.event == ev].time
            if ts.empty:
                continue
            e = np.sort(_ns(ts))
            x = _ns(all_tr.entry_utc)
            i = np.clip(np.searchsorted(e, x), 1, len(e) - 1)
            near = np.minimum(np.abs((e[i] - x) / np.timedelta64(1, "h")), np.abs((x - e[i - 1]) / np.timedelta64(1, "h")))
            out[f"{ev} +-2h (all years)"] = {"near": stats_r(all_tr.r[near <= 2]), "other": stats_r(all_tr.r[near > 2])}
        return out

    # ------------------------------------------------ context features for meta / novelty
    def features(self, tr: pd.DataFrame) -> pd.DataFrame:
        tr = tr.copy()
        e = tr[["entry_utc"]].reset_index()

        def asof(df, col, chg_periods=None):
            if df is None or df.empty:
                return pd.Series(0.0, index=tr.index)
            d = df.copy()
            d["avail"] = pd.to_datetime(d.avail, utc=True).astype("datetime64[us, UTC]")
            d = d.sort_values("avail")
            v = d[col] if chg_periods is None else d[col].diff(chg_periods)
            d = d.assign(v=v)[["avail", "v"]].dropna()
            m = pd.merge_asof(e.sort_values("entry_utc"), d, left_on="entry_utc", right_on="avail")
            return m.set_index("index").v.reindex(tr.index).fillna(0.0)

        def load(name):
            f = self.ctx / name
            return pd.read_parquet(f) if f.exists() else None

        dxy, ry, cot = load("dxy_synth_H1.parquet"), load("DFII10.parquet"), load("cot_gold.parquet")
        tr["dxy_fav"] = -asof(dxy, "dxy", 24) * tr.direction            # falling dollar favours a gold BUY
        tr["ry_fav"] = -asof(ry, "DFII10", 5) * tr.direction            # falling real yield favours a BUY
        tr["cot_fav"] = asof(cot, "cot_z") * tr.direction
        h = tr.entry_utc.dt.hour
        tr["s_asia"], tr["s_london"], tr["s_ny"] = ((h < 7).astype(int), ((h >= 7) & (h < 12)).astype(int),
                                                    ((h >= 12) & (h < 17)).astype(int))
        tr["ext_atr"] = tr.ext_atr * tr.direction
        rec = []                                                          # strategy's own last 10 CLOSED trades
        for s, g in tr.groupby("strategy"):
            ex = g.sort_values("exit_utc")
            ex_t, ex_r = _ns(ex.exit_utc), ex.r.to_numpy()
            cs = np.concatenate([[0], np.cumsum(ex_r)])
            for idx, t in zip(g.index, _ns(g.entry_utc)):
                n = np.searchsorted(ex_t, t, side="right")
                k = min(n, 10)
                rec.append((idx, (cs[n] - cs[n - k]) / k if k else 0.0))
        tr["recent_r"] = pd.Series(dict(rec)).reindex(tr.index).fillna(0.0)
        tr[NUM_FEATS] = tr[NUM_FEATS].astype(float).fillna(0.0)
        return tr

    def meta(self, tr: pd.DataFrame, skip_share: float = 0.3) -> dict:
        t = tr[tr.split == "train"]
        model = Logit(lam=5.0).fit(t[NUM_FEATS].to_numpy(), (t.r > 0).to_numpy().astype(float))
        tr["p_win"] = model.proba(tr[NUM_FEATS].to_numpy())
        cut = float(np.quantile(tr.loc[tr.split == "train", "p_win"], skip_share))
        tr["meta_take"] = tr.p_win >= cut
        coef = dict(zip(NUM_FEATS, np.round(model.w[1:], 3)))
        return {"cut": round(cut, 4), "coef": {k: float(v) for k, v in sorted(coef.items(), key=lambda x: -abs(x[1]))}}

    def disengage(self, tr: pd.DataFrame, q: float = 0.99, streak: int = 4, pause_days: int = 10) -> dict:
        t = tr[tr.split == "train"][NUM_FEATS].to_numpy()
        mu, cov = t.mean(0), np.cov(t, rowvar=False) + np.eye(len(NUM_FEATS)) * 1e-6
        inv = np.linalg.inv(cov)
        x = tr[NUM_FEATS].to_numpy() - mu
        tr["novelty"] = np.sqrt(np.einsum("ij,jk,ik->i", x, inv, x))
        lim = float(np.quantile(tr.loc[tr.split == "train", "novelty"], q))
        tr["novel_skip"] = tr.novelty > lim
        tr["streak_skip"] = False                                     # pause a strategy after `streak` losses in a row
        for s, g in tr.groupby("strategy"):
            ex = g.sort_values("exit_utc")
            pause_until, losses = None, 0
            hist = list(zip(ex.exit_utc, ex.r))
            j = 0
            for idx, t0 in g.sort_values("entry_utc").entry_utc.items():
                while j < len(hist) and hist[j][0] <= t0:
                    losses = losses + 1 if hist[j][1] <= 0 else 0
                    if losses >= streak:
                        pause_until, losses = hist[j][0] + pd.Timedelta(days=pause_days), 0
                    j += 1
                if pause_until is not None and t0 < pause_until:
                    tr.at[idx, "streak_skip"] = True
        return {"novelty_limit": round(lim, 2), "streak": streak, "pause_days": pause_days}

    # ------------------------------------------------ lucky-winner tests
    def random_benchmark(self, tr: pd.DataFrame, cand: dict, runs: int = 100, seed: int = 11) -> dict:
        """Same number of trades, same directions / stop and target distances / holding caps, RANDOM entry times
        (H4 bar closes) on validation + OOS + forward. p = share of random runs whose mean R >= the real one."""
        t = tr[tr.split.isin(["validation", "oos", "forward"])]
        if len(t) < 30:
            return {"p_value": None}
        a, b = t.entry_utc.min(), t.exit_utc.max() + pd.Timedelta(days=15)
        m1 = self.store.read("M1", a, b)
        h4 = self.store.read("H4", a, b)
        closes = _ns(h4.time + pd.Timedelta(hours=4))
        closes = closes[closes < _ns([t.entry_utc.max()])[0]]
        m1t = _ns(m1.time)
        risk = (t.entry - t.stop).abs().to_numpy()
        tgt = (t.target - t.entry).abs().to_numpy()
        hold_s = float(np.percentile((t.exit_utc - t.entry_utc).dt.total_seconds(), 95))
        dirs = t.direction.to_numpy()
        rng = np.random.default_rng(seed)
        real = float(t.r.mean())
        means = []
        for _ in range(runs):
            orders = []
            for k in rng.permutation(len(t)):
                c64 = rng.choice(closes)
                ts = pd.Timestamp(c64).tz_localize("UTC")
                i = np.searchsorted(m1t, c64)
                if i >= len(m1):
                    continue
                px, d = float(m1.open.iat[i]), int(dirs[k])
                tg = px + d * tgt[k] if np.isfinite(tgt[k]) and tgt[k] > 0 else None
                orders.append(Order(time=ts, direction=d, stop=px - d * risk[k], target=tg,
                                    expire=ts + pd.Timedelta(seconds=hold_s)))
            fr = to_frame(simulate(sorted(orders, key=lambda o: o.time), m1, self.bt.costs()),
                          self.s["costs"]["min_lot"], self.bt.costs())
            means.append(float(fr.r.mean()) if len(fr) else 0.0)
        means = np.array(means)
        return {"real_mean_r": round(real, 3), "random_mean_r": round(float(means.mean()), 3),
                "random_p95_r": round(float(np.percentile(means, 95)), 3),
                "p_value": round(float((means >= real).mean()), 3), "runs": runs}

    # ------------------------------------------------ full run
    def run(self, min_checks: int = 8, random_top: int = 3, runs: int = 100) -> dict:
        cands = self.candidates(min_checks)
        self.db.log(self.name, f"{len(cands)} candidate configurations")
        parts, odds = [], {}
        for c in cands:
            tr = self.labelled(c)
            if tr.empty:
                continue
            odds[tr.strategy.iat[0]] = self.odd(tr)
            parts.append(tr)
        all_tr = self.features(pd.concat(parts, ignore_index=True))
        rep = {"created_utc": now(), "candidates": [f"{c['family']} {c['tf']} ({c['n']}/11)" for c in cands]}
        lab = self.labels()
        lab["year"] = lab.time.dt.year
        rep["regime_share_by_year"] = (lab.groupby("year").trend.value_counts(normalize=True).unstack().fillna(0)
                                       .round(2).to_dict("index"))
        rep["cell_by_strategy_train"] = {s: o["cells"] for s, o in odds.items()}
        all_tr["in_domain"] = False
        all_tr["prio"] = 0.0
        for s, o in odds.items():
            m = all_tr.strategy == s
            all_tr.loc[m, "in_domain"] = self.in_domain(all_tr[m], o)
            all_tr.loc[m, "prio"] = all_tr[m].cell.map(lambda c: o["cells"].get(c, {}).get("exp_r", 0.0)).astype(float)
        per = {}
        for s, g in all_tr.groupby("strategy"):
            per[s] = {"base": self.by_split(g), "odd": self.by_split(g[g.in_domain]),
                      "block_news": odds[s]["block_news"]}
        rep["per_strategy"] = per
        rep["edge_cases"] = self.edge(all_tr)
        rep["meta"] = self.meta(all_tr)
        rep["disengage"] = self.disengage(all_tr)
        stages = {
            "1 all candidates, one position": all_tr.index == all_tr.index,
            "2 + ODD router": all_tr.in_domain,
            "3 + meta-label": all_tr.in_domain & all_tr.meta_take,
            "4 + novelty / streak WAIT": all_tr.in_domain & all_tr.meta_take & ~all_tr.novel_skip & ~all_tr.streak_skip,
        }
        rep["router_stages"] = {k: self.by_split(self.one_at_a_time(all_tr[m])) for k, m in stages.items()}
        rep["regime_rules"] = self.regime_rules(all_tr)
        final = self.one_at_a_time(all_tr[stages["4 + novelty / streak WAIT"]])
        rep["final_yearly_r"] = {int(y): round(float(g.r.sum()), 1) for y, g in final.groupby(final.exit_utc.dt.year)}
        n_trials = self.db.con.execute("SELECT COUNT(*) FROM optimization_trials").fetchone()[0]
        v = self._sr_var_per_trade()
        lucky = {}
        top = sorted(per, key=lambda s: -(per[s]["base"]["oos"]["exp_r"] or -9))[:random_top]
        for s, g in all_tr.groupby("strategy"):
            lucky[s] = {"deflated_sharpe": deflated_sharpe(g[g.split == "train"].r.to_numpy(), n_trials, v)}
        for s in top:
            c = next(c for c in cands if f"{c['family']} {c['tf']}" == s)
            lucky[s]["random_entry"] = self.random_benchmark(all_tr[all_tr.strategy == s], c, runs)
            self.db.log(self.name, f"random benchmark {s}: {lucky[s]['random_entry']}")
        rep["lucky"] = {"n_trials": n_trials, "tests": lucky}
        self.write(rep)
        return rep

    def regime_rules(self, all_tr: pd.DataFrame, min_trades: int = 30) -> list:
        """Step 7: candidate rule 'skip trades in regime X' is PROPOSED from train only (train expectancy < 0 with
        >= min_trades) and ACCEPTED only if it improves expectancy versus the no-filter baseline on validation AND
        on OOS independently. Rejected rules are kept in the report - nothing is assumed to help."""
        base = self.one_at_a_time(all_tr)
        b_stats = self.by_split(base)
        out = []
        for col in ("direction", "vol", "vol_change", "abnormal"):
            if col not in all_tr:
                continue
            tr = all_tr[all_tr.split == "train"]
            for val, g in tr.groupby(col):
                if len(g) < min_trades or g.r.mean() >= 0:
                    continue
                f = self.by_split(self.one_at_a_time(all_tr[all_tr[col] != val]))
                better = [s for s in ("validation", "oos") if (f[s]["exp_r"] or -9) > (b_stats[s]["exp_r"] or -9)]
                out.append({"rule": f"skip {col}={val}", "train_exp_r": round(float(g.r.mean()), 3),
                            "train_trades": int(len(g)), "baseline": {s: b_stats[s]["exp_r"] for s in b_stats},
                            "filtered": {s: f[s]["exp_r"] for s in f},
                            "verdict": "ACCEPTED" if len(better) == 2 else "REJECTED"})
        return out

    def _sr_var_per_trade(self) -> float:
        """Variance of per-trade Sharpe across the tried configurations, estimated from the validated winners'
        per-trade expectancy / spread (annual Sharpe is not comparable to a per-trade Sharpe)."""
        vals = []
        for (d,) in self.db.con.execute("SELECT detail_json FROM failed_strategies"):
            m = json.loads(d).get("metrics", {}).get("train", {})
            if m.get("trades", 0) >= 30 and m.get("expectancy_r") is not None and m.get("avg_loss"):
                aw, al, wr = m.get("avg_win") or 0, abs(m.get("avg_loss")), (m.get("win_rate") or 0) / 100
                rr = aw / al if al else 0
                mu = wr * rr - (1 - wr)
                sd = math.sqrt(max(wr * rr * rr + (1 - wr) - mu * mu, 1e-9))
                vals.append(mu / sd)
        return float(np.var(vals)) if len(vals) > 1 else 0.01

    # ------------------------------------------------ report
    def write(self, rep: dict):
        kdir = self.s.root / "knowledge"
        (kdir / "regime_lab.json").write_text(json.dumps(rep, indent=1, default=str), encoding="utf-8")
        L = [f"# Regime lab - driverless-car style training ({rep['created_utc'][:16]} UTC)", "",
             "Research evidence only, never a profitability claim. 1 R = $5 (1 % of $500). Candidates were ranked",
             "with validation + OOS results, so **forward (2026, never used) is the only clean judge**.", "",
             "Candidates: " + ", ".join(rep["candidates"]), "", "## Router stages (one position at a time)", "",
             "| Stage | Train | Validation | OOS | Forward 2026 |", "|---|---|---|---|---|"]

        def cell(x):
            return f"{x['trades']} tr / {x['exp_r']} R / PF {x['pf']} / ${x['net_usd']:,.0f} / DD {x['max_dd_r']} R" \
                if x["trades"] else "0 trades"
        for k, v in rep["router_stages"].items():
            L.append(f"| {k} | " + " | ".join(cell(v[s]) for s in ("train", "validation", "oos", "forward")) + " |")
        L += ["", "Final system yearly R: " + ", ".join(f"{y}: {r:+}" for y, r in rep["final_yearly_r"].items()), "",
              "## Per strategy: base vs inside its operating domain (ODD chosen on train)", "",
              "| Strategy | Split | Base | In ODD |", "|---|---|---|---|"]
        for s, p in rep["per_strategy"].items():
            for sp in ("validation", "oos", "forward"):
                L.append(f"| {s} | {sp} | {cell(p['base'][sp])} | {cell(p['odd'][sp])} |")
        L += ["", "## Regime rules (proposed on train, judged on validation AND OOS vs no-filter baseline)", "",
              "| Rule | train exp R (n) | baseline val / oos | filtered val / oos | verdict |", "|---|---|---|---|---|"]
        for r in rep.get("regime_rules", []):
            L.append(f"| {r['rule']} | {r['train_exp_r']} ({r['train_trades']}) | {r['baseline']['validation']} / "
                     f"{r['baseline']['oos']} | {r['filtered']['validation']} / {r['filtered']['oos']} | {r['verdict']} |")
        if not rep.get("regime_rules"):
            L.append("| no regime had negative train expectancy with enough trades | - | - | - | - |")
        L += ["", "## Lucky-winner tests", "",
              f"Optimisation trials behind the selection: {rep['lucky']['n_trials']}. Deflated Sharpe >= 0.95 and a",
              "random-entry p-value <= 0.05 are needed to call an edge real.", "",
              "| Strategy | per-trade SR | luck SR0 | DSR | real mean R | random mean R | random p95 | p |",
              "|---|---|---|---|---|---|---|---|"]
        for s, t in rep["lucky"]["tests"].items():
            d, r = t["deflated_sharpe"], t.get("random_entry", {})
            L.append(f"| {s} | {d.get('sr')} | {d.get('sr0_luck')} | {d.get('dsr')} | {r.get('real_mean_r', '-')} | "
                     f"{r.get('random_mean_r', '-')} | {r.get('random_p95_r', '-')} | {r.get('p_value', '-')} |")
        L += ["", "## Edge cases", "", "| Window | Trades | Sum / exp R | Worst trade R |", "|---|---|---|---|"]
        for k, v in rep["edge_cases"].items():
            if "all" in v:
                a = v["all"]
                L.append(f"| {k} | {a['trades']} | {a['exp_r']} R exp, ${a['net_usd']:,.0f} | {v['worst_trade_r']} |")
            else:
                L.append(f"| {k} | near {v['near']['trades']} / other {v['other']['trades']} | near "
                         f"{v['near']['exp_r']} R vs other {v['other']['exp_r']} R | - |")
        L += ["", "## Meta-label model (train only)", "", f"Skip cut p_win < {rep['meta']['cut']}. Coefficients "
              "(standardised, + = helps a win): " + ", ".join(f"{k} {v:+}" for k, v in rep["meta"]["coef"].items()),
              "", f"Disengage: novelty limit {rep['disengage']['novelty_limit']} (train 99th pct), pause "
              f"{rep['disengage']['pause_days']} days after {rep['disengage']['streak']} losses in a row.", "",
              "## Regime share by year (H4 bars)", "", "| Year | up | down | range |", "|---|---|---|---|"]
        for y, v in rep["regime_share_by_year"].items():
            L.append(f"| {y} | {v.get('up', 0)} | {v.get('down', 0)} | {v.get('range', 0)} |")
        txt = "\n".join(L) + "\n"
        d = self.s.root / "reports" / "research" / "regime"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"regime_lab_{now()[:10]}.md").write_text(txt, encoding="utf-8")
        (self.s.root / "docs" / "REGIME_LAB.md").write_text(txt, encoding="utf-8")
