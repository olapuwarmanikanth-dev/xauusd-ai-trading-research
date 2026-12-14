# CYCLE 2 — Continuous loss prevention: report (2026-12-09)

Research copy only (`XAUUSD_AI_RESEARCH_NEXT`). PAPER/shadow. LIVE_TRADING=false, DEMO_EXECUTION=false, orders_sent=0.
Nothing was activated; no production file was changed. No profitability claim.

## 1. What was built
| Part | Module | Function |
|---|---|---|
| Safety response | `xr/safety_monitor.py` | data/broker/risk/account/latch checks -> BLOCK new entries (exits preserved), journal + ALERTS.md, RESUME only when all checks pass; DD latch never auto-reset |
| Trade investigation | `xr/investigation.py` | write-once dossier per closed trade: actual (decision-time market state, evidence, engine reason, costs incl. swap, exit, A/B scenario rows), diagnosis, preventability A-G (losses), counterfactuals (labelled diagnostic), verdict, cause |
| Pattern detection | `xr/prevention.py` | exact binomial + Fisher vs historical share, Holm; INSUFFICIENT (<8 losses / <20 trades) / WATCH / SIGNIFICANT / RANDOM; SPRT strategy-decay |
| Prevention research | `xr/prevention.py` | only for SIGNIFICANT patterns: pre-register (OBSERVE->DIAGNOSE->HYPOTHESIS) before testing, several solutions vs baseline, 6 criteria + forward, opportunity cost, cost stress, cumulative Bonferroni, REJECT or LEARN_CANDIDATE (never ACTIVE without operator) |
| Pipeline | `xr/cycle2_pipeline.py` | safety -> trades (closed bars, cache) -> regimes -> swap -> one-position -> scenarios A/B -> decisions journal -> investigations -> patterns -> research -> daily A/B reports -> status |
| Live wiring | `scripts/next_shadow_forward.py` | scheduled task `XAU_NEXT_Shadow_Forward`, every 4 h |

## 2. 2026 replay (weekly cursors 2026-01-01 .. 2026-11-30, data to 2026-11-30 23:59 UTC)
| Scenario | Start Balance | P/L | Return | End Balance | Trades | Win % | Max DD |
|---|---|---|---|---|---|---|---|
| A $2,500 @1% | 2,500.00 | 0.00 | 0.0% | 2,500.00 | 0 (37 below min lot) | - | 0.0% |
| B $10,000 @1% | 10,000.00 | +1,596.30 | +16.0% | 11,596.30 | 29 (8 below min lot) | 51.7% | 1.5% |

One year, 29 trades: far too small to call this an edge. A cannot trade at all at 1 % (0.01 lot risk > $25 on every E6 stop).

- 37 dossiers, 0 orphans; 1,416 journalled decisions; 335 daily reports; 0 safety blocks; no latch.
- Verdicts: UNAVOIDABLE_NORMAL_VARIANCE 20, NOT_A_LOSS 17, POTENTIALLY_AVOIDABLE 0.
- Decision quality: GOOD_DECISION_BAD_OUTCOME 20, GOOD_DECISION_GOOD_OUTCOME 14, FLAT 3.
- Descriptive causes (top-3 per trade): HIGH_VOL 10, INCORRECT_DIRECTION 7, REGIME_TRANSITION 6, AGAINST_REGIME 6, MISSED_EXIT_OPPORTUNITY 5, TREND_REVERSAL 4, ...; unknown cause 1.
- Patterns at end: REGIME_TRANSITION = WATCH (9/20 losses, Holm 0.71 / 0.28), HIGH_VOL = RANDOM, rest INSUFFICIENT.
  **No SIGNIFICANT pattern -> no prevention research was triggered automatically. Correct behaviour.**

