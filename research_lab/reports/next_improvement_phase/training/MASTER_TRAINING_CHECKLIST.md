# Master training checklist (nothing may be missed; 2026-12-09)

Status codes:
- **DONE**: tested here.
- **ANSWERED-OLD**: tested with 12-year evidence in the old project (read-only).
- **TODO**: still to do.

Rules for every item:
- train 2014–21 only;
- validation, OOS and forward for checking;
- 2004–2013 as the never-seen final test;
- the 12-year pass rule;
- the random benchmark.

| # | Skill / training | Status | Evidence / next step |
|---|---|---|---|
| A | Market structure, MTF H4 → H1 → M15 → M5 | DONE (in the agent analysis; cached for all 24,902 cycles) | used as T1 features |
| B | Liquidity / SMC (sweeps, BOS/CHoCH, OB, FVG, premium/discount, equal levels) | DONE + ANSWERED-OLD | T2 attempt 1 failed; old project 6s/7x/8e: no liquidity filter works; S3 already embeds the sweep |
| C | Sessions / kill zones | ANSWERED-OLD | C_ORB, open breakout and asian window studies; session goes into T1 as a feature |
| D1 | News: CPI | ANSWERED-OLD (7w) | not a material cause of losses |
| D2 | News: NFP / FOMC | DONE 2026-12-09 (final_checks; regime_lab fields were empty) | entries within ±2 h: small samples, sign flips across splits; keep the existing news gate |
| D3 | Macro: DXY, real yields, COT | ANSWERED-OLD (COT 8k) / partly | DXY and yields become T1 features (in the cache) |
| E | Regime / volatility | DONE (E5a/E5b, regime study) | weak labels; used as T1 features; E5b needs the 2004–13 test |
| F | Wyckoff / volume / order flow | ANSWERED-OLD (8j) | true order flow is impossible (no real volume) |
| G | Candle and chart patterns, price action | ANSWERED-OLD (6q, 6d S5/S6) | no gain |
| H | Scalping (M5/M1 trigger, small SL) | DONE (T2 attempt 1) + ANSWERED-OLD (6z, 7b–7e, 7x) | no gross edge; closed. Never NO-ADX / NO-H4 |
| I1 | Entry precision (pin-point, limit, FVG CE) | DONE + ANSWERED-OLD (8e) | adverse selection; market entry stays |
| I2 | Exits (BE, trailing, fixed TP, time stop, daily target, EOD) | DONE (T5) + ANSWERED-OLD (6f, 6g, 7a, 7u, 7v) | keep each trade's own plan |
| I3 | Multi-position / concurrency / flip / hedge | DONE (multi_position + final_checks heat cap) | heat 5 % (train) cuts E6 MAX3 DD 79.7 % → 47.8 % on lab trades; E7 agent replay running |
| J | Trade filter (meta-model) | ANSWERED-OLD (production regime_lab: meta-label adds nothing, all abs(coef) < 0.1) | stable features: cost/stop, H1 EMA50 extension, volatility, ADX, regime, session |
| K1 | Strategy lifecycle (quarantine / revalidation) | DONE (E2q) | works, fails closed |
| K2 | Account DD guard and recovery | DONE (E3a/E3b, recovery research) | keep the latch; resume variant C only as a candidate |
| K3 | Risk sizing | DONE (E4a/E4b) | 1 % at $500 is impossible with H4 stops |
| L | Self-review loop (walk-forward retrain, promote, rollback) | DONE 2026-12-09 (self_review_loop/) | naive monthly re-pick: DD 86 % vs static E6 32 % → rejected; slow champion/challenger design for forward only |
| M | Never-seen test 2004–2013 | DONE 2026-12-09 (lab trades, 7 min) | E6_3 holds (t 3.18, 8/10 yrs, ONE $1,221.60 DD 27.3 %); ALL20 weak (DD 78 %); see never_seen_2004_2013/NEVER_SEEN_REPORT.md |
| N | Final: one full agent replay of the validated combination | RUNNING (E7 = E6 + MAX3 + heat 5 %, pre-registered) | pass = benchmark p < 0.05 and DD ≤ 35 %; shadow forward from 2026-12-10, review 2027-03-10 |
