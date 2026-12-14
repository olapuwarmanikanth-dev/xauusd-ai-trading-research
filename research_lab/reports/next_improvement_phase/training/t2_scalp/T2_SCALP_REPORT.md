# T2 scalping training: attempt 1 (pre-registered; 2026-12-08)

**Setup:** H4 EMA bias + H4 ADX ≥ 20 + H1 agreement (both mandatory; no NO-ADX / NO-H4) → M5 liquidity sweep → M5
CHoCH → FVG-midpoint limit entry → M1 fills. The stop goes beyond the sweep. Real M1 spread (min $0.15) + $0.10 stop
slippage. Full rules are in the `t2_scalp_study.py` header.
**Data:** 2014–2026. 844 setups found.

## Results ($500, 0.01 lot)

| Variant | Trades | Net | Win % | PF | Exp R | SL % | Max DD | Train | Val | OOS | Fwd |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SL ≤ $5, 1.5R | 258 | −$96.77 | 36.0 | 0.74 | −0.12 | 59 % | 22.7 % | −42.79 | −30.87 | −23.11 | 0 trades |
| **SL ≤ $5, 2R (primary)** | 298 | **−$107.92** | 31.2 | 0.76 | −0.13 | 65 % | 26.5 % | −56.82 | −38.88 | −16.14 | +3.92 (2 trades) |
| SL ≤ $5, 3R | 330 | −$140.73 | 25.8 | 0.74 | −0.18 | 71 % | 34.2 % | −101.16 | −14.53 | −23.51 | −1.53 |
| SL ≤ $8, 1.5R (train-selected) | 297 | −$65.56 | 37.0 | 0.87 | −0.09 | 58 % | 18.6 % | −33.94 | +7.83 | −41.22 | +1.77 |
| SL ≤ $8, 2R | 340 | −$84.72 | 32.1 | 0.86 | −0.10 | 64 % | 23.5 % | −62.20 | +13.00 | −45.86 | +10.34 |
| SL ≤ $8, 3R | 373 | −$160.44 | 26.3 | 0.78 | −0.16 | 70 % | 32.1 % | −111.20 | +54.59 | −52.25 | −51.58 |

- **Cost stress** (spread × 2, slippage 0.20):
  - primary −$174.95 (PF 0.64);
  - train-selected −$131.74.
- **Random-direction benchmark** (200 runs): random sides lose far more (mean −$666 and −$872), so p = 0.00.
  - Caveat: flipping the side of a limit order changes how it fills, so this benchmark is only approximate.
  - Reading: the chosen direction (bias + sweep) is better than random, but not enough to pay for the costs.
- **Primary variant detail:**
  - Mean risk is $2.35/oz, so spread plus slippage costs about 13 % of 1R on every trade.
  - 9 of 13 years lost money.
  - Only about 23 trades a year. After 2024, gold's larger moves rarely fit a $5 stop (2026: 2 trades).

## Conclusion
- Attempt 1 fails. Every variant loses in train and in most out-of-sample splits, including the variant selected on
  train. This agrees with the old project's finding ("scalp ruins the account").
- The rules will **not** be tuned on these results; that would be overfitting. Any next attempt must be a new
  pre-registered hypothesis, counted as an additional test (multiple testing).
- Candidates for attempt 2, which use different information rather than retuned thresholds:
  - (a) London/NY kill-zone timing only;
  - (b) the T1 meta-label filter on the setups;
  - (c) the M15 zone with an M1 trigger, to get more trades in high-volatility years.