## 3. Sample LOSING trade — `atr_breakout H4|2026-01-01|0`
1. **Diagnose.** Long at 4835.55, decision 2026-01-21 02:00 UTC; H4 strong_up, D1 above EMA50, ADX 32, ER 0.65, extension 11.6 ATR, abnormal-window flag = 1. Engine reason "C1 news / abnormal market window" (decision brain advisory only). Exit SL 2026-01-21 19:45, -1.00R. B: 0.01 lot, -$72.22. A: skipped (below_min_lot). Factor: REGIME_TRANSITION (category A, not hindsight). Decision quality: GOOD_DECISION_BAD_OUTCOME.
2. **Preventability.** A: not recognisable (no avoidance-grade sign; REGIME_TRANSITION is only descriptive). B: WAIT saves 1.00R, but WAIT also removes winners. C: no PROVEN alternative strategy. D: delay 1 bar -1.0009R (no help). E: BE_1R 0.0, WIDE_1_5 +2.40R (hindsight; WIDE_1_5 already REJECTED in cycle 1 H2). F/G: forward aggregates.
3. **Alternatives (same M1 path, diagnostic only):** WAIT +1.00, DELAY_1BAR +0.0004, BE_1R 0, WIDE_1_5 +2.40, HALF_SIZE +0.50 delta R.
4. **Opportunity cost** (demo research on the same pattern, history 2004-2025): skipping REGIME_TRANSITION rejects 585 winners (1,300.64R) to save 934.98R on losers -> net -365.7R.
5. **Hypothesis** (pre-registered, `demo_ledger_cycle2.jsonl`): "skip / half-size / delay / BE when REGIME_TRANSITION".
6. **Decision: REJECT.** SKIP_WHEN: forward +0.11R/trade but negative in never_seen (-0.048), train (-0.073), validation (-0.133), OOS (-0.107); random benchmark 0.30; cost stress negative. HALF_SIZE_WHEN, DELAY_WHEN, BE_WHEN rejected too (DELAY: positive train/val/OOS but negative never_seen, Bonferroni p 0.28, DD worse). -> **Verdict UNAVOIDABLE_NORMAL_VARIANCE; keep observing.** One loss never creates a rule.

## 4. Sample WINNING trade — `ema_pullback H4|2026-01-01|136`
1. **Diagnose.** Long at 4157.58, decision 2026-10-13 01:00 UTC; H4 choppy, ADX 16.7, low vol, contraction; D1 below EMA50. Exit TP 2026-10-22 22:00, +2.88R (+2.87R after swap). B: 0.02 lot, +$274.87. A: below min lot. Factor CHOPPY_OR_RANGE. GOOD_DECISION_GOOD_OUTCOME.
2. **Preventability:** not applicable (NOT_A_LOSS).
3. **Alternatives:** WAIT -2.88, BE_1R -2.88 (stopped at BE), WIDE_1_5 -0.96, HALF_SIZE -1.44, INVALIDATION_diag -3.54 delta R. DELAY_1BAR shows +17.38R: a one-path diagnostic outlier (different entry/stop geometry), not evidence.
4. **Opportunity cost:** a "skip CHOPPY" rule would have lost this +2.88R winner. This is why a rule built from losers alone is rejected.
5-6. CHOPPY_OR_RANGE = INSUFFICIENT (too few trades) -> no hypothesis; observe.

## 5. Self-improvement check
**No validated improvement happened, and none was forced.** The agent investigated all 37 trades, found no statistically significant repeated preventable pattern, and kept observing. The forced demo proves the research path works end to end and rejects solutions that only help one period (forward). The learning ledger holds 0 ACTIVE items; ACTIVE requires operator approval.

## 6. Running status
| Check | Status |
|---|---|
| Task registered and running | `XAU_NEXT_Shadow_Forward`, every 4 h, manual run Last Result 0 |
| Journal receiving records | hash-chain verified; 1,416 decisions in replay |
| Investigations triggered | 37/37 closed trades, 0 orphans |
| Restart recovery | replay killed mid-run -> journal verified, no .tmp files, resumed |
| Daily reports | 335 written; completed days write-once |
| Duplicates prevented | repeat cursor: 0 new dossiers, 0 new decisions |
| A/B independent | separate equity, limits, latches per scenario |
| Speed | closed-trade cache: 63.9 s cold -> 5.6 s next week -> 1.9 s repeat; trades identical |

## 7. Tests
`python -m pytest tests -q` in NEXT: **282 passed** (incl. 15 cycle 2, 20 self-learning, 4 capital-scenario; all parity tests kept).

## 8. Limitations
- Model fills only (no real fills); costs are modelled.
- Notifications go to ALERTS.md and the daily report; Telegram is not wired for NEXT.
- Decision-engine risk-state equity fixed at 10,000 in the journal.
- INVALIDATION exit is an approximation (diagnostic, not pre-registered).
- Patterns need >= 8 losses / 20 trades: at E6's ~37 trades/year, a real pattern takes many months to surface.
- Scenario A cannot trade at 1 % with E6 stops; that is a capital fact, not a bug.
- One year of forward data; 29 B trades are not statistical evidence of an edge.
