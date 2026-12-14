# R1 (max_hold expiry) and R2 (early-exit correction): implementation report

**Timestamp:** 2026-12-07 18:23 UTC (23:53 IST). The operator approved both changes on 2026-12-07.

**Goal:** the live PAPER exits should behave exactly like the backtest exits. This change is not meant to improve profitability, and nothing here claims any.

**Safety state throughout:**
- LIVE_TRADING=false and DEMO execution disabled (`demo_orders_enabled=false`).
- No broker order was sent.
- No risk limit changed, and no strategy was enabled for DEMO (`edge_proof proven = []`).
- No historical results or reports were deleted.
- No backtest `max_hold` value was changed or re-optimised.
- The first paper trade `xr-paper-7` and its journal were left untouched (§6).

## 1. Files changed

Every file was backed up first to `backups/2026-12-07_r1_r2/`, together with a consistent copy of the database (`research_before_r1_r2.sqlite3`, made with the SQLite backup API).

| File | Change |
|---|---|
| `agents/decision_engine.py` | **R1.** `signals()` requires an explicit valid `max_hold` in each candidate's own parameters. It must be an integer ≥ 1. There is no fallback to the library default of 48. If the value is missing or invalid:<br>• the strategy is skipped and recorded in `evidence.6_matching_strategies.blocked_max_hold`;<br>• its entries are blocked.<br>Each signal now carries `tf`, `max_hold`, `signal_close` and `expire`, where `expire` is `Order.expire` from `strategies/library.generate`, the same value the backtest uses. The plan stores the same four fields. A plan without `expire` becomes WAIT ("C10 no validated max_hold expiry"). |
| `agents/trader_agent.py` | **R1.** New `_expiry_map()` reads each open position's expiry from its stored order plan in the DB, so the expiry survives restarts. New `expire_due(bar_time)` closes a position with reason `EXPIRE`. `replay()` calls `expire_due` after each M1 bar's SL/TP quotes. A position without a stored expiry is never guessed: it is left alone, and a single `position_without_expiry` WARNING is written.<br>**R2.** A strategy-specific switch: `[exits] disabled_rules` removes a studied rule for the named strategy only. |
| `xr/broker.py` | `SimBroker.close(..., slippage=0.0)`: optional adverse slippage. The default 0 keeps every other exit unchanged. EXPIRE uses `costs.slippage_entry` ($0.05), as the backtest does. |
| `config/settings.toml` | New `[exits]` section (below). |
| `tests/test_r1_r2_exits.py` | NEW, 11 tests. |
| `tests/test_e2e_pipeline.py` | +2 historical expiry-parity tests on real bars. |
| `tests/test_step9_decision.py` | Fake signals now carry an expiry. +2 tests (missing expiry, invalid `max_hold`). |

## 2. Configuration change

```toml
[exits]
disabled_rules = { "bos_choch H4" = ["invalidation"], "ichimoku H4" = ["invalidation"] }
```

**Not changed:**
- No `max_hold` value anywhere. Each strategy keeps its validated value, for example: dual_thrust M15 66, ema_stack_pullback H4 53, triangle_breakout H1 49, rsi_reversion H4 76, bos_choch H4 65, ichimoku H4 49, asian_range_breakout H4 55. All 20 current candidates have an explicit value.
- `knowledge/exit_rules.json`: the study record still says ACCEPTED.
- The invalidation code in `TraderAgent.manage` and `xr/exits.py`. It was not deleted.

## 3. Before and after

