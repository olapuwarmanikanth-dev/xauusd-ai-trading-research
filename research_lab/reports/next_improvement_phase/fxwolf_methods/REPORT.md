# FX WOLF remaining methods - all REJECTED / INSUFFICIENT (2026-12-11)

Pre-registration sha256 e4b4c130... Same execution / cost model as velocity_box. H4/H1 + ADX bias mandatory.

| Variant | Trades | FULL PF | Total R | 2004-14 PF | 2015-19 PF | 2020-26 PF | Random p95 R | Stress PF | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| W2_EDGE box rejection, target opposite edge | 2111 | 0.723 | -360.7 | 0.639 | 0.755 | 0.803 | -315.5 | 0.513 | REJECTED |
| W2_2R box rejection, 2R | 2050 | 0.766 | -341.7 | 0.739 | 0.844 | 0.769 | -268.9 | 0.586 | REJECTED |
| W3_E20 dynamic level (M15 EMA20) rejection | 1363 | 0.779 | -212.0 | 0.706 | 0.777 | 0.827 | -127.0 | 0.572 | REJECTED |
| W3_E50 dynamic level (M15 EMA50) rejection | 971 | 0.706 | -205.3 | 0.694 | 0.559 | 0.755 | -79.3 | 0.565 | REJECTED |
| W4_2R NFP/FOMC news reversal | 14 | 1.037 | +0.3 | - | (1 trade) | 0.801 | 8.3 | 0.896 | INSUFFICIENT |

$10k @ 1 %: W3_E20 -> $1,064 (max DD 91 %), W3_E50 -> $1,182 (90 %).

Together with velocity_box (box breach), every testable FX WOLF method loses in every period and is worse than
random direction. W4 news reversal is too rare with our mandatory bias (14 trades in 13 years) to judge.

No shadow logger: no variant reached CANDIDATE.
