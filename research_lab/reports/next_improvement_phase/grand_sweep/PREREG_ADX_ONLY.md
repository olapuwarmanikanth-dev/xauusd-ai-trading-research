# GRAND SWEEP - "ADX only, no H4 direction" variant (pre-registration 2026-12-13, before any number is computed)

RESEARCH ONLY. The operator asked: "with ADX + no H4, backtest and see if anything improves".
- The scalp version of this was already done (MyLwcProject 8p, 2026-11-04: ADX without H4 -79 vs production +206). It is NOT re-run.
- New: the 88 cached grand-sweep families on the intraday TFs H1 / M30 / M15 / M5 / M1. Same trades as the
  main sweep (cost $0.15 floor + swap + delay 1).
- Variant ADX_H1: keep a trade only if ADX(14) of the last CLOSED H1 bar >= 20 (no direction).
- Variant ADX_H4: keep a trade only if ADX(14) of the last CLOSED H4 bar >= 20 (no direction; no H4 EMA bias).
- Stages, thresholds and the CANDIDATE rule are the same as PREREGISTRATION.md (A: D n >= 100, PF > 1.15,
  t >= 2.5; B and C: PF > 1.10 and mean > 0; Holm < 0.05 over N = all screens of this variant set).
- Compared with the main sweep (H4 bias + ADX + H1): count of A / B / C passes.
- A CANDIDATE here would still need the operator's explicit decision because it breaks the standing
  "never NO-H4" rule.
