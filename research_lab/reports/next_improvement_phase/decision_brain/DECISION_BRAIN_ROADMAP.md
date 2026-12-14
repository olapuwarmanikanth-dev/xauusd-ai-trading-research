# Autonomous XAUUSD Decision Brain — audit, implementation and roadmap (research copy, 2026-12-09)

Scope: research copy `XAUUSD_AI_RESEARCH_NEXT` only. LIVE_TRADING=false, DEMO_EXECUTION=false, no broker orders,
production PAPER unchanged by this work, no package installs. Nothing here is a profitability claim.

## 1. Audit of existing components (no audit repeated — status only)

| Brain layer | Existing (reusable) | Status | Gap / issue |
|---|---|---|---|
| Market intelligence | `agents/decision_engine.py` C0–C4 (as-of H4 regime, D1 bias, H1/M15 price action, liquidity zones, events, intermarket) ; `agents/regime_lab.py` | supported, as-of safe (`AsOfStore`) | regime is a label, not proven predictive (vol-skip failed on 2004-13) |
| Strategy selection | `DecisionEngine.eligible/calibrated` (C5: best calibrated exp R, train+validation cell) | supported | calibration cells are small; 0 strategies PROVEN; E6 = best candidate only |
| Decision (BUY/SELL/WAIT) | C6–C10 wait reasons, `_finish` record | supported; WAIT is a full decision | no expected-net-R gate, no data-integrity gate → **added (G1/G2)** |
| Risk & execution | `xr/risk.py RiskEngine.approve` (final authority, 1 % hard cap, 1 position, below-min-lot → reject, spread, news, margin, halts), `check_fill` slippage limit | supported, deterministic | min-lot rejection makes the $2,500 / 1 % account untradeable for E6 in 2026 (§5) |
| Execution quality | `TraderAgent.execution_health` (24 h counts of failed orders / slippage breaches) | incomplete | no fills-vs-model comparison, no rolling auto-block → **added `ExecutionQuality` (G3)**; no real fills exist yet |
| Trade management | `TraderAgent.manage` (invalidation exit only if validated), `expire_due` (max-hold), `do_reconcile`, uncertain-order handling, `emergency_flatten` | supported | no SL widening exists (good); trailing / partial rules are untested → stay off |
| Strategy health | `HealthAgent` Q1–Q4/W1, `LifecycleHealth` quarantine → cooldown → revalidation | supported but **Q2 (8-loss streak) is statistically unsound** | s1/s1b: STREAK8 false-quarantine rate 0.89; replaced in research by SPRT α 1 % (**added, journal only**) |
| Post-mortem | s3 study (one-off) | incomplete | **added `classify_trade`** (labels only, never auto-converted to rules) |
| Volatility | s5 / s5b studies | researched | neither skip nor half-size activates (fails 2004-13 and 2/4 periods) |
| Data integrity | production Doctor `check_data_integrity` (files), `TraderAgent.data_freshness` | supported (files + freshness) | no per-decision bar check → **added G1** |
| Journal | SQLite `decisions` table | supported | rows are editable → **added hash-chained `DecisionJournal`** |
| Duplicated | `TraderAgent.data_freshness` vs G1 (G1 is stricter, per decision); `execution_health` vs G3 (G3 compares with the model) | keep both; G1/G3 are research layers |
| Unsafe | none found that can widen a stop, add a leg or raise risk automatically | — |

## 2. What was implemented (research copy)

| File | Content | Tests |
|---|---|---|
| `agents/statistical_health.py` | Wald SPRT (α 1 %, β 20 %, R clipped [-1.5, 6], sticky DECAY, NOT_TESTABLE when edge < 0.05R), `streak_rule` (8-loss control), `baseline` | `tests/test_statistical_health.py` 6 |
| `xr/decision_gates.py` | G1 `data_integrity_gate`, G2 `expected_net_r` (only live costs above the model — lab R is already net of model costs), G3 `ExecutionQuality` (+`Fill`), `apply_gates` (can only turn BUY/SELL into WAIT; disabled = identical record), `classify_trade` (WIN / EXECUTION_FAILURE / INVALID_THESIS / POOR_ENTRY / REGIME_CHANGE / STOP_TARGET_EFFECT / NORMAL_VARIANCE), `DecisionJournal` (sha256-chained JSONL, `verify()`) | `tests/test_decision_gates.py` 16 |
| `scripts/next_shadow_forward.py` | + `health_monitors()` — SPRT α 1 % vs STREAK8 per E6 strategy, **journal only** | self-test 2025-01→now |
| `decision_brain/parity_check.py` | old engine vs gated engine on identical as-of inputs | see §3 |
| `decision_brain/postmortem_apply.py` | classifier on 3,277 E6 lab trades | see §4 |

Backups: `backups/2026-12-09_brain_modules/` (decision_engine.py, next_shadow_forward.py before edit).
Defaults: gates `enabled=False`. Nothing in `DecisionEngine`, `RiskEngine` or `TraderAgent` was modified.

## 3. Parity (old vs new decisions on identical inputs)

