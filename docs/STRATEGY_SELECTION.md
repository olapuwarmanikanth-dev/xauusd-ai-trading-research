# Strategy selection — what was tried, what was rejected, what was chosen and why

All money figures come from the account simulation: $10,000 start, 1% risk per trade, one position at a time,
production daily/weekly limits, 15% drawdown hard latch, spread + commission + slippage + swap + execution delay.
Periods: **D** (discovery) 2004–2014, **V** (validation) 2015–2019, **O** (out-of-sample) 2020–2026.
2026 is a partial year.

## 1. The funnel

| Stage | Candidates | Survivors | Notes |
|---|---|---|---|
| Strategy library | 88 families (trend, breakout, mean reversion, SMC/FVG, Wyckoff, liquidity sweeps, sessions, candle patterns, indicators) | — | `research_lab/strategies/library*.py` |
| Grand sweep | 88 × 7 TFs (M1, M5, M15, M30, H1, H4, D1) = 616 | 17 positive in D, V and O (all H4) | M1: 0/88 profitable after costs |
| Gate (pre-registered) | Stage A n ≥ 100, PF > 1.15, t ≥ 2.5; B/C PF > 1.10; Holm correction | a handful of H4/D1 near-misses | none passed every gate cleanly |
| Pairwise combos | 51,116 ordered pairs (A taken only if B is in a same-direction position) | 173 passed the pre-registered rule | |
| Account simulation | top combos + near-miss singles | 4 finalists | year-by-year tables below |
| DEMO forward test | 1 | **sr_break_retest + ESP H4** | running on the MT5 DEMO account |
| PAPER shadow forward test | 4 finalists | from 2026-12-14 | log only, exact study rules, `production/agents/shadow_forward.py`; no verdict before 30 closed trades each |

## 2. Finalists (account simulation, 2004–2026*)

| Candidate | Net P/L | Max DD | 15% latch | Comment |
|---|---|---|---|---|
| **sr_break_retest \| ema_stack_pullback H4** | **+$10,355** | **11.5%** | never hit | 5/23 losing years, every year 2020–2026 positive |
| ema_stack_pullback \| force_index H4 | +$11,162 | 14.3% | not hit, but close | more profit and a deeper drawdown |
| atr_breakout H4 (single) | +$9,883 | 13.0% | not hit | 8 losing years, including 2021, 2022 and 2024 |
| macd_cross H4 (single) | +$8,328 | 14.3% | not hit | similar profile |

### Chosen strategy, year by year

| Year | Start Balance | P/L | Return | End Balance | Available | Trades | Win % | Max DD |
|---|---|---|---|---|---|---|---|---|
| 2004 | 10,000.00 | +426.24 | +4.26% | 10,426.24 | 10,426.24 | 8 | 62.5 | 1.26% |
| 2005 | 10,426.24 | +149.21 | +1.43% | 10,575.46 | 10,575.46 | 19 | 42.1 | 6.95% |
| 2006 | 10,575.46 | +818.07 | +7.74% | 11,393.52 | 11,393.52 | 26 | 46.2 | 4.82% |
| 2007 | 11,393.52 | −245.70 | −2.16% | 11,147.82 | 11,147.82 | 24 | 33.3 | 8.05% |
| 2008 | 11,147.82 | −103.16 | −0.93% | 11,044.66 | 11,044.66 | 17 | 35.3 | 5.49% |
| 2009 | 11,044.66 | +873.62 | +7.91% | 11,918.27 | 11,918.27 | 19 | 52.6 | 5.54% |
| 2010 | 11,918.27 | −746.58 | −6.26% | 11,171.69 | 11,171.69 | 24 | 25.0 | 7.73% |
| 2011 | 11,171.69 | +538.58 | +4.82% | 11,710.27 | 11,710.27 | 15 | 53.3 | 5.54% |
| 2012 | 11,710.27 | −776.04 | −6.63% | 10,934.23 | 10,934.23 | 21 | 23.8 | 10.08% |
| 2013 | 10,934.23 | +304.56 | +2.79% | 11,238.79 | 11,238.79 | 14 | 42.9 | 11.47% |
| 2014 | 11,238.79 | +76.21 | +0.68% | 11,315.00 | 11,315.00 | 19 | 36.8 | 7.59% |
| 2015 | 11,315.00 | +1,331.21 | +11.77% | 12,646.21 | 12,646.21 | 24 | 50.0 | 4.98% |
| 2016 | 12,646.21 | +311.67 | +2.46% | 12,957.88 | 12,957.88 | 19 | 42.1 | 5.63% |
| 2017 | 12,957.88 | +832.73 | +6.43% | 13,790.61 | 13,790.61 | 21 | 47.6 | 3.00% |
| 2018 | 13,790.61 | +295.38 | +2.14% | 14,085.99 | 14,085.99 | 26 | 38.5 | 8.08% |
| 2019 | 14,085.99 | −870.15 | −6.18% | 13,215.84 | 13,215.84 | 21 | 23.8 | 9.10% |
| 2020 | 13,215.84 | +394.88 | +2.99% | 13,610.72 | 13,610.72 | 15 | 46.7 | 8.62% |
| 2021 | 13,610.72 | +811.37 | +5.96% | 14,422.09 | 14,422.09 | 20 | 50.0 | 5.01% |
| 2022 | 14,422.09 | +1,010.04 | +7.00% | 15,432.13 | 15,432.13 | 25 | 44.0 | 3.96% |
| 2023 | 15,432.13 | +738.64 | +4.79% | 16,170.77 | 16,170.77 | 24 | 41.7 | 4.88% |
| 2024 | 16,170.77 | +1,621.48 | +10.03% | 17,792.25 | 17,792.25 | 17 | 52.9 | 2.96% |
| 2025 | 17,792.25 | +1,337.74 | +7.52% | 19,129.99 | 19,129.99 | 14 | 57.1 | 1.97% |
| 2026* | 19,129.99 | +1,225.16 | +6.40% | 20,355.15 | 20,355.15 | 16 | 50.0 | 2.58% |

