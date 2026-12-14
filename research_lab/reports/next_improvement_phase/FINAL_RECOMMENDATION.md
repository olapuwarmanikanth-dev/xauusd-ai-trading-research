# Final recommendation (NEXT phase, research copy; 2026-12-09)

## Bottom line
- **Zero strategies passed the full statistical proof. The agent has no statistically proven edge yet.**
- NO_TRADE remains the correct live state. Production was not changed.
- **Best-supported candidate:** E6, i.e. `ema_stack_pullback H4`, `ema_pullback H4` and `atr_breakout H4`, chosen
  ex-ante.
  - Positive in validation and OOS.
  - Holds on never-seen 2004–2013 data (t 3.18, 8/10 years).
  - Its agent replay is not significant (p 0.14), its replay DD is about 50 % at 0.01 lot, and forward 2026 is
    negative in the replay (−$238).

## What to keep
1. The corrected BUY/SELL execution reference (ask for BUY, bid for SELL). Every exit reconciles.
2. The account DD guard and the manual-resume latch, unchanged. Never resume silently.
3. RiskEngine risk-% sizing with fail-closed rejection below the minimum lot.
4. One position, or at most 3 legs only with a total open-risk (heat) cap. No martingale, no averaging down, no
   unlimited stacking.

## What not to do (evidence)
- **Stacking every setup** (the operator scenario):
  - STACK_ALL died in 2022.
  - STACK_SAME reached a 90 % DD.
  - Unlimited same-direction adding reached 69 open positions and a worst-case stop-out.
- **Closing at end of day or flipping on an opposite signal** killed the edge.
- **Promoting** adx_momentum, trend_rider or trendline_break: they failed the never-seen period.
- **Regime cells as a filter:** they failed on lab validation and forward.
- **A meta-label filter:** the production regime lab already showed it adds nothing.

## What blocks DEMO readiness
1. **No proven edge:** the benchmark p for E6 is 0.14, above 0.05.
2. **Risk at $500:** an H4 stop of about $17/oz × 0.01 lot ≈ 3 % of the account per trade, which is 3× the 1 % rule.
   - 1 % sizing makes the strategies untradeable (E4a: 1 trade in 13 years).
   - The fix is tighter-stop entries (training T2, M5/M1 trigger with $5–8 stops, still unproven) or a larger
     account.
3. **Replay DD:** 50 % for E6 and 28.5 % for E5b, against the target of ≤ 25 % at the chosen risk.
4. **Forward 2026 in the replay:** negative for E6. The lab trades are positive in 2026, so the agent replay path and
   the lab trades disagree.

## Self-correcting agent: proposed loop (design only, nothing implemented)
1. **Monthly, walk-forward.** Re-score each strategy on an expanding window that ends before the month being
   predicted.
   - Same proof checks, plus the never-seen 2004–13 check, plus cost stress.
2. **Promote** a change only if it beats the current champion on the walk-forward window AND keeps DD ≤ limit AND
   passes the random benchmark.
   - It runs in shadow mode for at least 3 months before going live on DEMO.
3. **Demote / quarantine** on rolling-window failure (existing quarantine: Q → C → R).
   - Recovery needs re-validation and operator approval.
4. **Never automatic:**
   - raising risk %;
   - loosening the DD guard;
   - resetting the latch;
   - adding legs above 3;
   - changing the heat cap upward.
   These need operator approval. The agent can only make risk stricter by itself.
5. **Audit:** every decision is logged (champion, challenger, metrics, data window), and the previous version can
   always be restored (rollback).

## Pre-registered next tests (decided now, before seeing results)
1. E6 agent replay with MAX3 + 5 % heat cap (X chosen on train), at 0.01, $500, same costs. Pass = benchmark
   p < 0.05 and replay DD ≤ 35 %.
2. A forward shadow run of E6 on live DEMO data with **no orders**, signals logged only, for 3 months.
3. ema_stack_pullback + atr_breakout as a 2-strategy set.
   - It was chosen after seeing 2004–13, so it is tested only on forward data from 2026-12-10.
   - On past data it is a hypothesis, not evidence.

## Update 2026-12-09: pre-registered test results
- **E7 (E6 + MAX3 + heat 5 %, full agent replay):** $961.46, DD 37.2 %, benchmark p 0.09. **FAILS** (needs p < 0.05
  and DD ≤ 35 %).
  - The 8-loss quarantine locked 2 of the 3 strategies by 2016–17.
  - See `experiments/E7_e6_max3_heat5/E7_REPORT.md`.
- **Self-review loop (walk-forward):** naive monthly re-pick DD 86 % vs static E6 32 %. Rejected. See
  `self_review_loop/SELF_REVIEW_REPORT.md`.
- **Shadow forward:** running from 2026-12-10, review 2027-03-10 (`shadow_forward/`).
- **Live state:** still NO_TRADE. Still zero proven strategies.