`parity_check.py`: every H4 close 2024-07-01 → 2026-12-01 (3,747 as-of decisions), E6 candidates injected from the
frozen snapshot (UNPROVEN, paper mode), $2,500 risk state, throw-away DB, no orders. Runs 1–2 (archived in
`run1_mode_research/`, `run2_mode_paper_tempdb/`) gave only WAITs because the temp DB holds no RegimeLab candidates
(my set-up error, not an engine fault) — run 3 is the valid one.

| Check | Result |
|---|---|
| gates OFF → record identical to old engine | **3,747 / 3,747** |
| a gate turned WAIT into a trade | **0** |
| old engine actions | WAIT 3,509 · BUY 146 · SELL 92 |
| gates ON actions | WAIT 3,615 · BUY 85 · SELL 47 (106 trades → WAIT) |
| G1 blocks (after the holiday fix) | 13, all real data holes (e.g. 2025-07-03 00:00–09:00) |
| journal hash chain | verified 3,747 lines |

G1 was corrected twice during this check: US-holiday early closes, Good Friday and Christmas/New Year were first
flagged as gaps (false WAITs) → closure rules added + tests; a non-unique-index crash was also fixed.

**G2 outcome check (`g2_outcome_check.py`, pre-stated rule):** of 205 engine trades matched to lab outcomes, the 93
that G2 rejected had mean **+0.682R**, the 112 it kept **+0.350R** → G2 fed by the regime-cell calibration is
**harmful (useful = False) — NOT adopted.** The cell calibration (`DecisionEngine.calibrated`, train+validation
cells) does not predict out of sample; it is also what C5 uses to choose between duplicate signals, so C5's choice
is unproven too. The G2 cost arithmetic itself is sound; it may only be fed a strategy-level expectancy (not a cell)
plus the live extra costs.
Note: the research copy runs `evidence_mode = true` (0.01 lot always), so this parity does not show the §5 capital
rejections; production now runs real 1 %.

## 4. Learning results (operator's 5 skills)

**Statistical health (Option B).** s1b, pre-registered: SPRT α 1 % kept 1,722R of 1,836R (1 false stop) on the 2014-26
set and 100 % on the second set; STREAK8 kept 211R (10 false quarantines). Synthetic: false-stop rate 0.003 vs 0.888.
**But** detection power of a real decay within 200 trades is only 6 % (median delay 148 trades) → PASS = False.
Conclusion: a 0.15–0.3R edge cannot be monitored quickly by any test; protection must come from the account DD
latches (unchanged). SPRT runs beside STREAK8 in the shadow journal; production Q2 is NOT removed.
Shadow self-test (2025-01→now): STREAK8 would have quarantined ema_pullback at its 23rd trade and ema_stack_pullback at
its 71st; SPRT stayed MONITOR for all three (LLR -0.51 / 0.08 / 0.47).

**Volatility.** s5b at $2,500 / 1 %: SKIP_HIGH whole-period $3,632.64 (DD 17.7 %) vs BASE $2,987.50 (18.8 %) but
better in only 2 of 4 periods and worse on never-seen 2004-13; HALF_HIGH $2,628.65 (14.0 %), 2/4. Opportunity cost
of skipping high vol = $1,180.52 of BASE profit. **Not activated**; forward-logged only.

**Post-mortem** (3,277 E6 lab trades, 2,029 losses): NORMAL_VARIANCE 1,399 (69 %), STOP_TARGET_EFFECT 476 (23 %; was
≥ +1R before reversing), INVALID_THESIS 140 (7 %; entered against the as-of H4 regime), POOR_ENTRY 14 (0.7 %).
Shares are the same in train (2014-21) and 2022-26 → no drift. Gaps: no exit-regime column (REGIME_CHANGE cannot be
labelled on lab data) and no real fills (EXECUTION_FAILURE cannot occur). No rule is derived from this automatically;
the 23 % "was +1R" group is a candidate for a pre-registered exit study, nothing more.

**Execution quality.** No real DEMO fills exist anywhere. Live spreads average $0.29 vs model $0.20–0.24 — immaterial
for E6 H4 stops ($20–$70), material for scalping. G3 is built and tested but reports NO_EVIDENCE until ≥ 10 fills.

## 5. CRITICAL: the $2,500 / 1 % production paper account cannot take E6 trades at today's gold price

E6 risk of 0.01 lot at the strategy's own stop (median by year; share of trades that fit $25 = 1 % of $2,500):

| Year | Median $ / 0.01 lot | Fit $25 (1 % of $2,500) | Fit $50 ($5,000) | Fit $100 ($10,000) |
|---|---|---|---|---|
| 2014–19 | ~$9–14 | ~100 % | — | — |
| 2020 | $19 | 83 % | — | — |
| 2022 | $17.1 | 89 % | — | — |
| 2023 | $18.4 | 97 % | — | — |
| 2024 | $22.9 | 67 % | — | — |
| 2025 | $39.0 (p90 $64.9) | **13 %** | 70 % | 99 % |
| 2026 | $72.0 (p90 $116.1) | **0 %** | 5 % | 85 % |

