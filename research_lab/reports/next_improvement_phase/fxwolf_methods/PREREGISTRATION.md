# FX WOLF remaining methods - pre-registration (2026-12-11, written before any result was seen)

RESEARCH ONLY (NEXT), isolated "shadow" study: no order path, no broker, no production change.

## Source
Operator request: backtest each method seen in the 37 transcripts (15 videos + 22 live streams) separately.

Keyword evidence (mentions / streams):

| Keyword | Mentions | Streams |
|---|---|---|
| rejection | 185 | 22 |
| trailing | 162 | 22 |
| news | 140 | 19 |
| support | 111 | 22 |
| momentum | 108 | 24 |
| consolidation | 95 | 21 |
| breach | 87 | 16 |
| reversal | 78 | 21 |
| trendline | 51 | 16 |
| confirmation level | 41 | 12 |
| QML | 28 | 7 |
| double bottom/top | 23 | 13 |
| fib | 11 | 7 |

## Already decided - NOT re-tested
- Box breach: velocity_box/, REJECTED 2026-12-11.
- Break-even / trailing / small TP exits: TESTED_IDEAS t5, REJECTED.
- CHoCH / QML-type structure entries: bos_choch_H4 and T2 CHoCH, REJECTED.
- Sweep + reclaim: REJECTED.
- Trendline break: trendline_break_H4 is in the 20-strategy set.
- Fibonacci: 11 mentions, no rule stated; not testable without inventing rules.

## New methods (LONG; SHORT mirrored)
Every method uses the mandatory bias (operator rule; never NO-ADX / NO-H4):
- Last closed H4: close > EMA50, EMA20 > EMA50, ADX(14) >= 20.
- H1 EMA rule agrees.
- The trade side equals the H4 bias.

Bars, box, execution and costs are identical to velocity_box (M3 from M1; M1 bid, ask = bid + max(spread, 0.15);
stop slippage 0.10; same-bar stop + target → STOP; 0.01 lot; entries 03:30-15:30 UTC Mon-Fri, flat 20:45 UTC,
time stop 4 h; one position at a time; max 3 per UTC day; no new trade after 2 losses in a day).

### W2 BOX_REJECT ("perfect rejection from the box")
- **Box.** N = 20 M3 bars, W in [2, 6], consolidation test as in velocity_box.
- **Trigger.** M3 bar with low <= box low + 0.10 W and low >= box low - 0.30 W. The bar must close bullish
  (close > open), with close >= box low + 0.25 W and close < box mid.
- **Entry.** Next M1 open.
- **Stop.** min(bar low, box low) - 0.20. Risk = entry - stop + 0.10, must be within [1.50, 8.00].
- **Variants.**
  - W2_EDGE: target = box high - 0.10 (the opposite edge).
  - W2_2R: target 2 R.

### W3 DYN_REJECT ("rejection from the dynamic level")
- **Dynamic level.** EMA20 (variant W3_E20) or EMA50 (variant W3_E50) of the last closed M15 bar.
- **Trigger.** M3 bar with low <= dyn and close > dyn and close > open. The previous 3 M3 closes must all be > dyn
  (a pullback from above).
- **Stop.** Lowest low of the last 5 M3 bars (incl. trigger) - 0.20. Risk within [1.50, 8.00].
- **Target.** 2 R.

### W4 NEWS_REVERSAL ("if the news trade goes opposite we take the reversal trade")
- **Events.** NFP + FOMC from data/context/calendar.parquet (2014-2026, UTC).
- **Spike.** Let T be the event minute. s = sign(close of M1 at T+4 - open of M1 at T).
  - |move| >= 3.00 required.
  - Spike extreme = highest high (s = +1) / lowest low (s = -1) over T..T+4.
- **Reversal.** The first M1 close in T+5..T+60 beyond open(T) against s gives side d = -s.
  - d must equal the H4 bias.
  - Entry at the next M1 open.
- **Stop.** Spike extreme ± 0.20. Risk within [2.00, 25.00].
- **Target.** 2 R. The session window is NOT applied (events are at fixed times).
- **Variant.** W4_2R only.

## Periods
- Discovery 2004-2014, Validation 2015-2019, OOS 2020-2026.
- W4 has data only from 2014, so its Discovery is 2014 only.

## Success criteria (ALL needed, per variant; Holm over the 5 variants)
1. PF > 1.10 in Discovery, Validation and OOS.
2. Bootstrap p (mean R > 0), Holm-adjusted < 0.05.
3. FULL total R above the random-direction benchmark's 95th percentile (200 runs).
4. Cost stress (spread x2, slip 0.20): PF > 1.00.
5. For W4 only: at least 60 trades, otherwise "INSUFFICIENT".

## Shadow
Only a variant marked CANDIDATE gets a NEXT shadow-forward logger. Nothing goes to production without a separate
explicit approval.
