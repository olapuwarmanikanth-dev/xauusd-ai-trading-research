# Final paper execution parity report

**Timestamp:** 2026-12-07 18:45 UTC (2026-12-08 00:15 IST)

**Scope:** Part 1 (SimBroker SL/TP parity), Part 2 (preserving xr-paper-7) and Part 3 (R1/R2 regression).

**Safety:** LIVE_TRADING=false and DEMO execution disabled. No broker order was sent, no account was switched, and no risk limit, strategy parameter or historical result was changed.

**Backups**, taken before any edit: `backups/2026-12-07_final_parity/`. It holds:
- the source files listed in §5;
- all tests;
- `xr/data/context.py`;
- a database copy made with the SQLite backup API (`research_before_final_parity.sqlite3`).

## 1. The problem

`SimBroker` filled SL and TP at whichever replay quote crossed the level. That quote was the bar's high or low. The validated backtest (`xr/engine.simulate`, base `Costs`) fills at the level itself. Measured on real trades:
- SL fills were $0.5–7.3 worse than the backtest;
- TP fills were $1.6–16.4 **better** than the backtest, which made paper results look better than they should.

## 2. What the backtest does (side-by-side reading of `xr/engine.simulate`)

The table lists, for each item, what the backtest does and how paper (`SimBroker.bar()`) handles it now.

| Item | Backtest | Paper now |
|---|---|---|
| Bar data | bid OHLC per M1 bar; ask = bid + spread; spread = max(bar spread × point, $0.20 floor) | identical (`replay` passes the same spread) |
| BUY SL | `low <= stop` → stop − slippage_stop ($0.10) | identical |
| BUY SL on a gap (bar opens below the stop) | open − $0.10 | identical |
| SELL SL | `high + spread >= stop` → stop + $0.10 | identical |
| SELL SL on a gap | ask open (open + spread) + $0.10 | identical |
| BUY TP | `high >= target` → **target** | identical |
| SELL TP | `low + spread <= target` → **target** | identical |
| Gap through TP | target, never better | identical |
| SL and TP in one bar | "conservative" → SL | identical. The fill is flagged `ambiguous`; the optional "optimistic" mode is the same as the backtest's. |
| Entry fill | ask + $0.05 (BUY) or bid − $0.05 (SELL), **fixed** | identical (`slip_fixed = slippage_entry`). Before this change it was random 0–$0.10. |
| EXPIRE (R1) | close of the first bar at or after the expiry ∓ $0.05 (SELL: + spread) | identical (unchanged since R1) |
| Look-ahead | uses only bar j | `bar()` uses only the bar it is given |
| Duplicate exits | – | a closed position leaves the broker and is never closed twice (tested) |
| Commission / swap | `to_frame`: commission per lot; swap per 22:00 UTC rollover, triple on Wednesday | kept: commission on open and close; swap charged with the same `rollovers()` rule, counted in the position so it is never charged twice across restarts |

`replay()` now calls `SimBroker.bar()`. The old 3-quote path remains only for brokers without `bar()`.

In tick (quote) mode, used only for single quotes, an SL fills at the crossing quote ∓ slippage_stop and a TP fills at the target.

## 3. Evidence

### 3a. Direct comparison of SimBroker with `engine.simulate` (permanent tests)

| Test | Data | Comparable trades | Exact matches (reason, price ±$0.01, bar) | Mismatches |
|---|---|---|---|---|
| `test_random_paths_match_the_backtest_exactly` | 3,000 synthetic M1 bars with a gap | > 50 (asserted) | all | **0** |
| `test_real_m1_history_matches_the_backtest_exactly` | real M1, 2026-09-01 to 10-15 | **186** | **186** | **0** |

### 3b. Full live pipeline vs backtest trades on real bars

Path: DecisionEngine → RiskEngine → TraderAgent → production `paper_broker()` → M1 replay.

| Strategy, entry | Exit (backtest = live) | Exit-price diff, before this phase | **Exit-price diff, now** | R backtest / live |
|---|---|---|---|---|
| ema_stack H4, 2026-10-02 | EXPIRE (Sunday expiry) | 0.00 | **0.00** | −0.686 / −0.682 |
| ema_stack H4, 2026-11-03 | SL | −3.69 | **0.00** | −1.001 / −1.001 |
| bos_choch H4, 2026-10-05 | EXPIRE | 0.00 | **0.00** | −0.221 / −0.218 |
| bos_choch H4, 2026-11-11 | TP | +1.63 | **0.00** | 2.429 / 2.431 |
| bos_choch H4, 2026-11-24 | SL | −7.25 | **0.00** | −1.001 / −1.001 |
| triangle H1, 2026-09-14 | EXPIRE | 0.00 | **0.00** | −0.102 / −0.134 |
| triangle H1, 2026-10-27 | EXPIRE | 0.00 | **0.00** | 0.092 / −0.040 |
| triangle H1, 2026-11-16 | EXPIRE | 0.00 | **0.00** | 1.910 / 1.632 |
| triangle H1, 2026-11-24 16:00 | EXPIRE | 0.00 | **0.00** | −0.063 / −0.087 |
| triangle H1, 2026-11-24 09:00 | TP | +16.39 | **0.00** | 3.613 / 3.383 |
| triangle H1, 2026-11-24 19:00 | SL | −0.52 | **0.00** | −1.002 / −1.002 |

