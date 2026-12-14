"""Performance metrics from a trade table (columns entry_utc, exit_utc, pnl_usd, r). All results include costs
because the engine applies them per trade."""

import numpy as np
import pandas as pd


def _streak(x: np.ndarray, val: bool) -> int:
    best = cur = 0
    for v in x:
        cur = cur + 1 if v == val else 0
        best = max(best, cur)
    return best


def summary(tr: pd.DataFrame, start_balance: float = 500.0) -> dict:
    if tr is None or tr.empty:
        return {"trades": 0}
    tr = tr.sort_values("exit_utc")
    p = tr.pnl_usd.to_numpy()
    eq = start_balance + np.cumsum(p)
    peak = np.maximum.accumulate(np.concatenate([[start_balance], eq]))[1:]
    dd = (peak - eq) / np.where(peak > 0, peak, np.nan)
    wins, losses = p[p > 0], p[p <= 0]
    gp, gl = wins.sum(), -losses.sum()
    monthly = tr.groupby(tr.exit_utc.dt.strftime("%Y-%m")).pnl_usd.sum()
    yearly = tr.groupby(tr.exit_utc.dt.year).pnl_usd.sum()
    daily = tr.groupby(tr.exit_utc.dt.floor("D")).pnl_usd.sum()
    ret = daily / start_balance
    years = max((tr.exit_utc.max() - tr.entry_utc.min()).days / 365.25, 1e-9)
    max_dd_usd = float(np.max(np.maximum.accumulate(np.concatenate([[start_balance], eq])) -
                              np.concatenate([[start_balance], eq])))
    r = tr.r.replace([np.inf, -np.inf], np.nan).dropna().to_numpy()
    return {
        "trades": int(len(p)), "net_profit": round(float(p.sum()), 2), "gross_profit": round(float(gp), 2),
        "gross_loss": round(float(gl), 2), "profit_factor": round(float(gp / gl), 3) if gl > 0 else None,
        "win_rate": round(100 * len(wins) / len(p), 2),
        "max_dd_pct": round(float(np.nanmax(dd) * 100), 2) if len(dd) else 0.0, "max_dd_usd": round(max_dd_usd, 2),
        "avg_dd_pct": round(float(np.nanmean(dd[dd > 0]) * 100), 2) if (dd > 0).any() else 0.0,
        "expectancy_usd": round(float(p.mean()), 3), "expectancy_r": round(float(r.mean()), 4) if len(r) else None,
        "avg_win": round(float(wins.mean()), 2) if len(wins) else 0.0,
        "avg_loss": round(float(losses.mean()), 2) if len(losses) else 0.0,
        "risk_reward": round(float(wins.mean() / -losses.mean()), 3) if len(wins) and len(losses) and losses.mean() < 0
        else None,
        "sharpe": round(float(ret.mean() / ret.std() * np.sqrt(252)), 3) if len(ret) > 1 and ret.std() > 0 else None,
        "sortino": round(float(ret.mean() / ret[ret < 0].std() * np.sqrt(252)), 3)
        if (ret < 0).sum() > 1 and ret[ret < 0].std() > 0 else None,
        "recovery_factor": round(float(p.sum() / max_dd_usd), 3) if max_dd_usd > 0 else None,
        "max_consec_wins": _streak(p > 0, True), "max_consec_losses": _streak(p > 0, False),
        "trades_per_year": round(len(p) / years, 1),
        "positive_months_pct": round(100 * float((monthly > 0).mean()), 1),
        "monthly": {k: round(float(v), 2) for k, v in monthly.items()},
        "yearly": {int(k): round(float(v), 2) for k, v in yearly.items()},
    }


def yearly_table(tr: pd.DataFrame, start_balance: float = 500.0) -> list:
    """Operator report format: Year | Start Balance | P/L | Return | End Balance | Available | Trades | Win % | Max DD."""
    rows, bal, peak = [], start_balance, start_balance
    for y, g in tr.sort_values("exit_utc").groupby(tr.exit_utc.dt.year):
        start, dd = bal, 0.0
        for v in g.pnl_usd:
            bal += v
            peak = max(peak, bal)
            dd = max(dd, (peak - bal) / peak * 100 if peak > 0 else 100.0)
        rows.append({"year": int(y), "start": round(start, 2), "pnl": round(bal - start, 2),
                     "return_pct": round(100 * (bal - start) / start, 1) if start > 0 else None, "end": round(bal, 2),
                     "trades": int(len(g)), "win_pct": round(100 * float((g.pnl_usd > 0).mean()), 1),
                     "max_dd_pct": round(dd, 1)})
    return rows
