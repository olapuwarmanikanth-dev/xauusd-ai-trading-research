# DEMO readiness report (2026-12-07)

**Verdict:** the DEMO forward test is technically ready, but it is NOT ENABLED.
**Paper mode** can run today with `python main.py papertrade`.

## Gates

| Gate | Status | Evidence |
|---|---|---|
| LIVE_TRADING = false is enforced | PASS | xr/safety.py, test_phase1 |
| Order code only in one module | PASS | execution/demo_broker.py; test_order_calls_exist_only_in_the_demo_adapter |
| DEMO verified from MT5 trade_mode (not the name) before every request | PASS | DemoBroker.verify(); test on a REAL account → refused, nothing sent |
| Approved login required; OFF by default | PASS | [execution] demo_orders_enabled = false, demo_login = 0 |
| Every order has a stop; stops only tightened; idempotent client id | PASS | test_demo_adapter_sends_on_verified_demo... |
| Risk engine final authority (1 %, $5 on $500), 1 position, no averaging | PASS | test_step6_risk (16) |
| Reconcile after restart before any trade | PASS | TraderAgent.do_reconcile, test_disconnect... |
| Journal + self-review + quarantine | PASS | test_step10/11 |
| Backup + restore | PASS | full_20261207_131141 restore test |
| Statistically proven strategy | **FAIL: 0 proven** | docs/EDGE_PROOF.md |
| CPI / speech calendar | PARTIAL | manual_events.csv not provided |

## What this means
- **UNPROVEN strategies are allowed in PAPER only.** If DEMO is enabled today, the decision engine will trade only PROVEN strategies, and there are none. The result would be 0 trades.
- **To run a DEMO forward test of the unproven candidates,** the operator must explicitly decide to allow them in DEMO. That is a research decision with $0 real risk.
- **Pass criteria for any move toward a real account:** the operator's decision, recorded earlier.
  - At least 3 months
  - At least 100 trades
  - PF ≥ 1.2 net
  - DD within the backtest range
  - Zero rule violations

  Until then: no real account.

## Operator decisions needed
1. **DEMO account:** which one to use? The production bots already use <DEMO_LOGIN_2>. A separate demo login is recommended, so the two journals never mix.
2. **Unproven candidates:** allow them in DEMO, or keep paper only until something is proven?

## Update 2026-12-07 (evening): the operator's DEMO execution policy is recorded and enforced

- **Broker DEMO execution stays DISABLED** (`[execution] demo_orders_enabled = false`). Nothing enables it automatically.
- **Unproven strategies are never executed on the broker DEMO.** The DecisionEngine allows UNPROVEN strategies only in `paper` mode (`allow_unproven_in_paper`). In demo mode only PROVEN strategies are eligible.
- **The only route to a DEMO candidate** is the existing independent proof (agent 14: base validation, DSR, CI, costs, forward holdout, random benchmarks). Passing it does **not** switch anything on.
- **The first broker DEMO order needs explicit operator authorization.** That means the operator sets `demo_orders_enabled = true` and `demo_login` themselves, after approving.
- **Broker:** XM MT5 DEMO is selected. XM MT5 Desktop is not installed yet; see docs/XM_MT5_READINESS_REPORT.md. The existing MetaQuotes terminal must stay on account <DEMO_LOGIN_2> for the production bots.
- **Paper trading runs continuously** (task XAU_AI_PaperTrader) and collects the evidence: journal, missed signals, Brier score, health.
- **Nested walk-forward (top 5):** no stable edge. See PROGRESS.md.

| New gate | Status |
|---|---|
| Continuous paper trader with restart persistence | PASS (11 tests, live since 16:50 UTC) |
| Uncertain state blocks entries | PASS |
| Pause / resume / stop / emergency controls | PASS |
| XM terminal + DEMO verification | FAIL: XM MT5 Desktop not installed |
| Proven strategy for DEMO | FAIL: 0 proven |

## Update 2026-12-07 17:15 UTC: the AI agent's own DEMO account
- **Terminal:** <MT5_TERMINAL_DIR> (portable), MetaQuotes-Demo **<DEMO_LOGIN>**, verified as DEMO from the terminal. AutoTrading is OFF.
- **Main project:** stays on Program Files MT5 / <DEMO_LOGIN_2> and was not touched.
- **Execution:** still DISABLED. The approved login is set, so the adapter would refuse any other account.
- **Capital: CLOSED.** `[trader] risk_capital_usd = 500`: the agent trades the $100,000 DEMO account as a $500 account (1 % = $5; daily, weekly and DD limits on $500).

## Update 2026-12-07 17:30 UTC: evidence mode (operator decision)
- **Lot size:** paper / DEMO trades use the minimum lot, 0.01, whatever the stop distance. The goal is to measure accuracy (win rate, R).
- **Money-based halts removed:** % risk, daily, weekly, drawdown and loss-streak halts are off.
- **Why:** every candidate's stop is $28–$101, so the $5 rule rejected every trade.
- **Trade-quality protections kept:** stop required, one position, news, spread, slippage, reconcile, emergency stop.
- **Evidence mode cannot be used with LIVE_TRADING.** Before any real account, sizing must be decided again from this evidence.