The RiskEngine correctly rejects these (`below_min_lot_for_risk`) — it never rounds up. So at $2,500 the agent will
say WAIT on almost every E6 signal in 2026. This is correct, safe behaviour, but it means the paper forward test will
produce almost no evidence. **Operator decision required** (no automatic change):
(a) virtual paper capital ≈ $10,000 at 1 % (85 % fit in 2026; same % risk, larger $ per trade);
(b) keep $2,500 and accept NO_TRADE (no evidence will accumulate);
(c) research a lower-timeframe entry with a tighter stop for the same H4 thesis (new strategy → full validation).
Recommendation as trader: (a) for PAPER only, because the risk *percentage* stays 1 % and no real money is involved;
never for a real account without new approval.

## 6. Autonomy levels — where the agent stands

| Level | Meaning | Status |
|---|---|---|
| L1 analysis, no orders | decision records with evidence, WAIT reasons | **ready** (engine + gates + journal) |
| L2 historical replay | as-of replay, parity, studies | **ready** (E1–E7, parity_check) |
| L3 PAPER | production paper trader running (SimBroker) | running; capital fit blocks E6 (§5) |
| L4 DEMO | broker orders on the MT5 demo | **blocked** — gates below |
| L5 live | only with explicit authorization | not in scope |

DEMO (L4) blockers: (1) 0 strategies PROVEN — E6 benchmark p 0.09, not significant; (2) shadow forward review not
done (2027-03-10); (3) capital fit (§5); (4) no fills → G3 cannot verify execution; (5) operator authorization.

## 7. Roadmap per component

| # | Component | Reusable | Missing | Code change | Tests | Parity need | Risk | Runtime | Evidence for next level |
|---|---|---|---|---|---|---|---|---|---|
| 1 | Data integrity | Doctor check, data_freshness | per-decision gate | wire `data_integrity_gate` into `DecisionEngine.decide` behind `[gates] enabled` | done (3) | gates-off identical | false WAIT on broker holidays | < 5 ms | 3 months shadow with 0 false G1 blocks on clean days |
| 2 | Expected net R | costs config, strategy-level lab exp R | a predictive expectancy input | feed STRATEGY-level exp R (not the regime cell — cell input failed OOS: rejected +0.68R vs kept +0.35R) + live spread | done (2) | done (3,747) | wrong input removes good trades | negligible | re-run g2_outcome_check with the strategy-level input; adopt only if rejected mean R ≤ 0 |
| 3 | Strategy selection | C5 | PROVEN status | none until a strategy passes OOS + forward | existing | — | over-fitting if re-picked often (self-review rejected) | — | shadow review 2027-03-10 |
| 4 | Health | HealthAgent, Lifecycle, SPRT | SPRT in production | keep STREAK8 + SPRT side by side in journal; production change only after forward evidence + approval | done (6) | shadow journal | low power → rely on DD latches | negligible | 3 months forward: SPRT vs STREAK8 disagreements logged |
| 5 | Post-mortem | classify_trade | exit-regime column, real fills | add exit-regime to replay output; label paper trades nightly | done (7) | — | label ≠ cause | negligible | 50+ paper/demo losses labelled |
| 6 | Execution quality | ExecutionQuality, check_fill | fills | journal every paper/demo fill; enable G3 at L4 | done (3) | — | false block on news spikes | negligible | ≥ 20 demo fills vs model |
| 7 | Trade management | manage, expire_due, reconcile | tested trailing/partial | none (untested rules stay off) | existing | — | — | — | pre-registered exit study (23 % "was +1R") |
| 8 | Capital / sizing | RiskEngine min-lot reject | — | operator choice §5 | existing | — | — | — | decision on §5 |

## 8. Final answer

- **The agent can decide now:** market state, candidate strategy (best calibrated, as-of), BUY/SELL/WAIT with full
  evidence, entry/SL/TP/size through the RiskEngine, rejection on data problems (G1), live costs that eat the edge (G2 — cost arithmetic only; the regime-cell expectancy input failed OOS),
  bad execution (G3, once fills exist), and a tamper-evident journal of every decision.
- **It cannot (yet):** prove any edge; choose between strategies by regime cell (cell calibration failed OOS); detect decay of a small edge quickly (no test can); judge execution without
  fills; trade E6 at $2,500 / 1 % in 2026; manage exits beyond validated max-hold / invalidation.
- **Edge:** 0 strategies proven. E6 (ema_stack_pullback H4, ema_pullback H4, atr_breakout H4) is the best candidate:
  never-seen 2004-13 exp R 0.116 (t 3.18, 8/10 years positive), but the multi-position benchmark p = 0.09.
- **Blocks DEMO:** §6 list.
- **Exact next milestone:** operator decides §5 → shadow forward (with SPRT/STREAK8 journal) runs daily until the
  pre-registered review on **2027-03-10**; if E6 passes (positive expectancy, DD ≤ 25 %), propose wiring G1/G2 into the
  production decision engine (separate reviewed change) and only then discuss L4 DEMO.
