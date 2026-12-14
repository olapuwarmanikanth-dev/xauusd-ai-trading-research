# Human-trader skill gap report (2026-12-07)

**Rating key:**
- **BUILT+TESTED:** implemented with tests.
- **EDGE UNPROVEN:** implemented, but has no statistically proven profit.
- **GAP:** missing or partial.

| # | Skill a professional gold trader uses | Status | Evidence | Remaining gap |
|---|---|---|---|---|
| 1 | Read market condition (trend / range / choppy / volatility) | BUILT+TESTED | xr/regime.py, test_step7 | Router by regime fails OOS → regimes used as context and filters only |
| 2 | Higher-timeframe bias (D1 → H4 → H1 → M15) | BUILT+TESTED | decision_engine Q2 | none |
| 3 | Support/resistance, supply/demand zones | BUILT+TESTED | playbook zones, price_action sr_strength | EDGE UNPROVEN |
| 4 | Liquidity: sweeps, inducement, internal/external, premium/discount | BUILT+TESTED | xr/price_action.py | EDGE UNPROVEN |
| 5 | Candle and price-action reading (rejection, displacement, exhaustion, absorption) | BUILT+TESTED | xr/price_action.py | EDGE UNPROVEN |
| 6 | Market-structure shift / fake breakout | BUILT+TESTED | mss_*, failed_breakout_* | EDGE UNPROVEN |
| 7 | News awareness (FOMC, NFP, CPI, speeches) | GAP (partial) | context.py calendar, 60 min block | CPI / speeches need the operator CSV |
| 8 | Intermarket (DXY, yields, silver, COT) | BUILT+TESTED | knowledge/intermarket.json | Context only: no lead signal found |
| 9 | Position sizing from the stop (1 %) | BUILT+TESTED | xr/risk.py lots_for | none |
| 10 | Daily / weekly loss limits, drawdown stop, streak pause | BUILT+TESTED | xr/risk.py | none |
| 11 | Never average down, never widen a stop | BUILT+TESTED | risk max_positions 1, broker tighten-only | none |
| 12 | Trade management / exits | BUILT+TESTED | xr/exits.py | 2 rules accepted only; partial take-profit not validated |
| 13 | Resolving conflicting signals | BUILT+TESTED | C1-C10 | none |
| 14 | Discipline: no FOMO, no revenge, no overtrading | BUILT+TESTED | C9 rules | none |
| 15 | Knowing when NOT to trade | BUILT+TESTED | WAIT decisions with reasons, recorded | none |
| 16 | Journal, including missed trades | BUILT+TESTED | trade_journal opened/closed/missed/review | Needs real paper / demo months |
| 17 | Honest self-review / calibration | BUILT+TESTED | review() Brier score | Needs ≥ 50 closed trades |
| 18 | Detecting that a strategy stopped working | BUILT+TESTED | agents/health_agent.py | none |
| 19 | Backtesting without fooling yourself | BUILT+TESTED | Steps 1-4 (OOS lock, DSR, PBO, nested WF) | Nested WF results pending |
| 20 | Realistic execution (spread, slippage, swap, ticks) | BUILT+TESTED | Steps 3 and 5 | Ticks only for the last ~12 months |
| 21 | **Having a real, proven edge** | **GAP** | edge_proof: 0 proven | The core gap. More strategies, data and forward evidence needed |
| 22 | Experience across many market years | GAP (partial) | 2014-2026 history, COVID / 2022 cases | Forward months accumulate only with time |

**Honest summary:** the agent now has the process skills of a disciplined trader (risk, patience, journal, review, quarantine). It does not yet have the one thing that makes a trader profitable: a statistically proven edge. Paper and demo forward testing are how that is decided. Profit is not assumed.