| Aspect | Before | After |
|---|---|---|
| Time exit | **None.** Positions were held until SL or TP, which is not the validated strategy. | `EXPIRE` at the backtest's own expiry. |
| Expiry definition | – | `signal close + max_hold × TF`, exactly `xr/engine.simulate`. The backtest counts this as **calendar time** in TF steps, not as traded bars, so live does the same (see §7). |
| Expiry exit price and time | – | Close of the first M1 bar whose open time is ≥ the expiry. BUY: bid − $0.05. SELL: ask + $0.05. Same rule as the backtest. |
| Restart | – | The expiry is stored in `orders.detail_json.plan` and re-read after a restart. M1 bars missed while the trader was down are replayed, so the exit lands on the correct historical bar. |
| Data gap or market closure | – | Exit on the first bar after the expiry, as in the backtest. |
| Duplicate exits | – | A closed position leaves the broker. Repeated calls do nothing (tested). |
| SL / TP / emergency priority | – | SL/TP quotes of a bar are processed before the expiry check. EMERGENCY_STOP is unchanged. |
| Missing or invalid `max_hold` | Library default 48 used silently | Strategy blocked; nothing is invented. |
| −0.5 R invalidation (bos_choch H4, ichimoku H4) | Live | **Off** through the config switch |
| −0.5 R invalidation (other strategies) | Not accepted, so not applied | Unchanged. Any strategy with an ACCEPTED rule that is not switched off still gets it (tested). |

**Is the −0.5 R rule applied anywhere else?** A grep for `invalidation` and `-0.5` across agents, xr and execution found exactly one live use: `TraderAgent.manage`, which now respects the switch.
- `xr/exits.py` is the offline study only.
- `decision_engine` "9_invalidation" is an evidence text field, never an exit.
- SimBroker and DemoBroker contain no such rule.

## 4. Tests

| Suite | Result |
|---|---|
| `tests/test_r1_r2_exits.py` | 11 passed |
| `tests/test_e2e_pipeline.py` (incl. 2 new parity tests) | 6 passed |
| `tests/test_step9_decision.py` | 6 passed |
| **Full suite `pytest -q tests`** | **165 passed, 0 failed** (56.5 s); 150 before this change |

The new tests cover:
- the expiry exit at the exact bar, price and costs, for BUY and SELL;
- never firing before the expiry, and never twice;
- SL and TP priority, including an SL on the expiry bar itself;
- a restart from the DB with missed bars replayed;
- a data gap and a market closure;
- a legacy position without an expiry: never closed, warned once;
- an invalid or missing `max_hold` blocking entries;
- the R2 switch: config, the untouched study record, and the per-strategy `manage()` behaviour for bos_choch, ichimoku and another strategy.

## 5. Live PAPER vs backtest exits on real historical bars

Method: the real DecisionEngine, RiskEngine, TraderAgent and SimBroker on a temporary DB, with M1 replay. Trades are recent backtest trades (since 2025-06) of ema_stack_pullback H4, bos_choch H4 and triangle_breakout H1. 26 trades were probed; the live path took 11. The other 15 were WAIT by the live conflict rules (C1 news, C2 choppy, C6 strong trend against, C3), which is an entry-filter difference, not an exit difference.

| Strategy, entry | Backtest exit | Live exit | Exit time | Exit price diff | R backtest / live |
|---|---|---|---|---|---|
| ema_stack H4, 2026-10-02 (expiry fell on a **Sunday**) | EXPIRE | EXPIRE | 22:00 bar = 22:00 bar | **0.00** | −0.686 / −0.683 |
| bos_choch H4, 2026-10-05 | EXPIRE | EXPIRE | identical bar | **0.00** | −0.221 / −0.219 |
| triangle H1, 2026-09-14 | EXPIRE | EXPIRE | identical bar | **0.00** | −0.102 / −0.134 |
| triangle H1, 2026-10-27 | EXPIRE | EXPIRE | identical bar | **0.00** | 0.092 / −0.041 |
| triangle H1, 2026-11-16 | EXPIRE | EXPIRE | identical bar | **0.00** | 1.910 / 1.629 |
| triangle H1, 2026-11-24 16:00 | EXPIRE | EXPIRE | identical bar | **0.00** | −0.063 / −0.088 |
| ema_stack H4, 2026-11-03 | SL | SL | +1 min label | −3.69 (worse) | −1.001 / −1.053 |
| bos_choch H4, 2026-11-24 | SL | SL | +1 min label | −7.25 (worse) | −1.001 / −1.058 |
| triangle H1, 2026-11-24 19:00 | SL | SL | +1 min label | −0.52 (worse) | −1.002 / −1.014 |
| bos_choch H4, 2026-11-11 | TP | TP | +1 min label | **+1.63 (better)** | 2.429 / 2.445 |
| triangle H1, 2026-11-24 09:00 | TP | TP | +1 min label | **+16.39 (better)** | 3.613 / 3.709 |

