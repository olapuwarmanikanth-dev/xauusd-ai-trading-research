# Self-diagnosing, self-learning XAUUSD agent — cycle 1 (research copy, 2026-12-09)

Research copy only (`XAUUSD_AI_RESEARCH_NEXT`). Production PAPER unchanged. LIVE_TRADING=false, DEMO_EXECUTION=false,
no broker orders, no package installs, one heavy job at a time. **No profitability claim.**
Pre-registration: `PREREGISTRATION.md` (sha256 `0f6df31a…30b4b8`, written before any result).

## 1. New modules and responsibilities

| Module | Responsibility | Tests |
|---|---|---|
| `xr/failure_intel.py` | Failure detection + root-cause analysis: multi-factor diagnosis in 5 categories (A market, B strategy, C trade, D execution, E system) + UNKNOWN; evidence grade HIGH/MEDIUM/LOW; ex-ante vs hindsight factors kept apart; the 9 RCA questions; decision quality kept separate from outcome | 6 |
| `xr/counterfactual.py` | Alternative decisions on the SAME M1 path through the validated `engine.simulate` (WAIT, DELAY_1BAR, BE_1R, WIDE_1_5, HALF_SIZE; INVALIDATION as an approximate diagnostic) + path facts (MFE/MAE, stop-then-target, gaps) | 3 |
| `xr/method_discovery.py` | Pre-registered hypothesis evaluation: paired bootstrap, Holm correction, random-skip benchmark, never-seen check, cost stress, portfolio DD; diagnostic-validity test for warning signs. Can only return REJECTED or CANDIDATE_FORWARD | 3 |
| `xr/learning.py` | `LearningLedger` (OBSERVE→…→ACTIVE; no skipping; evidence at every stage; PAPER_FORWARD needs ≥ 30 forward trades; ACTIVE needs an operator approval record, and self-approval is refused; hash-chained, **fails closed** if tampered) + `SituationPlaybook` (versioned knowledge base, rollback, damaged file → previous version → empty) | 3 |
| `xr/decision_policy.py` | Autonomous policy: BUY / SELL / WAIT / HOLD / EXIT / REDUCE / SUSPEND_STRATEGY / SUSPEND_TRADING with fixed precedence and an auditable `why`; confidence = Wilson 95 % interval from measured trades (INSUFFICIENT when n < 30) | 4 |
| `self_learning/cycle1.py` (+ `cycle1_rediagnose.py`) | One full learning cycle on 2004–2026 data | — |
| `self_learning/capital_fit.py` | $2,500 vs $10,000 scenarios (+ 0.5 % smaller-position counterfactual) | — |

Earlier modules are reused unchanged: `statistical_health.py` (SPRT) and `decision_gates.py` (G1/G2/G3, journal).

## 2. How each loss is diagnosed

The agent reconstructs what was known at entry using as-of data only: the H4 regime and volatility available at
the signal close, the cost-to-stop ratio, the data state, strategy health and plan. It then adds what happened after
entry: MFE/MAE, the regime at exit, whether the stop was hit and the target reached later, gaps, news and fills.
Every matching factor is recorded; on average a loss has 2.8 factors. Factors built on after-entry information are
marked `hindsight` and never change the decision-quality verdict.

**Cycle-1 result (5,339 E6 trades, 3,376 losses, 2004–2026):**

| Measure | Result |
|---|---|
| Losses that are normal variance (rules followed, no execution/system fault, loss ≥ −1.25R) | **92.1 %** (never-seen 82.9 %, since 2004–13 had more gaps through stops) |
| Losses avoidable with information available at entry | **0 %** — no avoidance-grade warning sign exists |
| Decision quality | all 3,376 losses = GOOD_DECISION_BAD_OUTCOME (the strategy was followed exactly; this says nothing about whether the strategy has an edge) |
| Most frequent factors (share of losses) | choppy/range at entry 45.5 % · regime changed during the trade 39.2 % · never > 0.3R in favour 38.3 % · high volatility 30.8 % · was +1R then lost 21.7 % · stopped, then target reached later 10.2 % · price gapped through the stop 7.9 % |

**Diagnostic validity (does a factor really warn?).**

