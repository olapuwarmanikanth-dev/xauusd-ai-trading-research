# WIDE-STOP SKIP — pre-registration (2026-12-09, operator: "antha pedda SL trades avasaram ledu")
Not a re-test: final_checks bucketed the stop in DOLLARS (confounded with the gold price level). Here the stop is
measured as a PERCENT of the entry price.
Disclosure: before writing this, the 2014-2026 ROBUST4 quartiles were seen (SL% > 1.2 % -> mean R 0.04-0.08 vs
0.31-0.33 below). So 2014-2026 is IN-SAMPLE. The decisive data is 2004-2013 (stop % not looked at).
Rule (fixed): skip a trade when |entry - stop| / entry > 1.2 %.
PASS (per universe E6_3 and ROBUST4, all trades, R level): in 2004-2013 the skipped trades' total R < 0 AND their
mean R is below the kept trades' mean R; also reported for 2022-2026 and 2026 alone. A pass = forward candidate only.
