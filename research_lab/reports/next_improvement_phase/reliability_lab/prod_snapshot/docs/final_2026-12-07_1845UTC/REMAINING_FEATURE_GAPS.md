# Remaining feature gaps (Part 7 review, 2026-12-07)

| # | Feature | Status before | Done in this phase | Still missing, and what it needs |
|---|---|---|---|---|
| 1 | Market regime detection | Implemented (`xr/regime`: direction, volatility, ADX, efficiency, abnormal); used by the C-rules and calibration | – | – |
| 2 | M5 timeframe | Stored and quality-checked; used for the NFP check; **not used in decisions** | Not added | Adding M5 to entries changes the strategies. It needs its own validation and proof first; not done without evidence. |
| 3 | DXY (synthetic) | `dxy_synth_H1.parquet` built from MT5 FX bars with the ICE formula. Studied: same-day corr −0.44; **next-day lead corr 0.02** | **As-of value and 24 h change recorded in every decision** (`5b_intermarket_info`, information only) | No trading rule: the study shows no predictive value |
| 4 | US10Y / real 10Y | FRED DGS10 / DFII10 with availability lag. Lead corr ≈ 0 | As-of value and 5-day change recorded (information only) | Same |
| 5 | Silver | MT5 XAGUSD H1. Same-day corr 0.80, lead −0.035 | As-of value and 24 h change recorded (information only) | Same |
| 6 | CPI and the economic calendar | FOMC and NFP only (`calendar.parquet`, to 2027-02) | – | **CPI, PPI, PCE and Fed speeches are missing.** CPI dates are not rule-based, so they cannot be computed without inventing them. **Source needed:** the BLS release schedule, or an operator-maintained `data/context/manual_events.csv`. The template `manual_events_TEMPLATE.csv` exists, with columns `time_utc, event, importance, source`. Once supplied, the news window blocks them automatically (`all_events`). |
| 7 | News integration | Entries are blocked ±60 min around calendar events; the regime "abnormal" flag | – | No live headline feed: that would need a paid or credentialed API and is not added. Open positions are never closed for news (only the resting SL protects them). |
| 8 | Strategy decay and quarantine | HealthAgent Q1–Q4 / W1, wired into the loop | – | – |
| 9 | Daily self-review | Wired | **Paper evidence statistics** (valid trades only): win rate, expectancy, profit factor, drawdown, per strategy | – |
| 10 | Notifications | None | **Local `logs/notifications.jsonl`** (opened, closed, health, emergency, corrupt snapshot) | Remote delivery (Telegram or e-mail) needs **operator-provided credentials** stored outside the source (environment variables). Contract: a reader process tails `notifications.jsonl` and forwards lines with severity ≥ WARNING plus opened/closed. **Disabled until the operator supplies credentials.** |
| 11 | Dashboard | `main.py dashboard` (Streamlit, port 8502) exists | Not started | Starting a long-running server was not requested. The operator can run `python main.py dashboard`. |
| 12 | Research scheduler | Running; the Doctor recovers it | – | 17 video jobs wait for internet |

## Blockers outside the code

1. **No proven strategy.** 0 of 20 strategies proven. PBO 0.43; best DSR 0.07. Nested walk-forward shows no stable edge.
2. **No DEMO runner** (MT5 position reconciliation). This is a policy decision; it is not built.
3. **The account question.** The DEMO account is MetaQuotes-Demo <DEMO_LOGIN>, not XM. XM is not installed. The old LAB account <DEMO_LOGIN_3> is still saved in MT5_Lab and should be removed by the operator.
4. **CPI and other non-rule-based events need a data source** (see #6).
5. **Normal-profile DEMO risk** ($5 at 1 % of $500) would reject most H4 signals, whose median stops are $34–66. This needs an operator decision before any DEMO.