**Every exit now matches the backtest price exactly (11 of 11).** The remaining R differences come only from the entry (§4.1).

Probe script and results: `docs/audit_2026-12-07/r1_parity_probe.py`, results in `docs/final_2026-12-07_1845UTC/live_pipeline_parity_results.json`. The E2E tests now also assert the SL exit price equals the backtest's.

### 3c. Regression tests (all executed)

`tests/test_simbroker_parity.py` has 13 tests, all passed. They cover:
- BUY SL, BUY TP, SELL SL, SELL TP;
- gap-through SL (BUY and SELL) and gap-through TP (BUY and SELL);
- SL and TP in one bar → SL;
- spread with fixed entry slippage;
- no duplicate exit and no look-ahead;
- restart with an open position (snapshot → restore → identical exit and balance);
- commission and swap, never charged twice;
- the random and real-history comparisons above.

## 4. Differences that remain (documented; no new rule invented)

| # | Difference | Why it remains |
|---|---|---|
| 4.1 | **Entry.** The live fill is ask/bid + $0.05 at the decision, the close of the first M1 bar after the signal close. The backtest fills at the open of that bar. In the sample this typically moves entry R by 0.00–0.03 and once by 0.28 R (triangle 2026-11-16, a fast market). | The decision can only run after that bar has closed. Entering at its open would use a price that was not available when the decision was made (look-ahead). |
| 4.2 | **Entry bar.** The backtest checks SL (not TP) on the entry bar. Live holds no position during that bar (§4.1). | Follows from 4.1. |
| 4.3 | **Expiry bar.** The backtest does not check SL/TP on the expiry bar. Live checks SL/TP first. | The R1 approval required SL/TP priority. Rare and conservative. |
| 4.4 | **Time label.** Live stamps an exit at the bar close (open + 1 min); the backtest stamps the bar open. | Same bar and same price. |
| 4.5 | **R definition.** Journal `r` = price R, the backtest definition. `r_net` adds swap and commission. | Both are recorded. |
| 4.6 | **Entry filters.** The live conflict rules took 11 of 26 probed backtest trades. | By design. Paper trades are a filtered subset of the per-strategy backtest. |

## 5. Files changed (exact)

| File | Change |
|---|---|
| `xr/broker.py` | SimBroker:<br>• new parameters `slip_fixed`, `slippage_stop`, `ambiguity`, `triple_swap_weekday`;<br>• new methods `bar()`, `_charge_swaps()`, `_close_at()`;<br>• `close()` delegates to `_close_at`;<br>• tick-mode `_check_exits` uses backtest fill conventions;<br>• the close record adds `pnl_price`, `costs`, `gap` and `ambiguous`. |
| `agents/trader_agent.py` | • New `paper_broker()`: one factory used by production and the E2E tests.<br>• `replay()` calls `bar()`.<br>• `EXEC_MODEL = "backtest_parity_v1"` is stored on new orders.<br>• Duplicate-signal guard: one trade per strategy signal bar.<br>• The opened journal records planned entry, slippage, spread and entry reason.<br>• The closed journal records price R, net R, costs, holding time, gap/ambiguous flags and `evidence_valid`.<br>• `evidence_stats()` and `_stats()` (win rate, expectancy, profit factor, drawdown, per strategy), included in `review()`.<br>• `review()` guarded against a missing confidence column.<br>• `notify()`: local `logs/notifications.jsonl`. |
| `agents/decision_engine.py` | • `invalid_bars()` data validation: WAIT with "C0 invalid market data".<br>• `5b_intermarket_info` evidence (information only). |
| `xr/data/context.py` | New `intermarket_asof()`: as-of DXY, US10Y, real 10Y, COT and silver. Information only. |
| `tests/test_simbroker_parity.py` | NEW, 13 tests |
| `tests/test_final_phase.py` | NEW, 6 tests |
| `tests/test_e2e_pipeline.py` | Uses `paper_broker()`; fixed-slippage entry check; SL exit-price parity check; isolated notification file |

Not changed: `xr/engine.py`, strategy parameters, `knowledge/*`, `[risk]` values, `[execution]`, the R1 expiry logic and the R2 switch.

## 6. Part 2: xr-paper-7 (before / after this phase)

The position is unchanged:
- entry, SL, TP and lots are identical in the orders table and the broker snapshot (SELL 0.01 @ 3750.81, SL 3858.37, TP 3327.44);
- the journal still holds the `opened` row;
- no expiry was assigned;
- the `position_without_expiry` warning count is still **1** after two further restarts;
- orders = 1, so there is no duplicate.

From the restart at 18:40:48 UTC it is monitored with the parity SL/TP fills. From 22:00 UTC rollovers it pays the broker swap ($0.046 per night for a 0.01 short).

It carries no `exec_model`, so it is **excluded from paper evidence** (`excluded_pre_parity`).

## 7. Part 3: R1 / R2 regression status

Every R1/R2 test still passes (11 in `test_r1_r2_exits.py`, plus 2 expiry-parity E2E tests and 2 decision tests). Behaviour is unchanged:
- **R1:** strategy-specific `max_hold`, calendar-time expiry, first eligible M1 bar close, restart recovery, SL/TP priority.
- **R2:** the switch disables the rule only for bos_choch H4 and ichimoku H4.
