# Testing methodology — how many ways this system was tested

The project is tested at two levels: **is the software correct?** and **is the strategy real?**

## A. Software correctness

| # | Method | Detail |
|---|---|---|
| 1 | Unit and integration tests | 253 production tests and 258 research-lab tests (pytest). The full regression runs before every production change |
| 2 | Fake MT5 broker | Tests run the trader against a simulated MT5 (orders, fills, closes, disconnects) with no real account |
| 3 | Demo-account guard tests | The trader must refuse to start on any non-demo or unexpected login (fail closed) |
| 4 | Backtest ↔ live parity | The live decision engine is replayed over history and compared with backtest signals. The combo confirmation agrees on 99.5% of 874 signals, and every mismatch is explained |
| 5 | Fill parity | Simulated fills are compared with DEMO fills (`reports/next_improvement_phase/fill_parity`) |
| 6 | No-look-ahead store | `AsOfStore` serves only bars closed before the decision time. Tests assert that future bars are invisible |
| 7 | Broker bar-revision check | Live bars are compared over a sliding window. Consistent broker revisions are accepted and inconsistent ones block trading |
| 8 | Time-zone tests | Broker EET/EU-DST day boundaries, Friday 23:00 close and DST-safe alert times |
| 9 | Risk-engine tests | 1% sizing, one position at a time, daily/weekly limits, a 15% latch that is never silently reset, emergency flatten |
| 10 | Audits | Independent re-implementations of key studies (`audit*.py`, `crosscheck_*.py`) that must reproduce the headline numbers |
| 11 | Production integrity checks | Hash/config snapshots before and after research work, so production stays untouched (`production_integrity_check*.json`) |

### Bugs found by this process (examples)
* A backtest re-entered far from the trigger after a take-profit. Fixed by requiring price to return inside the band.
* The re-arm after a stop-loss waited for a later bar. Fixed and re-audited against a manually checked trading day.
* A lost close notification when a new trade overwrote the open ticket. Fixed: the bot waits for the close record.
* The Friday day-end time was later than the broker's market close. Fixed to close at 22:55 server time.
* A hard-coded alert time was wrong after DST. Fixed with a DST-aware conversion.
* An entry-slippage cap that was too tight skipped the best trend trades. It was measured and then relaxed.

## B. Strategy validity

| # | Method | Detail |
|---|---|---|
| 1 | Pre-registration | Each study writes its hypothesis, data, metric and pass rule **before** running (`PREREGISTRATION.md` files with hashes) |
| 2 | Period split | Discovery 2004–2014, Validation 2015–2019, Out-of-sample 2020–2026. A strategy must hold in all three |
| 3 | Statistical gates | n ≥ 100, profit factor > 1.15, t ≥ 2.5 in discovery; PF > 1.10 later; Holm correction for multiple tests |
| 4 | Realistic costs | Spread, commission, slippage, overnight swap and execution delay are in every trade's `r_net` |
| 5 | Intrabar ambiguity bounds | When SL and TP fall inside the same M1 bar, the result is run both worst-first and best-first and reported as a range |
| 6 | Account simulation | Trades are replayed through the production risk limits ($10k at 1%, one position, 15% latch), not just summed R |
| 7 | Year-by-year reports | Every finalist gets a Year / Start Balance / P/L / Return / End Balance / Available / Trades / Win % / Max DD table |
| 8 | Luck check | The share of combos positive in all periods is compared with the singles' share, and the size of the search is disclosed |
| 9 | Paper → DEMO forward testing | Paper trading runs continuously. The selected strategy goes to an MT5 DEMO account before any real-money decision (none has been made) |
| 10 | Knowledge log | Every idea and verdict is recorded in `TESTED_IDEAS.md` (75 entries) so nothing is silently re-tested or cherry-picked |

## C. Breadth of what was tested

| Study | Size |
|---|---|
| Grand sweep: 88 families × 7 timeframes | 616 backtests over 22 years of M1 data |
| Pairwise combinations | 51,116 ordered pairs |
| Personal-rule variants (daily open, TP, daily target, sessions, NY ±$5) | 6 families of variants, each with worst/best bounds |
| Filters and overlays (ADX, H4 bias, news sentiment, intermarket ratio, candle confirmation, wide-stop skip, swap impact) | separate pre-registered studies |
| Exit studies (LTF exits, recovery research, tie-break robustness) | separate studies |
| Regime lab, self-learning cycles, loss-prevention review | no change was validated, so none was adopted |

Most ideas failed. That is the expected and honest outcome of a rigorous process, and the failures are documented
as carefully as the one candidate now in forward testing.
