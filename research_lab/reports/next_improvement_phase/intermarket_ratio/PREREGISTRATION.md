# GOLD/SILVER RATIO study — pre-registration (2026-12-09, before any result)

Algo-trading curriculum item "intermarket / relative value" — the only untested one (registry: DXY / yields / COT
filters REJECTED; daily lead correlations |corr| <= 0.04 in STEP 8). XAUUSD only is traded; silver is an input.
Research copy only.

## Data (no look-ahead)
- Gold: NEXT data/historical/H1 (UTC). Silver: data/macro/XAGUSD_H1.parquet, MT5 SERVER time -> converted to UTC
  with xr/clock.server_to_utc (EET_EU_DST) before any use (it is NOT UTC in the file).
- Daily sample = close of the 20:00 UTC H1 bar (available 21:00 UTC), weekdays where BOTH exist.
- Ratio = gold / silver; z = (ratio - mean of previous 60 samples) / std of previous 60 (today excluded).

## Test A — signal (information coefficient)
Spearman IC of z_d vs gold log return from sample d to d+h, h in {1, 5, 20}, non-overlapping samples (every h-th).
Periods: P0 2010-03..2013-12, TRAIN 2014-2021, TEST 2022-2026. PASS: Holm-adjusted p <= 0.05 (3 horizons) in TRAIN
AND the same sign with p <= 0.05 in P0 AND in TEST.

## Test B — filter on existing trades (E6_3 and ROBUST4 lab trades 2010-2026)
aligned = trade direction x z (last sample available before entry). On TRAIN only choose which side to skip
(aligned > 0 or aligned < 0: the side with the lower mean R). PASS (per universe) only if, in BOTH P0 and TEST, the
skipped trades' total R < 0, AND kept-vs-skipped Welch t-test p <= 0.05 on P0+TEST combined.
A pass = forward-shadow candidate only. Nothing changes afterwards.
