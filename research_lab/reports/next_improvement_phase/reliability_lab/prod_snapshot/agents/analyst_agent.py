"""AGENT 9 - Market analyst (research only, never trades). Combines everything the system has learned with the
newest closed bars:
  1. regime now  - H4 trend (close vs EMA50 + EMA50 slope), H4 ADX14, H1 volatility percentile (ATR14 vs last
     year), current session;
  2. knowledge   - for every family x TF: latest train / validation / OOS results, validation verdict + failure
     reasons, best optimised parameters, expectancy by regime (from validation), recent edge (last 120 days);
  3. setups now  - every family whose signal fired on the LAST CLOSED bar: direction, entry (last close), stop,
     target, with its evidence. 'No trade' is a valid answer.
Writes reports/daily/analysis_<UTC>.md and returns the same data."""

import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from agents.backtest_agent import BacktestAgent
from strategies import library
from xr import indicators as ind
from xr.db import now

TFS = ("H1", "M15")


class AnalystAgent:
    name = "analyst"

    def __init__(self, settings, db, backtester: BacktestAgent = None):
        self.s, self.db = settings, db
        self.bt = backtester or BacktestAgent(settings, db)
        self.store = self.bt.store

    # ---------------- 1. regime
    def regime(self) -> dict:
        h4 = self.store.read("H4", pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=400))
        h1 = self.store.read("H1", pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=400))
        if len(h4) < 60 or len(h1) < 300:
            return {"error": "not enough recent bars - run `python main.py data update`"}
        e50 = ind.ema(h4.close, 50)
        trend = "UP" if h4.close.iat[-1] > e50.iat[-1] and e50.iat[-1] > e50.iat[-6] else \
            "DOWN" if h4.close.iat[-1] < e50.iat[-1] and e50.iat[-1] < e50.iat[-6] else "RANGE"
        up, dn = h4.high.diff(), -h4.low.diff()
        tr = ind.atr(h4, 14)
        pdi = 100 * up.where((up > dn) & (up > 0), 0).ewm(alpha=1 / 14, adjust=False).mean() / tr
        mdi = 100 * dn.where((dn > up) & (dn > 0), 0).ewm(alpha=1 / 14, adjust=False).mean() / tr
        adx = float((100 * (pdi - mdi).abs() / (pdi + mdi)).ewm(alpha=1 / 14, adjust=False).mean().iat[-1])
        a = ind.atr(h1, 14).dropna()
        pct = float((a.tail(6000) < a.iat[-1]).mean() * 100)
        nw = pd.Timestamp.now(tz="UTC")
        h = nw.hour
        session = "Asia" if h < 7 else "London" if h < 12 else "New York" if h < 21 else "Late / rollover"
        if nw - h1.time.iat[-1] > pd.Timedelta(hours=3):
            session = "MARKET CLOSED (weekend / holiday) - analysis uses the last session's bars"
        try:                                             # Step 7: the project-wide regime definition
            from xr.regime import latest
            cf = self.s.root / "data" / "context" / "calendar.parquet"
            unified = latest(h4, h1, pd.read_parquet(cf).time if cf.exists() else None)
        except Exception as e:
            unified = {"error": f"{type(e).__name__}: {e}"}
        return {"unified": unified, "as_of_bar_utc": str(h1.time.iat[-1]), "price": float(h1.close.iat[-1]), "h4_trend": trend,
                "h4_adx": round(adx, 1), "trend_strength": "strong" if adx >= 25 else "weak" if adx >= 20 else "none",
                "h1_atr": round(float(a.iat[-1]), 2), "volatility_pct": round(pct, 0),
                "volatility": "high" if pct >= 67 else "low" if pct < 33 else "mid", "session_now": session}

    # ---------------- 2. knowledge
    def knowledge(self) -> list:
        rows = self.db.query("SELECT config_json, split, metrics_json FROM backtest_runs WHERE status='done' AND "
                             "split IN ('train','validation','oos') ORDER BY id")
        k = {}
        for r in rows:
            c, m = json.loads(r["config_json"]), json.loads(r["metrics_json"] or "{}")
            e = k.setdefault((c["family"], c["tf"]), {"family": c["family"], "tf": c["tf"]})
            e[r["split"]] = {x: m.get(x) for x in ("trades", "net_profit", "profit_factor", "expectancy_r", "win_rate")}
            e["params"] = c["params"]
        for f in self.db.query("SELECT reason, detail_json FROM failed_strategies ORDER BY id"):
            d = json.loads(f["detail_json"] or "{}")
            e = k.get((d.get("family"), d.get("tf")))
            if e is not None:
                e["verdict"], e["fail_reasons"] = "FAILED", f["reason"]
                e["regimes"] = d.get("regimes")
        for v in self.db.query("SELECT json_extract(detail_json,'$.family') f, json_extract(detail_json,'$.tf') t "
                               "FROM validations WHERE json_extract(detail_json,'$.vid') IS NOT NULL "
                               "GROUP BY json_extract(detail_json,'$.vid') HAVING MIN(passed)=1"):
            if (v["f"], v["t"]) in k:
                k[(v["f"], v["t"])]["verdict"] = "PASSED"
        return list(k.values())

    def recent_edge(self, family, tf, params, days: int = 120) -> dict:
        end = pd.Timestamp.now(tz="UTC").floor("D")
        try:
            r = self.bt.run(family, params, tf, (end - pd.Timedelta(days=days)).strftime("%Y-%m-%d"),
                            end.strftime("%Y-%m-%d"), split="recent", save_trades=False)
            m = r["metrics"]
            return {x: m.get(x) for x in ("trades", "net_profit", "profit_factor", "expectancy_r")}
        except Exception as e:  # noqa: BLE001
            return {"error": f"{type(e).__name__}"}

    # ---------------- 3. setups now
    def setups(self, knowledge: list) -> list:
        out = []
        best = {(e["family"], e["tf"]): e for e in knowledge}
        for tf in TFS:
            bars = self.store.read(tf, pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=200 if tf == "H1" else 60))
            if len(bars) < 300:
                continue
            for fam in library.FAMILIES:
                e = best.get((fam, tf), {})
                p = {**library.DEFAULTS[fam], **(e.get("params") or {})}
                try:
                    orders = library.generate(bars.tail(1500).reset_index(drop=True), fam, p, tf)
                except Exception:  # noqa: BLE001
                    continue
                last_close = bars.time.iat[-1] + pd.Timedelta(minutes={"H1": 60, "M15": 15}[tf])
                for o in orders:
                    if o.time == last_close:
                        out.append({"family": fam, "tf": tf, "direction": "BUY" if o.direction == 1 else "SELL",
                                    "entry": round(float(bars.close.iat[-1]), 2), "stop": round(o.stop, 2),
                                    "target": round(o.target, 2), "valid_until_utc": str(o.expire),
                                    "status": "ACTIVE" if o.expire is None or o.expire > pd.Timestamp.now(tz="UTC")
                                    else "EXPIRED (market moved on / closed)",
                                    "verdict": e.get("verdict", "not validated yet"),
                                    "oos_pf": (e.get("oos") or {}).get("profit_factor"),
                                    "source": library.SOURCES3.get(fam, ("own library / video research",))[0]})
        return out

    # ---------------- report
    def analyze(self, recent: bool = True) -> dict:
        reg = self.regime()
        know = self.knowledge()
        fit = []
        for e in know:
            score, why = 0.0, []
            for split, w in (("validation", 1.0), ("oos", 1.5)):
                er = (e.get(split) or {}).get("expectancy_r")
                if er is not None:
                    score += w * er
            rg = e.get("regimes") or {}
            vol = (rg.get("vol") or {}).get(reg.get("volatility", ""), {})
            if vol.get("expectancy_r") is not None:
                score += vol["expectancy_r"]
                why.append(f"{reg.get('volatility')} volatility R {vol['expectancy_r']}")
            e["regime_fit_score"] = round(score, 3)
            e["regime_note"] = "; ".join(why)
            fit.append(e)
        fit.sort(key=lambda e: e["regime_fit_score"], reverse=True)
        if recent:
            for e in fit[:5]:
                e["recent_120d"] = self.recent_edge(e["family"], e["tf"], e.get("params") or {})
        sets = self.setups(know)
        from agents import playbook
        try:
            pb = playbook.run(self.store, pd.Timestamp.now(tz="UTC"),
                              playbook.level_stats(self.store, self.s.root / "knowledge" / "level_stats.json"))
        except Exception as e:  # noqa: BLE001 - the strategy part of the report must still be written
            pb = {"error": f"{type(e).__name__}: {e}"}
        res = {"regime": reg, "top_fit": fit[:10], "setups": sets, "knowledge_size": len(know), "playbook": pb}
        self._write(res)
        self.db.log(self.name, f"analysis: regime {reg.get('h4_trend')}/{reg.get('volatility')}, {len(sets)} setups")
        return res

    def _playbook_md(self, pb: dict) -> list:
        L = ["", "## Trader playbook (top-down, the way YouTube / live analysts do it)", ""]
        if "error" in pb:
            return L + [f"playbook unavailable: {pb['error']}"]
        c = pb["1_context"]
        L += [f"**1. Context** - D1: {c['d1'].get('structure')}, {c['d1'].get('bos')}; H4: {c['h4'].get('structure')}, "
              f"{c['h4'].get('bos')}; D1 EMA50/200 trend {c['d1_ema_trend']} -> **bias {c['bias']}**",
              f"**2. Drivers** - {pb['2_drivers']}", "", "**3-4. Levels, liquidity, FVG (merged into confluence zones)**",
              "", "| Side | Zone | Confluence | What is there |", "|---|---|---|---|"]
        for side, zs in (("above", pb["3_4_zones_above"]), ("below", pb["3_4_zones_below"])):
            L += [f"| {side} | {z['lo']}-{z['hi']} | {z['confluence']} | {'; '.join(z['kinds'])} |" for z in zs]
        m = pb["5_momentum"]
        L += ["", f"**5. Momentum** - RSI H1 {m['rsi_h1']}, H4 {m['rsi_h4']}, H1 divergence: "
              f"{m['h1_rsi_divergence_last_6_bars']}", f"**6. Price** {pb['price']}, ATR H1 {pb['atr_h1']}, "
              f"ATR D1 {pb['atr_d1']}", "", "**7. Scenarios**", "",
              "| Plan | Condition | Entry | SL | TP1 | TP2 | RR TP1 | Invalidation |", "|---|---|---|---|---|---|---|---|"]
        L += [f"| {p['plan']} | {p['when']} | {p['entry']} | {p['sl']} | {p['tp1']} | {p['tp2']} | {p['rr_tp1']} | "
              f"{p['invalidation']} |" for p in pb["7_plans"]]
        h = pb["history"]
        L += ["", f"**Verdict:** {pb['verdict']}", "", f"**History check of these level types ({h['period']}):** "
              f"PDH taken next day {h['pdh_taken_pct']} % (uptrend {h['pdh_taken_pct_uptrend']} %), PDL taken "
              f"{h['pdl_taken_pct']} % (downtrend {h['pdl_taken_pct_downtrend']} %); when PDH is taken the day CLOSES "
              f"above it only {h['close_beyond_pdh_when_taken_pct']} % (PDL {h['close_beyond_pdl_when_taken_pct']} %) "
              f"- about half of all PDH/PDL breaks fail, so wait for the candle CLOSE; unfilled H1 FVG filled within 24 h {h['h1_fvg_filled_24h_pct']} %; "
              f"H4 swing high taken within 30 bars {h['h4_swing_high_taken_30bars_pct']} %, swing low "
              f"{h['h4_swing_low_taken_30bars_pct']} %."]
        return L

    def _write(self, res: dict) -> str:
        reg, ts = res["regime"], datetime.now(timezone.utc)
        L = [f"# Market analysis {ts:%Y-%m-%d %H:%M} UTC (research only - not a trade instruction)", "",
             "## Market now", "", *(f"- {k}: {v}" for k, v in reg.items()), "",
             f"## Strategies that fit this regime best (of {res['knowledge_size']} tested)", "",
             "| Family | TF | Verdict | Val R | OOS R | Regime note | Last 120 d |", "|---|---|---|---|---|---|---|"]
        for e in res["top_fit"]:
            L.append(f"| {e['family']} | {e['tf']} | {e.get('verdict', 'not validated')} | "
                     f"{(e.get('validation') or {}).get('expectancy_r')} | {(e.get('oos') or {}).get('expectancy_r')} | "
                     f"{e['regime_note']} | {e.get('recent_120d', '-')} |")
        L += self._playbook_md(res.get("playbook") or {})
        L += ["", "## Setups on the last closed bar", ""]
        if res["setups"]:
            L += ["| Family | TF | Side | Entry | SL | Target | Valid until (UTC) | Status | 12-y verdict | OOS PF |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
            L += [f"| {x['family']} | {x['tf']} | {x['direction']} | {x['entry']} | {x['stop']} | {x['target']} | "
                  f"{x['valid_until_utc']} | {x['status']} | {x['verdict']} | {x['oos_pf']} |" for x in res["setups"]]
            act = [x["direction"] for x in res["setups"] if x["status"] == "ACTIVE"]
            b, s_ = act.count("BUY"), act.count("SELL")
            res["consensus"] = "NONE ACTIVE" if not act else "BUY bias" if b >= 2 * max(s_, 1) and b > s_ else                 "SELL bias" if s_ >= 2 * max(b, 1) and s_ > b else "MIXED / conflicting -> stand aside"
            L += ["", f"Active-signal consensus: {b} BUY / {s_} SELL -> {res['consensus']}"]
            L += ["", "Sources: " + "; ".join(sorted({f"{x['family']} = {x['source']}" for x in res["setups"]}))]
            L += ["", "A setup from a FAILED or not-validated family is information, not an edge: none has passed "
                  "the 12-year validation yet."]
        else:
            L.append("NO TRADE - no family signalled on the last closed bar.")
        path = self.s.path("reports") / "daily" / f"analysis_{ts:%Y%m%d_%H%M}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(L), encoding="utf-8")
        self.db.insert("reports", kind="analysis", path=str(path),
                       summary=f"{reg.get('h4_trend')} / {reg.get('volatility')} vol, {len(res['setups'])} setups",
                       added_utc=now())
        res["path"] = str(path)
        return str(path)
