# Advanced skills: tests of the 5 proposed skills (2026-12-09)

Every research test had its rule written in the script docstring before it ran. Production changes were made only
for skill 2 (operator-approved).

| # | Skill | Where | Result | Decision |
|---|---|---|---|---|
| 2 | Data integrity check | **production** `agents/doctor.py` `check_data_integrity` | live: 143 parquet files, 0 damaged; 3 new tests | **ADOPTED** |
| 1 | Statistical health (bad luck vs lost edge) | research `s1_statistical_health.py` | STREAK8 is harmful; SPRT better but fails the pre-registered rule | production rule unchanged; operator decision below |
| 5 | Volatility-aware risk (skip high vol) | research `s5_volatility*.py` | DD falls in every period; net is lower on never-seen data | **not adopted**; forward-test candidate |
| 3 | Trade post-mortem | research `s3_post_mortem.py` | no loss type is predictable before entry | analysis tool only |
| 4 | Execution quality | research (spread check) | no real fills exist; model spread slightly optimistic, immaterial for E6 | tracker needed once DEMO fills exist |

## 2. Data integrity (production)
- **What it checks:**
  - every parquet footer and metadata (damaged files reported, including whether a valid `.prev` copy exists);
  - leftover `.tmp` files;
  - the last 3 days of M1: duplicates, out-of-order times, and gaps over 30 minutes outside the weekend and the
    broker's daily break.
- **Read-only:** the Doctor never repairs data (the existing safety test still passes). `Store.read` already falls
  back to `.prev`.
- **Tests:** `tests/test_doctor_data_integrity.py` (3). Production suite: 193 passed, 1 known flaky local-AI test.
- **Backup:** `backups/2026-12-09_data_integrity/`.

## 1. Statistical health
- **Method:** baseline mean R from the never-seen 2004–13 trades; monitoring period 2014–26; 11 tradeable strategies
  (baseline mean R > 0.05).

| Rule | Kept R | Quarantined | False quarantines (skipped mean R > 0) | Skipped mean R |
|---|---|---|---|---|
| NONE | **1,835.9** | 0 | 0 | – |
| STREAK8 (production Q2) | 211.1 | 10 | **10** | +0.135 |
| SPRT (α 5 %, β 20 %) | 1,527.4 | 2 | 2 | +0.256 |

- **STREAK8 fires by luck.** The chance of an 8-loss streak by luck over 2014–26 is 0.81–1.00 for every strategy
  (win rates 30–45 %). It removed 10 of 11 strategies whose later trades were profitable. This is why E6 and E7 lost
  strategies.
- **SPRT** stopped 2 strategies (ema_stack_pullback 2019-11, simple_momentum 2019-09). Their later trades were
  still positive, so it fails the pre-registered rule.
- **Caveat:** 2014–21 is in-sample for the lab parameters, so true decay is hard to observe here. NONE winning
  partly reflects that.
- **Operator decision needed:** STREAK8 is a strategy-health rule, not an account-risk rule. The account limits
  (daily 3 %, weekly 6 %, DD 15 %, 4-loss 24 h pause) stay in any case. Options:
  - (a) keep it as is;
  - (b) replace STREAK8 with a much slower rule (e.g. SPRT with α = 1 %), pre-registered on forward data;
  - (c) turn STREAK8 off and keep the account limits only.
  - Claude recommends (b) via the shadow / forward run. No production change was made.

## 5. Volatility-aware risk (skip entries when the as-of vol label is "high"; chosen on train only)

| E6_3, ONE, 0.01 | Final | PF | Max DD | Lowest | Net 2022–26 / DD 2022–26 |
|---|---|---|---|---|---|
| 2014–26 base | $2,890.11 | 1.28 | 54.6 % | $425.75 | $2,114.86 / 32.2 % |
| 2014–26 skip high | $3,046.69 | 1.56 | **30.0 %** | $515.87 | $2,250.74 / 29.4 % → **pass** |
| 2004–13 base (never seen) | $1,202.44 | 1.17 | 27.1 % | $425.38 | – |
| 2004–13 skip high | $1,110.06 | 1.23 | **19.4 %** | $463.74 | net −$92 → **fail** |

- On 2004–13, exp R by vol was: high **−0.051**, mid 0.124, low 0.237.
- Validation 2022–23 fell ($514 → $104), and ALL20 was much worse ($3,733 → $553 for 2022–26).
- **Reading:** a consistent risk-reduction tool (DD lower in every period tested), but not a consistent profit
  improvement. Not adopted. The shadow run should record the vol label so this can be judged on forward data.

## 3. Trade post-mortem (E6 lab trades 2014–26: 3,277 trades, 1,956 SL)
- **SL types:**
  - wrong from start (MFE < 0.3R): 36.9 %;
  - small dip (0.3–1R): 39.8 %;
  - right then wrong (MFE ≥ 1R): 23.3 %.
- **Fast stops** (< 4 h) are only 5.1 % of SLs, so stops are not too tight and noise is not the main cause.
- **Winners:** median MFE 2.65R.
- **Predictability** (≥ 10-point difference in train and the same direction later): **none**.
  - Side came closest: BUY has more wrong-from-start losses and SELL has more right-then-wrong ones (7.8 / 8.3 points
    in train, 11.3 / 13.3 later). This reflects the gold bull market.
- **Use:** an explanation tool for the journal and reviews, not a filter.

## 4. Execution quality
- **No real fills:** both projects are paper (5 paper trades in the old project; production SimBroker). Slippage
  cannot be measured yet.
- **Spread realism:**
  - the 5 live MT5 entry spreads averaged $0.29 (0.15–0.45);
  - the model gave $0.20–0.24 at the same minutes, so it is slightly optimistic;
  - M1 bar spread is a per-bar minimum (median $0.04), so the $0.20 floor does the work.
- **Impact on E6** (stops about $15–25): about 0.01R per trade. The +$0.40 stress keeps exp R at 0.18–0.38, so it
  is immaterial.
- **Impact on scalping** ($5 SL): about 4 % of R. It matters there.
- **Next:** when DEMO orders are switched on, log planned vs filled price, spread at fill and latency per order, and
  alert when the mean slippage exceeds the model. The tracker is to be built with that switch.
