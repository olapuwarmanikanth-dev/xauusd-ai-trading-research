# VELOCITY BOX (FX WOLF live-method reconstruction) - REJECTED (2026-12-11)

Pre-registration sha256 559dd699... (PREREGISTRATION.md). Data XAUUSD M1 2004-2026, T2 execution/cost model.

| Variant | Trades | FULL PF | Total R | Discovery PF | Validation PF | OOS PF | Random p95 R | Stress PF | Holm p | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| N20_BE3 (primary) | 4473 | 0.858 | -328.2 | 0.874 | 0.763 | 0.897 | -205.6 | 0.713 | 1.0 | REJECTED |
| N20_FIX2 | 4538 | 0.823 | -441.7 | 0.824 | 0.780 | 0.848 | -272.9 | 0.703 | 1.0 | REJECTED |
| N40_BE3 | 3492 | 0.883 | -192.9 | 0.909 | 0.841 | 0.874 | -128.5 | 0.738 | 1.0 | REJECTED |
| N40_FIX2 | 3518 | 0.852 | -259.4 | 0.869 | 0.820 | 0.850 | -182.7 | 0.724 | 1.0 | REJECTED |

Every variant loses in every period and is WORSE than trading the same boxes in a random direction (total R below
the random benchmark's 95th percentile, which is itself negative = cost drag of $3-5 stops). $10k @ 1 % primary:
$10,000 -> $271 (max DD 98 %), see account_N20_BE3.csv. Consistent with earlier rejections (T2 small-SL scalping,
session/ORB breakouts, zone + LTF close confirmation). Caveat: his closed-source indicator may differ from our
public-rule box; we cannot test what we cannot see, and his stream claims (68 % win) are unverified.
