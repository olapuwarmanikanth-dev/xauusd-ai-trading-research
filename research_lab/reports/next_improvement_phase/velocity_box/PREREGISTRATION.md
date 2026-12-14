# VELOCITY BOX study - pre-registration (2026-12-11, written before any result was seen)

RESEARCH ONLY (NEXT copy). No order path, no broker, no production change.

## Source
Our own reconstruction of how the YouTuber FX WOLF (@fx_wolf__1) trades XAUUSD live. It is based on 22 live-stream
transcripts (research_inputs/youtube_fx_wolf). His indicators (GhostWolf 2.3 / Wolf Radar+ / Velocity chart) are
closed-source and invite-only. We do NOT copy them; we build a public-rule approximation of what he says he does:
- consolidation forms a "box"; "do not trade inside the consolidation, wait for a proper breach of the box";
- entry when a 1-3 minute candle CLOSES beyond the box (or the confirmation level);
- SL about 30 pips (median of 89 mentions; 1 pip = $0.10, so about $3); TP 100-300 pips;
- "risk free" (stop to break-even) at about 40-55 pips; no trades after 21:00 IST.
His layering / DCA is FORBIDDEN by our safety rules and is NOT modelled.

## Rules (LONG; SHORT mirrored)
- **Bias (mandatory, operator rule; NO-ADX / NO-H4 never used).**
  - Last closed H4: close > EMA50 and EMA20 > EMA50, with ADX(14, Wilder) >= 20.
  - Last closed H1: the same EMA rule must agree.
- **Bars.** M3 bars resampled from M1 (UTC, label left). A bar is known at its close.
- **Box.** At M3 bar i, the box is the high/low of the previous N M3 bars (i-N .. i-1).
  - Box width W = high - low must be within [2.00, 6.00] (20-60 pips, his SL scale).
  - The box must be a consolidation: W <= 1.5 x ATR14 of the last closed M15 bar x sqrt(N*3/15).
- **Trigger.** M3 bar i closes above the box high (breach).
  - The close is at most box high + 0.5 W (no chase).
  - The bar closes in the trade direction (close > open).
- **Entry.** The open of the next M1 bar after the M3 close (ask for BUY).
- **Stop.** Box low - 0.20 (the opposite edge).
  - Risk R = entry - stop + 0.10 must be within [2.00, 8.00]; otherwise skip.
- **Target.** Entry + 3 R (variant FIX2: 2 R, no break-even).
- **Risk-free (primary BE3).** When the bid reaches entry + 5.00 (50 pips), the stop moves to entry + 0.10.
  - This is checked on M1 from the NEXT M1 bar. Same-bar stop and target → STOP.
- **Session and limits.**
  - Entries 03:30-15:30 UTC (09:00-21:00 IST), Mon-Fri.
  - Flat at 20:45 UTC; time stop 4 h.
  - One position at a time; max 3 trades per UTC day; no new trade after 2 losses in a UTC day.
- **Execution** (same as T2).
  - M1 bid bars; ask = bid + max(bar spread, 0.15).
  - BUY fills on ask, exits on bid; SELL mirrored.
  - A stop exit pays 0.10 slippage.
  - 0.01 lot ($1 per $1 move). No swap (flat before rollover).

## Variants
4 variants (Holm over 4): N in {20 (1 h), 40 (2 h)} x management in {BE3 (primary), FIX2}. PRIMARY = N20_BE3.

## Periods
- Discovery 2004-2014, Validation 2015-2019, OOS 2020-2026.
- Nothing is selected on Validation or OOS.

## Success criteria (ALL needed for "candidate"; otherwise REJECTED)
1. PF > 1.10 in each of Discovery, Validation and OOS (net of costs).
2. Mean R > 0 over FULL with bootstrap p, Holm-adjusted over 4 variants, < 0.05.
3. Beats the random-direction benchmark (same fill times and distances, random side, 200 runs): FULL total R above
   the 95th percentile.
4. Cost stress (spread x2, stop slippage 0.20): FULL PF > 1.00.

## Report
- R statistics per period.
- A yearly account table ($10k, 1 % risk per trade, compounding: Year | Start Balance | P/L | Return | End Balance |
  Available | Trades | Win % | Max DD).
- Honest verdict.
