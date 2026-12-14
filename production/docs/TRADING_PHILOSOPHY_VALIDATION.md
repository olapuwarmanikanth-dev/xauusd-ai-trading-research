# Trading philosophy validation (AUDIT ONLY)

**Date:** 2026-12-07, 18:09 UTC.

**What was not changed:** strategies, historical results, risk limits, execution settings and knowledge files. No broker order was sent. LIVE_TRADING=false. DEMO_EXECUTION=false.

**How the numbers were produced:** every figure below comes either from the project's own stored results or from a read-only re-evaluation script. The script read the regime-lab trade files, the H1/M1 store and `xr/exits.apply`, and wrote only to a temporary folder. Nothing was optimised, and OOS was only reported, never used to choose anything.

## 0. Philosophy under test

> Enter only on well-supported analysis. Exit early **only** when reliable evidence invalidates the thesis. There is no universal early exit.

**Short verdict:**

- **Entry side:** consistent with the philosophy. Entries happen at completed-bar closes, deviations are small, and stale signals are no longer chased (fixed today).
- **Exit side:** NOT consistent with the philosophy. Two exits differ from the validated behaviour:
  1. The early "invalidation" exit used live is **not supported by the evidence**, even for the two strategies where it was accepted.
  2. The validated **time exit (`max_hold`) is missing from the live path**.

## 1. Entry precision

| Question | Finding | Evidence |
|---|---|---|
| Order type | **Simulated market order.** PAPER fills at ask (BUY) or bid (SELL) plus random slippage up to 2 × `slippage_entry` (seeded). DemoBroker supports market orders only; limit and stop orders are refused. | `xr/broker.SimBroker.submit`, `execution/demo_broker.submit` |
| Planned entry preserved? | Plan `entry` = the decision price (last M1 close). The fill is compared with it by `RiskEngine.check_fill`; a breach is closed at once (`slippage_guard`). | `TraderAgent.execute` |
| Stop / target preserved? | Yes. Stop and target come straight from the strategy signal, computed at the signal close (`close ∓ sl_atr × ATR`, target from `rr`). They are not recomputed from the fill price. E2E test: stop identical to the backtest (4542.76 = 4542.76). | `tests/test_e2e_pipeline.py` |
| Completed candles vs intrabar | **Completed candles only.** `AsOfStore` hides every bar that has not closed. The decision runs at the first M15 cycle after the close. | `agents/decision_engine.AsOfStore` |
| Waiting for an entry zone | **No.** There is no limit or pullback entry. The strategies are validated as "enter at the close", so a market order at the close is the faithful implementation. `chase_atr = 0.3` blocks a plan whose price is more than 0.3 × ATR(H1) away from the last H1 close. Note that this is the last H1 close, not the signal-TF close. | DecisionEngine C-rules |
| Stale signals | **FIXED 2026-12-07.** An H4 signal used to stay "current" for 4 h, so the engine could enter up to 4 h late. It is now tradable only within 20 min of the close; otherwise WAIT. | PAPER_HARDENING_REPORT #5 |

### Planned (live path) vs actual (backtest) entry

Method: a live decision about 1 min after the close at the M1 close, plus the spread for BUY, compared with the backtest entry, for up to the last 300 trades since 2024-06 (read-only).

| Strategy | n | Median deviation $ | p90 \|dev\| $ | Median dev R | p90 \|dev\| R | Median stop $ |
|---|---|---|---|---|---|---|
| dual_thrust M15 | 40 | −0.52 | 6.53 | −0.039 | 0.186 | 16.28 |
| ema_stack_pullback H4 | 123 | −0.22 | 1.95 | −0.006 | 0.046 | 33.91 |
| triangle_breakout H1 | 210 | +0.12 | 4.08 | +0.004 | 0.121 | 27.32 |
| rsi_reversion H4 | 300 | +0.02 | 4.17 | +0.001 | 0.081 | 45.64 |
| bos_choch H4 | 178 | −0.14 | 3.54 | −0.003 | 0.044 | 58.56 |
| ichimoku H4 | 76 | +0.04 | 4.76 | +0.001 | 0.064 | 66.32 |

(+ means the live entry is worse than the backtest.)

**Live and E2E examples:**

