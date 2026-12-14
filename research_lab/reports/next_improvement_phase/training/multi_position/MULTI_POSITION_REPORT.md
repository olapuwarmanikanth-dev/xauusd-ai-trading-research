# Multi-position study: what if every setup is taken at 0.01? (research only; 2026-12-09)

## Inputs and caveats
- **Input:** lab trades of the 20 strategies, 2014–2026, P/L at 0.01 lot including costs. $500 start.
- **Margin model:** 1:100. A position is refused when there is not enough free margin.
- **Lab trades ≠ agent replay.** Lab parameters were fitted on train, so train is in-sample, and lab results are more
  optimistic than the agent replay (agent E2 on one position: $536).
- **Use:** compare the variants with each other on the same data. Do not read the absolute $ figures as expected
  results.

## Results: ALL 20 strategies

| Variant | Trades | Final | PF | Closed max DD | DD if all open stops hit | Max open | Worst day | Years + |
|---|---|---|---|---|---|---|---|---|
| ONE (today) | 1,034 | $4,450 | 1.28 | 57.8 % | 59.9 % | 1 | −$318 | 9/13 |
| MAX3_ANY | 2,998 | $11,261 | 1.26 | 55.0 % | 59.6 % | 3 | −$517 | 9/13 |
| MAX3_SAME (no hedge) | 2,676 | $12,105 | 1.32 | 64.5 % | 70.8 % | 3 | −$517 | 11/13 |
| UNLIMITED (breaks the 3-leg rule) | 418 | **$2.62 (account dead in 2014–15)** | 0.87 | 99.6 % | 137 % | 37 | −$384 | – |
| FLIP (opposite signal closes) | 867 | **$9.37 (dead)** | 0.80 | 98 % | – | 1 | – | – |
| ONE_EOD (flat at 20:45) | 1,279 | **$8.12 (dead)** | 0.89 | 98 % | – | 1 | – | – |
| MAX3_EOD | 988 | **$9.12 (dead)** | 0.86 | 98.5 % | – | 3 | – | – |

## Results: E6 approved 3 strategies

| Variant | Trades | Final | PF | Closed max DD | DD if all open stops hit | Max open | Worst day | Years + |
|---|---|---|---|---|---|---|---|---|
| ONE (today) | 587 | $2,890 | 1.28 | 54.6 % | 56.7 % | 1 | −$284 | 10/13 |
| MAX3_ANY | 1,477 | $4,815 | 1.20 | **79.7 %** | 86.0 % | 3 | −$546 | 9/13 |
| MAX3_SAME | 1,423 | $4,284 | 1.19 | 79.8 % | 85.5 % | 3 | −$546 | 9/13 |
| UNLIMITED (breaks the rule) | 3,277 | $17,268 | 1.40 | 40.2 % | 41.0 % | **31** | −$715 | 11/13 |
| FLIP | 674 | $2,187 | 1.19 | 53.0 % | 55.1 % | 1 | −$284 | 10/13 |
| ONE_EOD | 1,581 | $735 | 1.03 | 81.3 % | 92.9 % | 1 | −$115 | 9/13 |
| MAX3_EOD | 1,506 | **$2.62 (dead)** | 0.89 | 99.7 % | – | 3 | – | – |

## Findings
1. **More positions multiply both the edge and the risk.**
   - Net rises (ALL20: $3,950 → $10,761) but PF does not improve (1.28 → 1.26).
   - For E6, the drawdown jumps from 55 % to 80 %.
   - Each position risks about $15–25 at 0.01 lot, so 3 open positions put about 10–15 % of $500 at risk at once.
     The worst day reaches about −$517 to −$546.
2. **UNLIMITED is not safe.** With all 20 strategies the account died in 2014–15 (up to 37 positions open). E6
   survived only because its path was favourable, with 31 positions open at once. It breaks the 3-leg rule and is
   rejected.
3. **Where to close each trade:** at the trade's own plan (its SL / TP / expiry).
   - **Closing at the end of the day kills the edge:** every EOD variant is dead or close to it. This matches the old
     project (BE, trailing, time stop and daily target were all worse).
   - **Closing on an opposite signal (FLIP)** killed the ALL20 account and was worse than ONE for E6.
4. **Hedging** (a BUY and a SELL open together, MAX3_ANY) is not worse than same-direction-only (MAX3_SAME).
   Same-direction-only increases the drawdown on ALL20.
5. **Under the operator's risk rules** (1 % = $5 per trade, $10 daily loss on $500), none of the multi-position
   variants is allowed: one 0.01 position alone already risks 3–5 %.
6. **Conclusion:** concurrency is a scaling tool, not an edge. Use it only after an edge is proven, and only with a
   portfolio heat cap (total open stop risk ≤ X % of equity, X chosen on train), at most 3 legs, and a larger account
   or smaller stops.
   - **Next research item:** a heat-capped MAX3 variant, pre-registered.

## Same-direction adding (operator follow-up, 2026-12-09)

New variants:
- **SAME_UNLIMITED:** every new setup in the direction of the open positions; opposite setups are skipped while
  positions are open.
- **PYRAMID:** add only while every open leg is in profit.
- **AVGDOWN:** add only while the open legs are in loss. Information only; forbidden by the safety rules.

