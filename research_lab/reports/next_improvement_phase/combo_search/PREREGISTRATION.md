# Strategy-combination search - pre-registration (2026-12-10, research only)

Data: 20 validated candidates, backtest trades 2004-01-01..2026-12-10 (signal_conflict/trades_full; costs incl., swap excl.).
Periods: DISCOVERY 2004-2014 | VALIDATION 2015-2019 | OOS 2020-2026 (looked at ONCE, only for the selected set).
Agreement: strategy B "agrees" with a trade of A if B has a signal in the SAME direction whose fill time is in
[A fill - 8 h, A fill] (known at A's entry).

C1 pair confirmation (380 ordered pairs A+B): trade A only when B agrees.
  Selected on DISCOVERY if n >= 30, mean R(A|B agrees) > mean R(A alone, all trades) and > 0.
  Kept if VALIDATION also n >= 15 and mean R(A|B) > mean R(A all) there.
  Final ranking = DISCOVERY mean R. OOS reported for every kept pair (no re-selection).
C2 consensus: for every trade of every strategy, votes = number of OTHER strategies agreeing; trade only when votes >= k.
  k chosen on DISCOVERY (k = 1..8, the best mean R with n >= 100), checked on VALIDATION, reported on OOS.
Placebo: 200 runs with each B's directions replaced by random +-1 -> how many C1 pairs pass DISCOVERY+VALIDATION by chance.
A combination is called PROMISING only if: kept in C1 (or C2 k), OOS mean R(combo) > OOS mean R(A alone) AND > 0, and the
number of kept C1 pairs exceeds the placebo 95th percentile. PROMISING = forward/account test next, never a production change.