| Case | Planned entry | Actual / reference | Difference |
|---|---|---|---|
| E2E ema_stack BUY 2026-08-27 | 4614.89 | backtest 4615.65 | −0.76 |
| E2E SELL 2026-11-03 | 3932.74 | backtest 3932.68 | +0.06 |
| First live paper trade, 18:02 UTC | 3750.90 | fill 3750.81 | 0.09 adverse |

**Conclusion:** entry precision is good. The median deviation is about 0, and the 90th percentile is below 0.05 R on the H4 strategies. The M15 strategy has small stops, so its p90 is 0.19 R; that strategy is the most sensitive to entry timing.

## 2. Invalidation detection: what exists

| Evidence type | Implemented as a live exit? | Where / notes |
|---|---|---|
| H1 close at or beyond −0.5 R ("invalidation") | **Yes**, only for strategies with an ACCEPTED rule (bos_choch H4, ichimoku H4) | `TraderAgent.manage` |
| Opposite MSS (H1) | No. Studied, REJECTED for all six | `xr/exits.py`, `knowledge/exit_rules.json` |
| Momentum fade (RSI 50 cross after +1 R) | No. Studied, REJECTED | same |
| Time exit (no +0.5 R within 24 h) | No. Studied, REJECTED | same |
| Failed BOS / CHOCH, failed breakout | **Not implemented as exits.** Price-action features exist (`xr/price_action`) and are used only for entry context | – |
| Trend loss / regime change | **Not an exit.** The regime is used only at entry (scenario, C-rules) | `xr/regime` |
| Thesis "invalid" flag | **No explicit thesis object** is stored with the position. The plan stores the strategy, regime and confidence, but no invalidation condition | `orders.detail_json` |
| News | Blocks entries (±60 min). It never exits an open position | DecisionEngine C1, RiskEngine |

## 3. Per-strategy evaluation (no optimisation; OOS reported only)

### 3a. Base strategy

| Strategy | Trades tr / val / OOS / fwd | Exp R val | Exp R OOS | 95 % CI OOS (bootstrap) | OOS at +$0.30 / +$0.60 spread | Nested WF test years (exp R) | Final WF OOS | DSR | Edge proof |
|---|---|---|---|---|---|---|---|---|---|
| dual_thrust M15 | 172 / 39 / 37 / 12 | 0.051 | 0.235 | [−0.18, 0.68] | 0.212 / 0.189 | 0.14, 0.22, –, 0.12, –, – | flat (0 trades) | 0.008 | stopped at base_validation; too few trades |
| ema_stack_pullback H4 | 473 / 122 / 112 / 35 | 0.396 | 0.720 | [0.41, 1.04] | 0.709 / 0.697 | 0.08, −0.44, –, −0.21, 0.37, −0.16 | 0.338 (181) | 0.012 | stopped at base_validation |
| triangle_breakout H1 | 667 / 168 / 173 / 78 | 0.092 | 0.312 | [0.04, 0.58] | 0.291 / 0.270 | 0.02, −0.06, –, 0.02, 0.04, 0.21 | 0.018 (251) | 0.000 | stopped at base_validation |
| rsi_reversion H4 | 1068 / 266 / 274 / 121 | 0.139 | 0.261 | [0.03, 0.50] | 0.248 / 0.235 | –, −0.15, 0.18, –, –, 0.14 | 0.243 (551) | 0.000 | stopped at base_validation; forward 0.001 |
| bos_choch H4 | 541 / 148 / 147 / 59 | 0.062 | 0.184 | [−0.04, 0.41] | 0.177 / 0.169 | 0.22, –, 0.22, 0.02, 0.22, 0.11 | 0.015 (240) | 0.000 | stopped at base_validation |
| ichimoku H4 | 261 / 66 / 58 / 31 | 0.091 | 0.229 | [−0.15, 0.62] | 0.221 / 0.213 | no WF run | – | 0.000 | stopped at base_validation |

**Reading:**

- Spread stress hardly matters, because stops are wide.
- Uncertainty matters a lot. Three of the six have an OOS CI that includes 0.
- The deflated Sharpe ratios are about 0 after 4,300 trials.
- The nested walk-forward does not reproduce the edge year after year.
- **No strategy is proven.** This matches `knowledge/edge_proof.json` (`proven: []`).

### 3b. Early "invalidation" exit vs holding to the original exit