| Universe | Variant | Trades | Final | PF | Closed DD | DD if all stops hit | Max open | Worst day | Years + |
|---|---|---|---|---|---|---|---|---|---|
| ALL20 | ONE (today) | 1,034 | $4,450 | 1.28 | 57.8 % | 59.9 % | 1 | −$318 | 9/13 |
| ALL20 | SAME_UNLIMITED | 15,092 | $57,521 | 1.28 | **84.3 %** | **107 %** (stop-out) | **69** | **−$3,400** | 10/13 |
| ALL20 | **PYRAMID_MAX3** | 2,528 | $5,765 | 1.15 | **48.5 %** | 52.1 % | 3 | −$495 | 10/13 |
| ALL20 | PYRAMID_UNLIMITED | 4,247 | $17,775 | 1.31 | 56.2 % | 68.4 % | 15 | −$540 | 11/13 |
| ALL20 | AVGDOWN_MAX3 (forbidden) | 1,499 | $7,711 | 1.38 | **73.7 %** | 74.4 % | 3 | −$453 | 10/13 (validation −$57) |
| E6_3 | ONE (today) | 587 | $2,890 | 1.28 | 54.6 % | 56.7 % | 1 | −$284 | 10/13 |
| E6_3 | SAME_UNLIMITED | 3,143 | $14,274 | 1.34 | 36.4 % | 37.2 % | 31 | −$715 | 10/13 |
| E6_3 | **PYRAMID_MAX3** | 1,233 | $4,404 | 1.22 | 57.7 % | 62.0 % | 3 | −$372 | 9/13 |
| E6_3 | PYRAMID_UNLIMITED | 1,498 | $5,209 | 1.22 | 44.2 % | 46.2 % | 10 | −$477 | 10/13 |
| E6_3 | AVGDOWN_MAX3 (forbidden) | 794 | $3,417 | 1.26 | 57.2 % | 63.8 % | 3 | −$334 | 10/13 |

### Findings
- **Unlimited same-direction adding is the most dangerous.**
  - ALL20: 69 positions open at once.
  - If all stops were hit together the loss would be larger than the account (stop-out).
  - Worst day −$3,400.
  - The large final figures exist only because the path happened to survive. This breaks the 3-leg rule and is
    rejected.
- **Pyramiding (adding only to winners) behaves best among the concurrency rules.**
  - ALL20 PYRAMID_MAX3 is the only variant whose DD is below ONE (48.5 % vs 57.8 %), with more profit.
  - For E6 it adds profit at a similar DD.
  - This matches classic trend-following practice: add to winners, never to losers.
- **Averaging down** raises the DD (ALL20: 73.7 %) and loses in validation. It stays forbidden.
- **Status:** PYRAMID_MAX3 (≤ 3 legs, every open leg in profit, fixed 0.01 per leg) becomes a **candidate** for the
  2004–2013 never-seen test and the agent replay.
  - Not proven: lab trades, in-sample train.
  - It must also respect a total open-risk (heat) cap.

## The operator's exact scenario with the AGENT's own confirmed setups (`agent_setup_stacking.py`)

**Source.** Every setup the agent fully confirmed in the E4a replay: all rules passed and only 0.5 % sizing refused
it. That gives **6,410 unique setups in 13 years**, about 2 per trading day.
- 3,418 BUY, 2,992 SELL.
- The agent's own SL / TP / expiry, average risk $23.91 per 0.01 trade.
- Taken independently: 3,862 SL, 1,255 TP, 1,293 expire.

**Caveat.** The agent's quarantine and its own-trade discipline (cool-down, max trades per day) are not re-applied,
because E4a had no trades. So ONE here ($2,460) is not the E2 replay ($536).

| Variant | Trades | Final | PF | Closed DD | DD if all stops hit | Lowest equity | Max open | Worst day | Years + |
|---|---|---|---|---|---|---|---|---|---|
| ONE (today) | 894 | $2,460 | 1.16 | 77.8 % | 81.9 % | $163 | 1 | −$227 | 8/13 |
| **STACK_ALL (every BUY and every SELL setup, 0.01 each)** | 3,819 | **$14.43, dead in 2022** | 0.99 | 99.5 % | 100 % | $14 | 19 | −$294 | 4/9 |
| STACK_SAME (same direction only) | 4,164 | $10,629 | 1.17 | **90.0 %** | 94.8 % | $185 | 21 | **−$1,097** | 8/13 |
| STACK_ALL_MAX3 | 2,492 | $4,095 | 1.10 | 83.3 % | 86.5 % | $211 | 3 | −$539 | 10/13 |
| STACK_SAME_MAX3 | 2,132 | $4,696 | 1.14 | 79.8 % | 84.9 % | $296 | 3 | −$535 | 9/13 |
| **PYRAMID_MAX3** (add only while open legs are in profit) | 1,959 | $4,947 | 1.16 | **69.6 %** | 72.0 % | **$457** | 3 | −$493 | 8/13 |

**STACK_ALL year by year.**
- 2014–2017: $500 → $2,720.
- 2018–2020: losses.
- 2021: −$1,254 (−92.5 %).
- 2022: dead at $14.
- Taking every setup in both directions multiplies the near-zero edge (PF 0.99) by up to 19 open positions.

**STACK_SAME** survived only through a 90 % drawdown: $2,928 in 2017 fell to $391 in 2022, with a worst day of
−$1,097.

**Verdict.**
- The operator's scenario (add 0.01 on every confirmed setup in the same or both directions) **does not create
  profit by itself.** It amplifies whatever edge exists. Here the edge is weak, so the result is ruin (STACK_ALL) or a
  90 % drawdown (STACK_SAME).
- Only PYRAMID_MAX3 (≤ 3 legs, add only while every open leg is in profit) kept the account above $457 at all times.
  It is still a 70 % DD candidate, not a solution.
- Stacking can only come after T1 (better trade selection) and with a total open-risk (heat) cap.
