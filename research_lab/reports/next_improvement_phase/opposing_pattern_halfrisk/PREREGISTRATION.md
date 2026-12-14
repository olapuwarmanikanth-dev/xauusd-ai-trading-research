# Pre-registration: half risk when an opposing chart/candle pattern is present (2026-12-09)

Research copy only. No production change, no order, nothing activated automatically.
Registry check: "candle/chart patterns as entry filter" is REJECTED (old 6q/6d). This test is different:
the trade is still taken, only the risk is scaled 1 % -> 0.5 % when an opposing pattern exists. New idea.

## Hypothesis
When an H4 pattern pointing AGAINST the trade direction is visible at entry, the trade is worse than average,
so taking it at half risk improves the account (return and/or drawdown) without cherry-picking.

## Definitions (fixed before looking at any result)
- Trades: lab trades of ROBUST4 (primary) and E6 (secondary), resimulated R from the edge_power
  both_directions cache (same costs, same engine). Periods P1 2004-07..2013, P2 2014..2026.
- H4 bars (UTC). A bar's pattern is known at the next bar's open time (no look-ahead).
- Patterns (library defaults): engulfing (candle_patterns n=3), pin bar (candle_patterns n=3, pattern=pin),
  double top/bottom (k=3, tol_atr 0.3, lookback 30), head & shoulders (k=3, head_atr 0.5, sym_atr 1.0, life 40).
- OPPOSING = any of these patterns with sign == -trade direction on any of the last 3 H4 bars already closed at entry.

## Test 1 (signal level)
Mean R flagged < mean R unflagged in BOTH P1 and P2, and pooled Welch one-sided p < 0.05.

## Test 2 (account level, production rules, $10,000, ONE position, quarantine NONE)
BASE = 1 % every trade. HALF = 0.5 % on flagged trades, 1 % otherwise.
Required: net(HALF) >= net(BASE) in P1 AND P2; maxDD(HALF) <= maxDD(BASE) in P1 AND P2; no latch;
and FULL-period net(HALF) above the 95th percentile of a PLACEBO (halve risk on a random subset of the same size,
1,000 seeds) -> proves the gain is from the pattern, not from just trading smaller.

## Decision
PASS only if Test 1 AND Test 2 pass for ROBUST4. Otherwise REJECTED and recorded in TESTED_IDEAS.md.
Even a PASS is only a CANDIDATE for the forward shadow, never activated automatically.
