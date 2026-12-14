# ROBUST4 FORWARD — pre-registration (2026-12-09, before any forward data; shadow start 2026-12-10)

Research copy only. Journal only: no order, no broker call, production engine / settings / risk untouched.
Why: EDGE_POWER_REPORT.md — ROBUST4 was the strongest configuration (2004-26 $10k -> $30,097, DD 14.9 %, never
latched, p 0.001) but it was CHOSEN with the data that evaluated it. Only forward data can test it honestly.

## Fixed inputs
- Strategies: ema_stack_pullback H4, simple_momentum H4, bos_choch H4, ichimoku H4.
- Parameters: E2 candidates snapshot, sha256 d84db193d44426d09c5daa4d960edd4104b794de574453bf1a3ebf022970bfe7.
- Trades: lab engine (BacktestAgent.trades) on the production bar store (read-only), from 2026-12-10.
- Account code: xr/portfolio_account.py, sha256 c502df422a168c70a1469317b8ead790993a554f20162cf2718a9ad2d259331c
  (8 tests incl. parity with xr/capital_scenario.py).
- Account rules = NEXT settings [risk] (production values): 1 % per trade, total open risk <= 1 %, daily 3 %,
  weekly 6 %, 4 losses -> 24 h pause, 15 % DD hard latch never reset, lots floored, below 0.01 -> skip.
- Tie-break for simultaneous signals: the order listed above.

## Scenarios
- PRIMARY  R4_ONE: $10,000, ONE position (complies with every production rule incl. max_open_positions = 1),
  quarantine NONE in the account.
- JOURNAL  R4_ONE_STREAK8: same with the production 8-loss quarantine (comparison).
- JOURNAL  R4_SPLIT3: 3 x 1/3 % — research information only; it would break max_open_positions = 1, never proposed.
- JOURNAL  per strategy: SPRT (alpha 1 %, beta 20 %, baseline = lab R of entries before 2024) vs STREAK8
  trigger index — "bad luck or lost edge?" evidence. Nothing blocks a trade.
- Account-free evidence: R of every closed ROBUST4 signal (all four strategies, no account filter).

## Decision (fixed now; nothing is claimed before it)
- Quarterly reviews (journal only): 2027-03-10, 2027-06-10, ...
- EARLY FAIL: the PRIMARY account hits the 15 % latch.
- FINAL when >= 300 closed ROBUST4 signals (expected about 13-14 months) or on 2029-12-10, whichever comes first.
  PASS = one-sided t-test mean R > 0 with p <= 0.05 AND mean R >= 0.05 AND PRIMARY never latched AND SPRT DECAY in
  at most 1 of the 4 strategies.
- A PASS only makes ROBUST4 eligible for an OPERATOR decision. Nothing is activated automatically.