The rule exits at the first H1 close at or beyond −0.5 R. Exit cost is $0.30. "Diff" is the per-trade change in R.

| Strategy | Recorded verdict | Fired on % of trades | Exp R tr / val / OOS (with rule) | Diff train+val, mean [95 % CI] | Diff OOS [95 % CI] | Years better | Cut trades that would have WON | R saved on losers / R lost on winners | Val exp at exit cost $0.60 / $1.00 |
|---|---|---|---|---|---|---|---|---|---|
| dual_thrust M15 | REJECTED | 31.5 % | 0.075 / −0.064 / 0.192 | −0.084 [−0.157, −0.021] | [−0.16, 0.06] | 2/13 | 23 % | +8.7 / −28.3 | −0.076 / −0.092 |
| ema_stack_pullback H4 | REJECTED | 54.6 % | 0.214 / 0.255 / 0.574 | −0.133 [−0.208, −0.061] | [−0.33, 0.02] | 3/13 | 19 % | +108.9 / −199.8 | 0.244 / 0.229 |
| triangle_breakout H1 | REJECTED | 40.0 % | 0.111 / 0.070 / 0.252 | −0.009 [−0.050, 0.029] | [−0.20, 0.06] | 4/13 | 14 % | +115.2 / −141.0 | 0.055 / 0.035 |
| rsi_reversion H4 | REJECTED | 64.4 % | 0.011 / 0.019 / 0.200 | −0.104 [−0.164, −0.047] | [−0.20, 0.06] | 2/13 | 15 % | +348.5 / −533.0 | 0.006 / −0.013 |
| **bos_choch H4** | **ACCEPTED (live)** | 61.9 % | 0.032 / 0.069 / 0.224 | **−0.063 [−0.121, −0.010]** | [−0.07, 0.13] | 4/13 | 20 % | +143.3 / −190.1 | 0.061 / 0.051 |
| **ichimoku H4** | **ACCEPTED (live)** | 61.8 % | 0.041 / 0.094 / 0.283 | **−0.081 [−0.165, −0.006]** | [−0.10, 0.17] | 5/13 | 21 % | +62.4 / −91.4 | 0.086 / 0.075 |

**Findings:**

1. On TRAIN + VALIDATION the early exit **lowers** expectancy for all six strategies. The 95 % CI is entirely below 0 for five of them, including both ACCEPTED ones.
2. It helps in at most 5 of 13 years.
3. Every strategy loses more R by cutting trades that would have recovered than it saves on true losers. About 1 in 5 of the cut trades would have reached the target.
4. The two ACCEPTED verdicts rest on a tiny validation gain (+0.007 R and +0.003 R) plus an OOS gain. The acceptance rule in `xr/exits.study` requires improvement on **validation AND OOS**. OOS is therefore used as a **selection gate**, so it is no longer untouched. The rule also ignores train, where expectancy fell from 0.115 to 0.032 (bos_choch) and from 0.143 to 0.041 (ichimoku).
5. The −0.5 R H1-close rule is a price-based stop-tightening, not thesis evidence. It cannot tell "the idea is wrong" from "normal noise before the move". The data says the strategies need that room.

**Conclusion:** the evidence does not support the live invalidation exit for bos_choch H4 or ichimoku H4. This matches the operator's philosophy that there is no universal early exit. The rule was **not changed** in this audit. See recommendation R2.

## 4. Exit classification (A thesis / B emergency risk / C profit protection / D normal)

| Class | Mechanism today | Live? | Authority |
|---|---|---|---|
| **A thesis invalidation** | H1-close −0.5 R rule (bos_choch, ichimoku) | Yes, but not supported by the data (§3b) | TraderAgent.manage → broker.close |
| A | opposite MSS, momentum fade, failed BOS/breakout, regime change | No (rejected or not built) | – |
| **B emergency risk** | Initial SL (resting, never widened) | Yes, always | Broker / SimBroker; RiskEngine requires it |
| B | EMERGENCY_STOP flatten; slippage_guard close after a bad fill | Yes | Operator file / RiskEngine.check_fill |
| B | Gap with an open position → entries blocked (position kept) | Yes | TraderAgent |
| B | Pre-news flattening | **No.** News only blocks entries | – |
| **C profit protection** | Breakeven / trailing / partial (`be_r`, `trail_r`, `partial_r` in xr/engine) | **No.** Off in every validated strategy, and the live path has no code for it | – |
| **D normal** | Take-profit (resting) | Yes | Broker |
| **D normal** | **Time expiry after `max_hold` bars (validated "EXPIRE" exit)** | **NO. MISSING in the live path** | – |