| Factor | Validity test | Held-out evidence | Verdict |
|---|---|---|---|
| HIGH_VOL | the only factor that passed | val/OOS +0.36R vs +0.39R; never-seen −0.05R vs +0.19R | weaker but still positive → **caution sign**, not a reason to call a loss avoidable |
| AGAINST_REGIME | failed (direction flips between periods) | train +0.40R vs +0.21R | descriptive only |
| CHOPPY_OR_RANGE | failed | — | descriptive only |
| REGIME_TRANSITION | failed | — | descriptive only |
| HIGH_COST | failed | — | descriptive only |

**Self-correction during this cycle (disclosed).** The first diagnosis run called 50.6 % of losses
"STALE_OR_GAPPED_DATA" because short M1 holes *during* the trade were used as an entry-time data fault (look-ahead,
and such no-tick minutes are normal). It also treated "valid sign" as meaning "avoidable". Both were fixed in
`cycle1_rediagnose.py`; the buggy numbers are kept in `cycle1_result.json` → `diagnosis_v1_buggy`.

## 3. How alternative decisions are evaluated

The same orders are re-run on the same M1 path with the same costs. The effect is measured on **all** trades, not
only on losses. This is the operator's rule: a wider stop that saves a loss must also be charged for what it costs
on the other trades.

| Alternative | Mean ΔR on losses | Mean ΔR on winners | Net on all trades (total R, base 1,114) |
|---|---|---|---|
| WAIT | +1.00 | −2.31 | 0 (−1,114) |
| BE after +1R | +0.24 | −0.51 | 918 |
| Stop × 1.5 | +0.33 | −0.77 | 741 |
| Half size | +0.50 | −1.16 | 557 |
| Invalidation exit (diagnostic) | +0.30 | −0.66 | 828 |
| Delay one bar | +0.07 | −0.08 | 1,186 (+72) |
| Other E6 strategy at the same time | available for 1,281 losses; its mean R was −0.87, almost always the same side | | |

Every alternative that "rescues" losses costs more on winners, except DELAY. DELAY was rejected below.

## 4. How the agent discovers methods (cycle 1)

Each failure pattern became a pre-registered hypothesis with six fixed criteria and Holm correction over the family.

| Id | Hypothesis | ΔR train / val / OOS / never-seen | Holm p | Portfolio DD (base 28.6 %) | Verdict |
|---|---|---|---|---|---|
| H1 | BE after +1R | −0.08 / −0.04 / −0.06 / +0.01 | 1.0 | 22.5 % | REJECTED |
| H2 | stop × 1.5 | −0.09 / −0.11 / −0.18 / −0.02 | 1.0 | 23.3 % | REJECTED |
| H3 | skip against regime | −0.03 / −0.00 / −0.03 / −0.01 | 1.0 (random 83 %) | 31.4 % | REJECTED |
| H4 | enter one bar later | +0.03 / +0.01 / +0.08 / **−0.03** | 0.78 | **42.8 %** | REJECTED |
| H5 | skip high cost | −0.01 / 0 / 0 / −0.01 | 1.0 | 32.1 % | REJECTED |
| H6 | skip choppy/range | −0.13 / −0.18 / −0.17 / −0.05 | 1.0 (random 71 %) | 20.6 % | REJECTED |

Lessons recorded:
- H1, H2 and H6 *lower drawdown* but cost expectancy. A future cycle may pre-register a drawdown-objective test;
  nothing is adopted now.
- H4 looks positive on 2014–26 but fails on never-seen data and worsens drawdown. This is the classic
  "improves one period" trap, and the criteria caught it.

## 5. How future situations are remembered and recognised

`knowledge/situation_playbook/` is at v2. It holds the six REJECTED situations (kept so they are not re-tested
blindly) and `warning_HIGH_VOL` (CANDIDATE, caution only). At every decision, `SituationPlaybook.match(as-of
snapshot)` returns:
- ACTIVE entries, which act on the decision;
- CANDIDATE entries, which are only logged.

A missing feature never matches. Today **no entry is ACTIVE**, so the playbook changes no decision.

## 6. How new knowledge is validated

