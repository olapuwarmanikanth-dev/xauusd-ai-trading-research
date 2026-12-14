# Drawdown halt: permanent halt vs operator-reviewed conditional resume (RESEARCH ONLY, 2026-12-08)

Status: **analysis only - nothing implemented.** No code, database, risk configuration, production file or completed
experiment result was changed. Inputs were opened read-only; the analysis script is kept here as
`recovery_study_readonly.py`; raw results are in `recovery_study.json` and `train_grid.csv`.

## Method and its main limitation
- Trade streams: E2 (corrected execution, no guard, $500, fixed 0.01 lot, 745 trades) and, for robustness, E1 (old
  execution, 760 trades). E2's first five trades are identical to E3a's, so E2 is the exact "keep trading" counterfactual
  for E3a up to its trigger.
- Policies are applied by **skipping trades of a recorded stream**. In a real replay a skipped trade frees the
  one-position slot and other signals would be taken (path dependence; E1 vs E2 showed how strong that is). The numbers
  below are therefore **indicative**; a proper replay variant is required before any decision to implement.
- Daily 3 % / weekly 6 % / 4-loss-streak limits are applied identically in every variant.
- Recovery parameters were chosen on **TRAIN only (2014-2021)** from a small grid (cooldown 30/60/90 days, shadow-trade
  check on/off, probation risk cap 2 % / 3 %). Validation, OOS and forward were never used for selection.
- The "recent validated evidence" check uses the strategies' fixed-parameter lab trades exited in the 180 days before the
  review (as-of). Limitation: those parameters were fitted on the train period, so evidence inside 2014-2021 is
  in-sample; only validation/OOS/forward results are clean.
- Operator approval is modelled as "approved whenever every rule passes" (upper bound on resumes).

## 1. E3a / E3b investigation

| | E3a (DD 10 %) | E3b (DD 15 %) |
|---|---|---|
| Trigger | 2014-02-04 06:01 | 2014-07-31 17:01 |
| Trades before trigger | 5 | 38 |
| Peak -> equity at trigger | $526.56 -> $463.26 | $570.20 -> $484.19 |
| DD at trigger | 12.02 % | 15.08 % |
| Cause | 1 win (+$26.56) then 4 straight stop-outs (-$63.30) | choppy H1 2014: many 1R stops, few 2-4R wins |

**Root cause: guard size vs per-trade risk.** At a fixed 0.01 lot the agent's own stops risk a median **2.99 %**
(mean 4.26 %) of equity per trade. A 10 % guard is therefore hit after ~3.3 median losses, a 15 % guard after ~5. With
a 37 % win rate, losing streaks of that length are routine: in the uncapped E2 stream a 10 % DD episode happened
10 times and a 15 % one 7 times. The guard worked as designed; the per-trade risk is too large for the guard.

**What would have happened if trading had continued (historical evidence, not an assumption):**

| After the trigger | E3a via E2 stream | E3a via E1 stream | E3b via E2 stream | E3b via E1 stream |
|---|---|---|---|---|
| Trades missed | 740 | 755 | 708 | 723 |
| Net if continued | **+$72.78** | +$1,651.03 | +$55.45 | +$1,620.18 |
| Lowest equity on the way | **$47.45** (2021-10) | $181.70 (2021-02) | $51.05 | $171.78 |
| Max DD if continued | **95.2 %** | 78.1 % | 94.9 % | 79.1 % |
| First 12 months | +$61.75 | -$53.65 | -$77.75 | -$178.97 |
| Train 2014-21 | -$355.64 | -$103.59 | -$372.97 | -$134.44 |
| Validation 2022-23 | +$498.97 | +$315.68 | +$498.97 | +$315.68 |
| OOS 2024-25 | +$1,263.90 | +$1,638.60 | +$1,263.90 | +$1,638.60 |
| Forward 2026 | -$1,334.45 | -$199.66 | -$1,334.45 | -$199.66 |

Interpretation: continuing would have lost money for the next 7 years and come within $47 of ruin (E2 path); all of the
profit came in 2022-2025 and, on the E2 path, most of it was given back in 2026. The permanent halt cost +$73 (E2 path)
or +$1,651 (E1 path) of *eventual* profit, but in both cases only by first surviving a 78-95 % drawdown that a real
account would almost certainly not survive. **The permanent halt did not sacrifice a reliable opportunity; it avoided a
near-ruin path whose eventual payoff depended on luck of the path.**

## 2. Conditional recovery architecture (proposed, not implemented)

