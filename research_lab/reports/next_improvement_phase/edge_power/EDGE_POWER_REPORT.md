# EDGE POWER + LTF EXIT — report (2026-12-09, research copy NEXT; production unchanged)

Pre-registrations: edge_power/PREREGISTRATION.md (sha256 d6c8e55a...), ltf_exit/PREREGISTRATION.md (4e013331...).
Engine re-simulation of 11,714 lab trades in both directions: 99.6 % sign agreement with the lab, mean R 0.157 vs
0.162. Two bugs found during the run and fixed before any result was used: a pandas `.eq` name clash and an entry
time in microseconds vs exit in nanoseconds (first run took 1 trade; discarded).

## 1. Is the E6 edge real? — YES at signal level, NO at account level under production rules
| Test | E6_3 result |
|---|---|
| Sum of R vs 1,000 random-direction runs (account-free), 2004-13 | 214 R, p 0.009 |
| same, 2014-26 | 858 R, p 0.001 |
| same, FULL 2004-26 | 1,072 R, p 0.001 |
| $10k @1 % production rules, ONE, no quarantine, FULL | +$3,351, 399 trades, DD 15.1 % -> HARD LATCH in 2004-13, p 0.087 |

The direction signal beats random clearly. The account fails because the drawdown path crosses the 15 % latch.
The latch is never weakened, so E6 as it is cannot be the production strategy.

## 2. Pre-registered ex-ante tests (8): NONE PASS
| Universe | Config | p FULL | p Holm | Net P1 | Net P2 | Latch | PASS |
|---|---|---|---|---|---|---|---|
| E6_3 | ONE NONE | 0.087 | 0.61 | 3,351 | 2,821 | yes | no |
| E6_3 | ONE STREAK8 | 0.705 | 1.00 | -1,022 | 544 | yes | no |
| E6_3 | SPLIT3 NONE | 0.062 | 0.50 | 3,092 | 886 | yes | no |
| E6_3 | SPLIT3 STREAK8 | 0.731 | 1.00 | -294 | 4,633 | no | no |
| TRAIN_SEL | ONE NONE | 0.149 | 0.89 | 3,409 | 16,604 | yes | no |
| TRAIN_SEL | ONE STREAK8 | 0.522 | 1.00 | 378 | 14,520 | yes | no |
| TRAIN_SEL | SPLIT3 NONE | 0.148 | 0.89 | 4,458 | 1,128 | yes | no |
| TRAIN_SEL | SPLIT3 STREAK8 | 0.670 | 1.00 | 160 | 6,394 | no | no |
TRAIN_SEL (train-only rule) = atr_breakout, bos_choch, ema_pullback, ema_stack_pullback, trend_rider (all H4).
STREAK8 mostly stops strategies early by luck (E6 ONE: 76 trades in 22 years).

## 3. ROBUST4 — EXPLORATORY (selection bias: picked after seeing 2004-13; cannot pass)
ema_stack_pullback, simple_momentum, bos_choch, ichimoku (H4), $10k @1 %, production rules, never latched:
| Config | Net FULL | Trades | Max DD | Years + | p |
|---|---|---|---|---|---|
| ONE NONE | +20,097 | 1,061 | 14.9 % | 17/23 | 0.001 |
| SPLIT3 NONE | +18,426 | 2,761 | 12.0 % | 20/23 | 0.001 |
| ONE STREAK8 | +11,039 | 479 | 9.9 % | 10/15 | 0.005 |
Per period (fresh $10k each): ONE NONE P1 +$8,590 (p 0.013), P2 +$5,341 (p 0.034); SPLIT3 NONE P1 +$5,501 (p 0.001),
P2 +$5,814 (p 0.003). Exceptions: ONE STREAK8 P2 -$127 (p 0.37); SPLIT3 STREAK8 P1 p 0.057.
ONE NONE is 0.1 % away from the latch (DD 14.9 %) — no safety margin.