\* partial year. Source: `research_lab/reports/next_improvement_phase/combos/yearly_combo_sr_break_retest__ema_stack_pullback_H4.csv`.

## 3. Why this one

1. **Lowest drawdown of the finalists (11.5%).** It leaves the most room under the 15% hard latch. For a capital-protection
   system that matters more than the highest net profit.
2. **Out-of-sample stability.** It was positive in every out-of-sample year (2020–2026). The higher-profit
   ESP|force_index combo came within 0.7 points of the latch.
3. **Makes trading sense.** A support/resistance break-and-retest entry is taken only while an independent trend
   pullback system (ESP: EMA-stack pullback) already holds a position in the same direction. That is a trend filter
   with a clear rationale, not a curve-fitted parameter.
4. **Low trade frequency.** It averages about 20 trades a year on H4, so costs and slippage have little effect.
5. **Engineering parity.** The live decision engine's combo confirmation agrees with the backtest on **99.5%** of
   874 historical signals. The 4 extra live confirms come from a deliberately looser "any open ESP trade" check.

## 4. What it does NOT prove (weaknesses, stated up front)

* **Post-hoc selection.** The pre-registration says plainly that the best of ~51k combos is a post-hoc pick and
  not for production use. That is why it runs only on a **DEMO** account as a forward test. Its forward record is the
  real evidence, and that record is still short.
* It had 5 losing years, including a −6.6% year (2012), and intra-year drawdowns of 10–11.5% in 2012–2013.
* It depends on gold's long trending regime. A long range-bound regime could hurt both legs at the same time.
* All results come from one broker's historical data. Spread and swap assumptions are conservative estimates.

## 5. What was rejected, and why (with numbers)

| Idea | Result | Reason rejected |
|---|---|---|
| All M1 strategies | 0/88 profitable; worst fvg_retest M1 −395,708 R | costs dominate at M1 |
| ema_stack_pullback H4 alone (the previous DEMO strategy) | −$460 net; **hit the 15% latch in April 2020** | the latch made the account stop trading; replaced by the filtered combo |
| ESP \| force_index H4 | +$11,162, DD 14.3% | too close to the latch |
| atr_breakout H4, macd_cross H4 | +$9,883 / +$8,328, DD 13–14% | weaker in out-of-sample years; more losing years |
| donchian_breakout D1 | +$2,895 | too little edge for the risk |
| Personal "daily open ±$10" rule (day-end close) | worst/best intrabar bound **+$278 / +$2,942** over 22 years | edge indistinguishable from zero |
| … same with TP $10 / TP $20 | −$3,592…−$433 / −$2,764…+$522 | negative |
| … with a daily +$20 stop-target | −$1,611 | negative |
| … session opens (Asia/London/NY) | combined −$3,733…−$81 | negative |
| … NY session ±$5 | −$4,173…−$813 | negative |
| ADX-only filters, news-sentiment overlay, attribution-based tweaks, recovery legs | see `TESTED_IDEAS.md` | no validated improvement, or a safety rule forbids them (no martingale or averaging) |

The complete list of 75 tested ideas, with verdicts, is in `research_lab/knowledge/TESTED_IDEAS.md`.