**CRITICAL finding (D):** the backtest closes a trade after `max_hold` bars (`xr/engine.py`, reason EXPIRE). The live path drops `Order.expire`: `DecisionEngine.signals` keeps only side, stop and target, and nothing in `TraderAgent.manage` closes on time. In the backtests, between 10 % and 55 % of trades left by a non-SL/TP exit (mostly EXPIRE), with a positive average R:

| Strategy | SL / TP / other exits | Mean R of "other" exits |
|---|---|---|
| dual_thrust M15 | 32 / 13 / 55 % | 0.32 |
| ema_stack_pullback H4 | 54 / 32 / 14 % | 0.75 |
| triangle_breakout H1 | 55 / 13 / 32 % | 0.79 |
| rsi_reversion H4 | 70 / 20 / 10 % | 1.36 |
| bos_choch H4 | 48 / 16 / 36 % | 0.63 |
| ichimoku H4 | 46 / 5 / 49 % | 0.87 |

Live positions are therefore held until SL or TP, which is a **different, unvalidated strategy**. Paper results will not measure what was validated. The trade opened today (asian_range_breakout H4) is affected too.

The RiskEngine keeps final authority over entries. It never forces or blocks an exit, and no exit can widen a stop.

## 5. Monitoring frequency

- **Decision cycle:** once per M15 close, at about 1–2 min after the close.
- **SL / TP:**
  - PAPER: checked on every M1 bar, adverse extreme first (conservative).
  - DEMO (future): resting broker orders, filled at broker tick level.
  - **Tick-level monitoring is not claimed and not needed** for SL/TP.
- **Thesis exits:** defined on H1 closes and checked in the next M15 cycle, at most about 15 min after the H1 close. This matches the study's H1-close granularity. The live exit price can differ from the study's H1-close price by those minutes; this is not measured.
- **Sufficiency:**
  - Enough for the H1/H4 strategies, whose median holding time is 20–176 h.
  - Marginal for dual_thrust M15 (median hold 16.5 h, median stop $16), where a 15-min lag is about 1 % of the hold.
  - Not sufficient for anything that needs intrabar reaction, such as news spikes. Those are covered only by the resting SL.
- **Restart gaps:** M1 replay restores the SL/TP path after downtime. A gap of more than 3 h of market time blocks entries.

## 6. Gaps and recommendations (not implemented; each needs operator approval)

| # | Severity | Recommendation |
|---|---|---|
| R1 | **CRITICAL** | Implement the validated `max_hold` time expiry in the live path: carry `Order.expire` into the plan and the order, and close at the first cycle after expiry. Without it, PAPER does not test the validated strategies. |
| R2 | HIGH | Stop applying the −0.5 R invalidation exit to bos_choch H4 and ichimoku H4. This means re-marking `knowledge/exit_rules.json` through a new study run. The train+val CI is below 0 for both, and acceptance used OOS as a gate. |
| R3 | HIGH | Change the exit-rule acceptance criterion to:<br>• pre-registered;<br>• improvement on train AND validation, with a paired bootstrap CI above 0;<br>• OOS reported once, never a gate. |
| R4 | MEDIUM | If thesis exits are wanted, build them as **evidence events**, not price levels: e.g. an opposite H4 BOS beyond the signal swing, or a failed breakout (close back inside the range within N bars). Validate each per strategy under R3. Store the invalidation condition with each order so every exit is auditable. |
| R5 | MEDIUM | Measure live exit slippage vs the H1-close price for any thesis exit. Record the planned vs actual exit in the journal, as is already done for entries. |
| R6 | LOW | dual_thrust M15: its small stops make it the most sensitive to entry lag. Keep it at the lowest priority until it has enough trades (it currently fails min_trades). |

**Bottom line:** the entry side matches the philosophy. The exit side does not yet: one validated exit is missing (time) and one unsupported early exit is live. Until R1 and R2 are decided, PAPER results for the affected strategies should be read as *not the validated strategy*. **Nothing here proves profitability. No strategy is proven.**