```
ACTIVE --(DD >= segment limit)--> HALTED --(cooldown)--> HEALTH REVIEW --all pass--> ELIGIBLE --operator--> RESUMED (probation)
   ^                                 |                       | any fail                                    |
   |                                 |                       v                                             |
   |                                 |                 stay HALTED, log reasons, next review after interval|
   +------------------ probation passed -----------------------------------------------------------------+
any time: DD from ALL-TIME peak >= hard limit  -->  HARD LATCH (never auto-resumes; existing latch kept as is)
```
- **Stage A HALTED**: no new entries; open positions keep their validated SL/TP/expiry; the DD event, equity, peak and
  time are journaled; the original latch record is never deleted or overwritten.
- **Stage B COOLDOWN**: configurable (train-selected 60-90 days); market, lab evidence and shadow (paper-tracked,
  not executed) trades keep being recorded.
- **Stage C HEALTH REVIEW** (every check must pass): cooldown done; hard all-time DD not breached; equity covers 2x
  margin plus one full stop loss; no open exposure; strategy not QUARANTINED/COOLDOWN/REJECTED; recent lab evidence
  (n >= 30, mean R > 0, PF >= 1.2, both halves positive, 180 days, as-of); optional shadow-trade check; daily/weekly
  limits not breached; spread/slippage normal; market data fresh. (Spread and data freshness are always "pass" in the
  historical data and could not be tested here.)
- **Stage D ELIGIBILITY**: all pass -> ELIGIBLE; any fail -> remain HALTED, record failed checks, next review after
  the review interval (30 days).
- **Stage E OPERATOR APPROVAL**: explicit approval file/command; journal timestamp, equity, DD from all-time peak,
  strategy states, evidence and reason. The new segment peak is set **explicitly and visibly** at resume; never a
  silent reset. No automatic resume after the hard latch.
- **After resume (probation)**: lower risk; at $500 the lot cannot go below 0.01, so "lower risk" can only mean
  **skipping trades whose actual stop risk exceeds a cap (train-selected 3 % of equity) for the first 20 trades**;
  no martingale, averaging, lot increases or recovery trades; daily/weekly limits and the hard latch stay; re-halt if
  the segment DD limit is hit again.

## 3. Comparison (indicative; skip-based; $500; identical data and costs)

| Variant (train-selected params) | Stream | Final | Net | Max DD | Ret/DD | PF | Trades | Halts / resumes | Hard latch | Train | Val | OOS | Fwd |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| No DD guard (daily/weekly/streak only) | E2 | -$13.75 | -$513.75 | 101 % | - | 0.87 | 429 | - | - | | | | |
| A permanent halt 10 % | E2 | $463.26 | -$36.74 | 12.0 % | -0.61 | 0.42 | 5 | 1/0 | - | -36.74 | 0 | 0 | 0 |
| B reviewed resume 10 % (same risk) | E2 | $390.53 | -$109.47 | 25.8 % | -0.85 | 0.45 | 18 | 2/2 | yes (2014) | -109.47 | 0 | 0 | 0 |
| C reviewed resume 10 % + probation cap 3 % | E2 | $665.70 | +$165.70 | 26.7 % | 1.24 | 1.11 | 173 | 8/8 | yes (2023) | +315.54 | -149.84 | 0 | 0 |
| A permanent halt 15 % | E2 | $440.85 | -$59.15 | 16.3 % | -0.73 | 0.31 | 8 | 1/0 | - | -59.15 | 0 | 0 | 0 |
| B reviewed resume 15 % (same risk) | E2 | $366.25 | -$133.75 | 30.4 % | -0.88 | 0.18 | 16 | 1/1 | yes (2014) | -133.75 | 0 | 0 | 0 |
| C reviewed resume 15 % + probation cap 3 % | E2 | **$1,381.99** | **+$881.99** | 24.7 % | 7.14 | 1.24 | 350 | 7/7 | no | +263.50 | +8.15 | +652.01 | -41.67 |
| No DD guard | E1 | $1,786.35 | +$1,286.35 | 88.0 % | - | 1.14 | 676 | - | - | | | | |
| A 10 % / A 15 % | E1 | $463.26 / $440.85 | -$36.74 / -$59.15 | 12.0 / 16.3 % | | | 5 / 8 | | | | | | |
| B 10 % / B 15 % | E1 | $394.80 / $364.57 | -$105.20 / -$135.43 | 25.0 / 30.8 % | | | 21 / 62 | | yes / yes | | | | |
| C 10 % / C 15 % | E1 | $485.82 / $477.17 | -$14.18 / -$22.83 | 25.7 / 28.6 % | | 0.98 / 0.98 | 98 / 174 | 5/5, 5/5 | yes / no | | | | |

