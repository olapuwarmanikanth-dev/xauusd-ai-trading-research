# ESP indicator filters - account test pre-registration (2026-12-11, written BEFORE the account run)
Thresholds fixed from DISCOVERY 2004-2014 (esp_indicators/results.csv): EMA50 distance x dir high tercile > 1.76 ATR.
F_EXT  : skip ESP entries with distance close-EMA50 (x dir, in ATR14, last closed H4 bar) > 1.76 (over-extended)
F_D1   : skip ESP entries against the D1 trend (D1 close vs D1 EMA50, last closed D1 bar)
F_BOTH : both skips
Account: identical to combo_account (canonical simulate, $10k, production risk, ONE, NONE, swap), periods D / V / O / FULL from $10k.
A filter is BETTER only if: no latch, net > BASE in V AND O, and max DD in O <= BASE's. Best = highest O net among BETTER.
BETTER = suggestion to the operator for a DEMO rule change (operator decides); nothing automatic.