The ledger enforces the stages OBSERVE → DIAGNOSE → HYPOTHESIS → RESEARCH → BACKTEST → WALK_FORWARD →
OUT_OF_SAMPLE → PAPER_FORWARD (≥ 30 forward trades) → VALIDATE → PROPOSE_ACTIVATION → ACTIVE (operator approval
record only).

Cycle 1 ledger: 6 items, all REJECTED at OUT_OF_SAMPLE; 48 hash-chained events, verified. A newly discovered method
is never used before forward evidence and operator approval.

## 7. How the agent selects BUY / SELL / WAIT / HOLD / EXIT

**New entries** (the first matching rule decides):

| Order | Condition | Action |
|---|---|---|
| 1 | data unreliable | SUSPEND_TRADING |
| 2 | RiskEngine halt | SUSPEND_TRADING |
| 3 | execution quality bad | SUSPEND_TRADING |
| 4 | strategy unhealthy | SUSPEND_STRATEGY |
| 5 | unknown situation | WAIT |
| 6 | an ACTIVE situation says WAIT | WAIT |
| 7 | DEMO/LIVE and the strategy is not PROVEN | WAIT |
| 8 | engine BUY/SELL with a RiskEngine-approved size | BUY / SELL |

**Open positions:**
- validated max-hold reached → EXIT;
- validated invalidation rule triggered → EXIT;
- otherwise HOLD on the broker SL/TP.

**REDUCE** is defined but never chosen: no validated reduce rule exists.

**Limits on the policy:** it cannot change size, widen a stop or add a leg. The RiskEngine remains the final
authority.

**Confidence calibration check:** the Wilson intervals from train+validation contained the OOS+forward win rate for
atr_breakout (36.4 % in [34.2, 47.2]). For ema_pullback (38.8 % vs [33.4, 37.9]) and ema_stack_pullback
(47.6 % vs [38.1, 46.0]) the realised rate was *higher* than the interval. So the reported confidence is
conservative but not yet stable.

## 8. Unknown situations

Missing or unseen as-of regime/volatility → WAIT. Unassessable fields (liquidity, real fills, the original
decision record) are listed in `not_assessed`. A loss with no matching factor is labelled UNKNOWN (1.2 % of
losses), never forced into a category.

## 9. Capital-fit research (separate scenarios; $10,000 says nothing about a $2,500 account)

Rules for both scenarios:
- 1 % risk, sized by the production `RiskEngine.lots_for` (rounded down; below the minimum lot = SKIP);
- production halts apply;
- the **15 % DD hard latch** is never reset.

Each period starts again at the scenario capital.

| Period | $2,500 net / trades taken of signals / DD | $10,000 net / trades / DD |
|---|---|---|
| never-seen 2004–13 | +$696.67 / 414 of 451 / 12.8 % | +$2,314.61 / 391 of 451 / 15.3 % → **latched 2013-02-05** |
| train 2014–21 | +$297.61 / 241 of 378 / 15.5 % → **latched 2019-05-17** | +$1,039.60 / 235 of 378 → **latched 2019-04-08** |
| validation 2022–23 | +$801.54 / 84 of 91 / 7.9 % | +$3,221.07 / 87 of 91 / 11.8 % |
| OOS 2024–25 | +$628.77 / 38 of 87 / 3.5 % (49 below min lot) | +$3,076.14 / 85 of 87 / 5.6 % |
| forward 2026 | **$0 / 0 of 39** (all below min lot) | +$1,455.87 / 31 of 39 / 2.7 % |

**Smaller-position counterfactual (0.5 % risk, diagnostic only):**

| Scenario | 15 % latch | 2014–26 | Max DD | 2026 |
|---|---|---|---|---|
| $10,000 | never hit, 2004–2026 | +$4,656.02 | 11.9 % | only 1 of 39 trades fits the minimum lot |
| $2,500 | — | — | — | most trades fall below the minimum lot |

**Decision knowledge from this:**
1. At 1 % risk, E6's normal drawdown (about 23–25 %) runs into the 15 % hard latch. Under production rules the
   strategy would have been stopped for good in 2019.
2. At 0.5 % risk it survives, but at today's gold price that needs roughly $20k of capital for the trades to
   clear the minimum lot.
