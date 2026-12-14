# Tie-break robustness of ROBUST4 (pre-registered 2026-12-10, before any run of tiebreak_study.py)

Question: is the ROBUST4 account result (canonical sha-locked xr/portfolio_account.simulate, ONE position, 1 %,
production risk limits incl. the 15 % hard latch) a property of the strategies or of the arbitrary order in which
SIMULTANEOUS signals are taken (priority list)?

Data: the same ROBUST4 lab trades as reliability_lab/lab_capital.py (2004-2026), all costs: spread + slippage (in
pnl_usd), broker swap (swap_001, -12.6 / -4.6 USD per lot per night, Wed x3), commission 0 (MetaQuotes-Demo, verified).
Capital $10,000 (Scenario B, research only) and $2,500 (Scenario A).

Runs (no parameter is tuned):
1. all 24 priority permutations of the 4 strategies;
2. 300 random tie resolutions (each group of same-timestamp signals shuffled independently; seed 20261210),
   implemented as a 0-999 ns jitter on tied entry times only (nothing else changes);
3. the pre-registered ROBUST4 order, for its percentile.

Verdict (fixed now): ROBUST only if, with swap, for BOTH run sets: latch in <= 10 % of runs, net > 0 in >= 90 % of
runs, and the pre-registered order lies between the 25th and 75th percentile of net. Otherwise FRAGILE = a
selection / robustness failure: the reported ROBUST4 account figure must not be used as evidence, only order-free
statistics (per-trade R) may be.
Nothing here changes production, the shadow pre-registration or any rule.