Opportunity cost and post-resume losses (E2): B-10 % lost -$72.73 after its first resume and hit the hard latch
within 9 months. C-15 % skipped 143 trades that would have won (+$7,036) but also avoided losers (-$7,882): the net
effect of skipping was +$846 in its favour; losses after the first resume summed to -$3,573 against larger gains.
Recovery time from each halt to the pre-halt peak (C-15 %, E2): 198, 278, 223, 818, 581, 455 days, and one never.

**Statistical confidence**
- Monte Carlo (300 bootstraps of the E2 trade outcomes, calendar kept, same rules):

| Variant | P(net > 0) | Median final | P5 / P95 final | Median max DD | P(equity < $250) |
|---|---|---|---|---|---|
| No DD guard | 0.277 | -$6.47 | -$87.54 / $2,432.97 | 100.7 % | **0.833** |
| A 10 % | 0.353 | $460.57 | $368.17 / $741.19 | 12.4 % | 0.010 |
| B 10 % | 0.330 | $414.95 | $295.84 / $916.36 | 27.6 % | 0.017 |
| C 10 % | 0.417 | $459.19 | $345.80 / $1,223.36 | 25.7 % | 0.013 |
| A 15 % | 0.290 | $439.09 | $345.14 / $749.01 | 17.9 % | 0.010 |
| B 15 % | 0.317 | $412.67 | $245.90 / $1,223.05 | 32.4 % | 0.060 |
| C 15 % | 0.367 | $429.42 | $311.19 / $1,135.57 | 30.8 % | 0.017 |

- Random-resume benchmark (same number of post-halt trades taken at random, 2,000 draws, E2): p(random >= policy) =
  0.674 (B-10), 0.712 (B-15), 0.357 (C-10), **0.086 (C-15)**. None reaches p < 0.05.

## 4. Findings
1. Every DD guard variant protects survival dramatically: P(equity < $250) falls from 83 % (no guard) to 1-6 %.
2. **B (resume at the same risk) is worse than permanent halt** on every stream, in training and in Monte Carlo:
   more loss, about double the drawdown, and it runs into the hard latch quickly. Reject B.
3. **C (resume with a probation risk cap) looks attractive on the E2 path** (+$882, PF 1.24, positive OOS), but
   - it **flips to a loss on the E1 path** (-$23), i.e. it is not path-robust;
   - Monte Carlo median final is below $500 for every variant (no variant has positive expected value on this stream);
   - the random benchmark is not significant (best p = 0.086);
   - most of its benefit comes from the 3 % risk cap skipping large-stop trades, not from the resume logic itself.
4. A recovery mechanism **cannot create an edge**; it only decides which trades of a near-zero-edge stream
   (E2: PF 1.003, random p = 0.42) are taken. The real problems are (a) no proven edge in the full 19-strategy universe
   and (b) per-trade risk of ~3-4 % at 0.01 lot on $500.

## 5. Recommendation (for operator approval)
- **Do not implement conditional resume as a profit feature now.** There is no statistical evidence that it improves
  net profit (MC P(net > 0) <= 0.42 for every variant; random benchmark p >= 0.086; sign flips between paths).
- **Reject variant B** (resume at unchanged risk).
- **Keep variant C's architecture as a candidate**, to be tested as a proper replay variant **only on a strategy set
  that first shows an edge** (E6 approved selection) and with risk-% sizing on an account size where 0.5-1 % risk is
  actually achievable at the 0.01 minimum lot. Keep the hard latch (25 % / 30 % from the all-time peak) that never
  auto-resumes and the operator approval step.
- Treat the **per-trade risk cap** (skip trades whose stop risks > X % of equity) as its own experiment: it is the
  ingredient that helped C, it is a pure risk reduction (never weakens a control), and it must be validated on its own
  with train-only selection.
- The existing production guard, latches and settings stay exactly as they are; DEMO execution stays OFF.

## 6. Risks and limitations
- Skip-based approximation (path dependence) - the largest limitation; numbers may change in a full replay.
- Lab-evidence check is in-sample inside 2014-2021 (parameters fitted there).
- Spread/slippage and data-freshness review checks cannot be tested on clean historical data.
- Operator approval modelled as automatic when rules pass (upper bound on resumes).
- Small grid, but 36 combinations were still tried on train: the selected C parameters carry selection bias.
- $500 with a 0.01 minimum lot cannot express "lower risk" by lot size; only by skipping trades.