3. The safety rules are correct and are not weakened. The *combination* of strategy, capital and risk must fit
   inside them, and today it does not.

## 10. Exact tests

| Suite | Result |
|---|---|
| `tests/test_self_learning.py` | **19 passed** (unit, integration policy+playbook, engine-parity counterfactuals, failure-recovery: tampered ledger, damaged playbook, rollback) |
| full research copy `tests/` | **262 passed, 0 failed** |
| historical parity (regenerated vs stored E6 trades 2004–26) | 5,334 of 5,340 matched, R equal (< 0.01) for 99.98 % → PASS |
| regime parity (`classify` vs stored regimes, 18,388 H4 bars) | 100 % direction, 100 % volatility |
| decision-brain parity (earlier today) | 3,747 / 3,747 identical with gates off |
| Failures during development | 2 test-expectation errors (fixed in the tests); 1 diagnosis bug (fixed, disclosed in §2) |

## 11. What remains unproven

- 0 strategies are statistically proven. E6 is the best candidate; the multi-position benchmark gave p = 0.09.
- 0 avoidance-grade warning signs and 0 accepted methods.
- Diagnosis accuracy is measured only indirectly, through diagnostic validity and the hypothesis tests. There is no
  ground-truth cause for a market loss.
- Execution diagnosis has no real fills yet. Liquidity cannot be assessed.
- Confidence calibration is conservative but unstable (2 of 3 strategies fell outside their interval).
- The capital/risk/latch fit is unresolved (§9).

## 12. Autonomy level and the next milestone

**Current level: L2+**
- L1 (analysis without orders) and L2 (historical replay) are complete.
- L3 PAPER is running in production (old engine). The new policy is not wired into production.
- L4 DEMO is blocked.

**Next milestone (exact):**
1. The operator decides the capital/risk fit for PAPER research only. Options:
   - $10,000 at 1 % (latch risk), or
   - $10–20k at 0.5 % (survives the latch but trades rarely in 2026).
   No production change without approval.
2. Wire `decision_policy` + `failure_intel` into the daily shadow forward as **journal only**. Every forward trade is
   then diagnosed automatically; this is the OBSERVE stage of cycle 2.
3. Shadow review on **2027-03-10**:
   - E6 forward expectancy and DD;
   - SPRT vs STREAK8;
   - diagnosis-factor stability.
4. DEMO is discussed only after (3), a PROVEN strategy and operator authorization.

## 13. Operator decision (2026-12-09): virtual PAPER $10,000 at 1 % risk — implemented as a research scenario

- `xr/capital_scenario.py` (+ `tests/test_capital_scenario.py`, 4 tests): scenario **B = $10,000 at 1 %** with
  **A = $2,500 at 1 %** in parallel. Both use the production `RiskEngine.lots_for` (rounded down; below the minimum
  lot = skip) and production halts. The 15 % DD hard latch is never reset: it is recomputed from the shadow start
  on every run, so a restart reproduces it.
- `scripts/next_shadow_forward.py` writes three blocks into `shadow_status.json` every night from 2026-12-10, all
  journal only:
  - `capital_scenarios_journal_only`: A and B separately;
  - `failure_diagnosis_journal_only`: every closed shadow trade diagnosed;
  - `health_monitors_journal_only`: SPRT vs STREAK8.
- Self-test on 2026 data:

  | Scenario | Trades | Result | DD | Latch |
  |---|---|---|---|---|
  | B | 31 of 39 | +$1,437.80 | 2.7 % | not hit |
  | A | 0 of 39 | $0 (all below the minimum lot) | — | — |

  Diagnosis: 39 trades, 22 losses, 100 % normal variance. B differs from `capital_fit` by $18.07 only because of
  the path start; the trades and R values are identical.
- Note: rounding down makes the realised risk about 0.8 %, not 1 %.
- **Known risk of this choice:** at 1 % the 2014–26 history hit the 15 % latch in 2019. If the forward path does
  the same, scenario B stops for good. That is the intended safety behaviour, not something to reset.
- Production PAPER was **not** changed: it is still set to $2,500 and the pending rebase is unchanged. Moving
  production PAPER itself to $10,000 needs a separate explicit approval.
