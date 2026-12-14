# Pairwise method combinations - pre-registration (2026-12-14, operator request)

Data: the grand-sweep trade files (../grand_sweep/trades/<family>_<TF>.parquet; 88 families x M1 M5 M15 M30 H1 H4 D1;
costs, swap, delay already inside r_net). Nothing is re-generated.

Combo A|B (ordered): take A's trade only if family B is IN A POSITION IN THE SAME DIRECTION at A's entry time
(same timeframe). A's entry / exit / r_net unchanged. 88 x 87 ordered pairs per TF.

Periods by entry: D 2004-2014, V 2015-2019, O 2020-2026.
Reported: total R and per period; n. Pass rule (fixed now): D_n >= 30, V_n >= 15, O_n >= 15, mean r_net > 0 in all
three periods AND O t >= 2. Luck check: share of combos with all three periods positive vs the singles' share; the
best combo is reported as post-hoc (multiple testing ~53,000) - no production use from this study.