**EXPIRE parity is exact:** the same bar and the same price in 6 of 6 cases, including a weekend expiry. Two of these cases are now permanent tests. The remaining R differences on EXPIRE trades come entirely from the **entry** (see §7.1).

## 6. The open paper position `xr-paper-7`

- **What happened:** the paper trader was restarted at 18:19:55 UTC with the new code: `restored=True`, `open=1`.
- **Position unchanged:**
  - SELL 0.01 asian_range_breakout H4 @ 3750.81; SL 3858.37; TP 3327.44.
  - The order row, the broker snapshot and the journal (`opened` at 18:02:24) are identical.
- **No expiry:** the position was opened before R1, so it has no stored expiry. It is **not time-managed** and will run to SL or TP only.
- **Warning:** one `position_without_expiry` WARNING was written, with the state key `no_expiry_warned`.
- **For information only:** under the strategy's validated rule (max_hold 55 × H4 from the 18:00 signal close) it would expire at **2026-12-17 02:00 UTC**. Applying that would be an operator decision. Nothing was applied.

## 7. Remaining differences (not changed; reported)

| # | Difference | Size / direction | Recommendation |
|---|---|---|---|
| 7.1 | **Entry price.** Live enters at the decision price: the M1 close about 1 min after the signal close, plus random adverse slippage up to $0.10. The backtest enters at the open of the bar at the close. | Median about $0; occasionally several dollars, e.g. triangle 2026-11-16: about $10, −0.28 R. It works in both directions. | Inherent to live decisions. Keep measuring planned vs fill. |
| 7.2 | **SimBroker SL/TP fill price.** SimBroker fills at the replay quote that crosses the level (the bar's high or low), not at the level itself. The backtest fills SL at the stop − $0.10 (or the gap open) and TP at the target exactly. | SL fills **worse** ($0.5–7.3 in the sample: pessimistic). TP fills **better** ($1.6–16.4: **optimistic**, which inflates paper results). | **HIGH. Fix next, with approval:** fill SL at `stop ∓ slippage_stop` (gap open if the bar opens beyond it) and TP at the target, as `xr/engine.simulate` does. This touches the paper simulator, which is outside the R1/R2 scope. |
| 7.3 | **Expiry bar.** The backtest does not check SL/TP on the expiry bar. Live checks SL/TP first, as the approval requires. | Only when the expiry bar itself touches SL or TP; this is rare. Conservative. | Keep: SL priority was required. |
| 7.4 | **Time label.** Live stamps an exit at the bar's close (open + 1 min); the backtest stamps the bar's open. | 1 minute; same bar and same price. | None. |
| 7.5 | **"Bars" means calendar time.** The backtest expiry is `max_hold × TF` of calendar time; weekends count. It is not a count of traded candles. The approval asked to "count completed bars". Exact parity with the validated backtest required using the backtest's definition, so live uses calendar time. | Same as validated. | If the operator wants a count of traded bars, that would be a **new strategy variant**. It would need re-validation, not a live-only change. |
| 7.6 | **Entry filters.** The live DecisionEngine adds conflict rules (news, choppy regime, strong trend against, discipline) that the per-strategy backtest does not have. | 15 of 26 probed backtest trades were not taken live. | This is by design, but it means paper trades are a filtered subset of the backtest. |
| 7.7 | **Legacy position** `xr-paper-7` has no expiry (§6). | One trade | Operator decision. |
| 7.8 | **Time gate needs bar data.** The expiry is evaluated on M1 bars. If the feed is down past an expiry, the exit happens on the first bar after recovery. | Same as the backtest's "first bar ≥ expiry". The gap guard blocks new entries meanwhile. | None. |

## 8. Status after implementation

- **Paper trader:** running (pid 15440), heartbeat updating, `health_alerts = []`.
- **Scheduler:** unaffected. The Doctor will do its normal code-reload restart.
- Every new paper position from now on carries its validated expiry.