Year table (ROBUST4, ONE, NONE, $10,000, production rules; trades counted in their exit year, so Available is about the End Balance):
| Year | Start Balance | P/L | Return | End Balance | Trades | Win % | Max DD |
|---|---|---|---|---|---|---|---|
| 2004 | 10,000.00 | 424.91 | 4.2 % | 10,424.91 | 25 | 48.0 | 4.0 % |
| 2005 | 10,424.91 | -123.71 | -1.2 % | 10,301.20 | 51 | 39.2 | 9.3 % |
| 2006 | 10,301.20 | 1,124.09 | 10.9 % | 11,425.29 | 42 | 50.0 | 8.6 % |
| 2007 | 11,425.29 | 2,287.19 | 20.0 % | 13,712.48 | 43 | 51.2 | 3.0 % |
| 2008 | 13,712.48 | 1,866.80 | 13.6 % | 15,579.28 | 48 | 41.7 | 4.0 % |
| 2009 | 15,579.28 | 629.49 | 4.0 % | 16,208.77 | 47 | 38.3 | 4.7 % |
| 2010 | 16,208.77 | -312.65 | -1.9 % | 15,896.13 | 49 | 36.7 | 8.7 % |
| 2011 | 15,896.13 | 2,682.26 | 16.9 % | 18,578.38 | 45 | 48.9 | 7.3 % |
| 2012 | 18,578.38 | -1,254.07 | -6.8 % | 17,324.32 | 46 | 30.4 | 13.0 % |
| 2013 | 17,324.32 | 1,265.57 | 7.3 % | 18,589.89 | 47 | 42.6 | 5.6 % |
| 2014 | 18,589.89 | -1,482.30 | -8.0 % | 17,107.59 | 53 | 34.0 | 10.8 % |
| 2015 | 17,107.59 | 387.52 | 2.3 % | 17,495.10 | 47 | 38.3 | 6.5 % |
| 2016 | 17,495.10 | 1,482.86 | 8.5 % | 18,977.96 | 45 | 42.2 | 5.9 % |
| 2017 | 18,977.96 | 2,249.90 | 11.9 % | 21,227.86 | 48 | 50.0 | 3.4 % |
| 2018 | 21,227.86 | 106.51 | 0.5 % | 21,334.37 | 47 | 42.6 | 7.5 % |
| 2019 | 21,334.37 | -1,758.81 | -8.2 % | 19,575.56 | 49 | 30.6 | 12.0 % |
| 2020 | 19,575.56 | 199.38 | 1.0 % | 19,774.94 | 46 | 34.8 | 7.2 % |
| 2021 | 19,774.94 | 1,045.26 | 5.3 % | 20,820.20 | 47 | 40.4 | 6.0 % |
| 2022 | 20,820.20 | 1,900.06 | 9.1 % | 22,720.26 | 57 | 42.1 | 6.5 % |
| 2023 | 22,720.26 | 2,305.98 | 10.1 % | 25,026.24 | 49 | 44.9 | 9.8 % |
| 2024 | 25,026.24 | 732.48 | 2.9 % | 25,758.72 | 45 | 40.0 | 6.6 % |
| 2025 | 25,758.72 | 4,590.62 | 17.8 % | 30,349.33 | 40 | 50.0 | 6.6 % |
| 2026 | 30,349.33 | -251.99 | -0.8 % | 30,097.35 | 45 | 35.6 | 9.6 % |
Price P/L with base costs; swap not included (both actual and benchmark). Not proof of profitability.

## 4. LTF adverse-structure exit (operator's M1 idea) — REJECTED
| Variant | Trades exited | Exited that were winners | R saved on losers | R lost on winners | Total R (lab 1,110) | p Holm |
|---|---|---|---|---|---|---|
| X_M1 (60 bars) | 95.4 % | 33.8 % | +2,913 | -4,076 | -53 | 1.0 |
| X_M5 (24 bars) | 92.2 % | 32.2 % | +2,700 | -3,781 | 28 | 1.0 |
| X_M15 (16 bars) | 87.1 % | 30.1 % | +2,407 | -3,322 | 195 | 1.0 |
Worse in every period. Almost every H4 trade, winners included, shows a "wrong direction" break on M1 while in loss.

## Correction (2026-12-09, after the run)
SPLIT3 keeps total open risk <= 1 % but opens up to 3 positions; production has max_open_positions = 1, so SPLIT3
WOULD loosen a production limit. SPLIT3 is research information only and is not proposed. ONE complies with every
production rule.

## Conclusions
1. The E6 direction signal is real; the problem is the drawdown path vs the 15 % latch, not accuracy.
2. Lower-timeframe early exits destroy the edge (third independent confirmation after T5 and exit_rules).
3. ROBUST4 is the strongest configuration seen so far, but it was selected with the data that evaluates it.
   The only honest next test is FORWARD: run ROBUST4 (ONE) under every production rule as a third virtual scenario in the shadow forward,
   pre-registered, next to E6. No production change; quarantine rule unchanged in production.
