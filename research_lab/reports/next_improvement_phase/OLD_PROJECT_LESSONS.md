# Lessons from the old project (MyLwcProject): read-only review, 2026-12-09

**Source:** `docs/RESUME_V7.md` (1,285 lines, read from the first step 6c to the latest 2026-12-07 entry) and
`data/research/*/REPORT.md`. Nothing in the old project was run or changed.

## How the old project was built (step by step)

| Phase | What happened | Lesson for us |
|---|---|---|
| v6–v7 (10-16) | Full PDF analysis engine: MTF, SMC, Wyckoff, confluence A+/A, RiskEngine, MT5 DEMO bridge, trade filter, news/DXY providers | - |
| 6c (10-17) | **Full production analysis (A/A+ confluence) gave 0 trades in 12 months.** Causes: 4-timeframe alignment (1.5 %), $5 cap (median stop $11.8), regime defect (H1 never TREND) | Over-strict confluence means no trades. The "full analysis" alone did not create an edge |
| 6d | 9 rule-based setups × 12 stops × 5 targets. Survivors: **S3** (SMC BOS + FVG pullback in the H1 trend, structural stop, no TP, flat at 20:45) and S4 | Tight stops (≤ 0.75 ATR, $3–5) lose almost everywhere; a fixed 2R TP turns most setups negative |
| 6e–6m | Account sims and exit tests (daily target, trailing, BE, fixed TP) | **Every exit change was worse.** The edge lives in a few big trend days. 47/66 S3 stops were real invalidations (price ran ≥ 1R beyond the SL); only 11/66 looked like stop hunts |
| 6h | Loss analysis | **Most features flip sign between in-sample and out-of-sample (noise).** Stable losers: "normal" volatility, and entries 0.5–1.5 ATR beyond the H1 EMA50. The extension skip (F2) was adopted |
| 6n / 6q / 6s / 8l | 17 indicators, 8 price-action filters, 8 liquidity filters, 11 indicator filters | 0 helped in both periods. 79 % of S3 trades already start with a sweep |
| 6t–6u | M5 entry on the M15 setup (E2_M15STOP): +$722, DD 12 % on 2024–26 → M5 shadow | It was a post-hoc pick among 4 variants (see 7p) |
| 6z, 7b–7e, 7x, 8p | Scalping (A_PULLBACK, B_SWEEP, C_ORB, $5 TP, no TP, sweep reclaim) | **No gross edge** (PF 0.91–1.12 even at zero cost); ~$0.50 cost per trade kills it. Scalp-A 2015–23 −$568 |
| **7p** | **S3 and M5 on never-seen 2015–2023 data** | **S3 PF 0.92 (−$90), M5 PF 0.90 (−$174).** The edge is REGIME-DEPENDENT: it exists only in 2024–26. Old median stop $4.6 vs $13 now, so costs weigh more in the old years |
| 7q | D1 regime gates (ATR, ADX, efficiency ratio) | None rescues the old years; they also cut 2024–26 profit |
| 7r | Long-only / short-only / **COST20** (stop ≥ 20 × spread) | All fail the 12-year rule. COST20 is the only logical gain (halves DD, positive under stress) |
| 7u / 7v | Breakeven (18 variants) and time stop (18 variants), 12-year | 0/18 and 0/18. "Exit-rule ideas exhausted" |
| 7w | CPI impact (140 BLS dates) | CPI is not a material cause of losses; a CPI guard helps 2015–23 but hurts 2024–26 |
| 7o, 12-04/05 | Institutional CTA trend, YouTube AOX / CRT / Logicwicks / MSNR, the operator's open-breakout | All rejected (CTA: one trade = the whole profit, stop $128) |
| 8m–8p, 12-07 | ADX ≥ 20 in production; NO-ADX / NO-H4 second bot → removed (too many SL hits) | ADX ≥ 20 cut DD 25–40 % in all three strategies |
| Operations | Internet drops (40–50 % of entry-hour rows stale in Nov), laptop crashes, battery, DST H4-grid bug, calendar timezone bug, MT5 IPC timeout | Before any DEMO: a VPS, data-freshness fail-closed, a DST-safe broker clock |

## What this means for the NEXT project

1. **Same pattern in both projects.** The old S3/M5 and our agent (E1/E2/E5/E6) both lose or are flat in the older
   years and make money in 2024–26. Neither project has proven an edge outside the recent high-volatility gold
   market.
2. **Untouched data exists here.** The NEXT copy has M1–D1 data from **2004**, but every replay and lab study started
   in 2014. **2004–2013 is a never-seen period.** It is the decisive, free test for any filter or strategy (T1, E5b
   cells, E6 selection). Lab-engine backtests are fast (seconds), so no long wait.
3. **Adopt the old pre-registered 12-year pass rule** (7r) as an extra acceptance gate:
   - ≥ 8/12 years positive;
   - PF ≥ 1.15;
   - +$0.30 cost stress still positive;
   - the older period positive.
4. **T1 feature priorities**, from features that were stable in the old project:
   - cost-to-stop ratio (COST20);
   - extension from the H1 EMA50 (F2);
   - volatility state;
   - ADX ≥ 20.

   Require every feature to keep the same sign across splits. Most features flip, so treat the rest as noise.
5. **Drop from our plan** (already answered with 12-year evidence):
   - all exit modifications (T5: BE, trailing, TP, time stop);
   - scalping in all forms;
   - indicator, price-action and liquidity filters;
   - CPI guard;
   - YouTube strategies;
   - adding S3/M5 to the pool (they already fail 2015–23).
6. **Keep:**
   - **T1** (new: a context filter learned and validated walk-forward, plus the 2004–2013 test);
   - **NFP/FOMC** check (CPI is done);
   - the **self-review loop** design.
7. **Reusable assets (read-only copy only if needed):**
   - `spread_model_by_utc_hour.json`;
   - MT5 calendar history (4,463 USD events, UTC; use a per-file offset, never the server time);
   - BLS CPI dates;
   - the `broker_clock` EET_EU_DST rule;
   - watchdog / outbox / self-restart patterns, for the future runner.
