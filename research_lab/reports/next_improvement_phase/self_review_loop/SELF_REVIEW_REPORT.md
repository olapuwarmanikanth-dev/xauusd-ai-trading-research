# Self-review loop: walk-forward test (checklist item L; research only; 2026-12-09)

## Method
- Script: `self_review_walkforward.py`. Monthly decisions from 2008-01 to 2026-12.
- Data: lab trades of the 20 strategies, 2004–2026.
- Rule fixed before running (no tuning). A strategy is active in month M if, using only trades closed before M:
  - n ≥ 50;
  - exp R ≥ 0.10;
  - t ≥ 2.0;
  - the last 24 months have exp R > 0.
- Otherwise it is inactive, and it can return later.
- Trading: ONE position, 0.01 lot, $500, costs included.
- Benchmarks on the same months: static ALL20 and static E6_3.

## Result (2008–2026)

| Method | Trades | Final | PF | Max DD | Lowest | Years + | 2008–13 (clean) | 2014–21 (in-sample) | 2022–26 (clean) |
|---|---|---|---|---|---|---|---|---|---|
| SELF_REVIEW (monthly re-pick) | 1,079 | $1,917.78 | 1.09 | **86.4 %** | **$148.16** | 11/19 | +$116 | −$63 | +$1,365 |
| STATIC_E6_3 | 874 | **$3,329.72** | 1.24 | **32.3 %** | $497.60 | **15/19** | **+$680** | +$175 | +$1,974 |
| STATIC_ALL20 | 1,495 | $4,835.77 | 1.23 | 60.3 % | $406.15 | 14/19 | +$242 | +$1,055 | +$3,039 |

- **Active strategies per month:** on average 4.7, between 0 and 8 (2 months had none).
- **Most often active:** ema_stack_pullback (203 months), simple_momentum (199), ichimoku (170), bos_choch (143).

## Findings
1. **Monthly re-scoring is performance chasing.**
   - The loop adds strategies after their good run and drops them after their bad run, so it buys high and sells
     low.
   - Result: the worst DD (86 %), and an almost-ruin low of $148 in 2020.
2. **The fixed, ex-ante E6 set was far more robust.** It had a third of the DD, kept the balance above about $500 the
   whole way, and was positive in both clean periods.
3. **Lesson for the self-correcting agent:** self-correction must be slow and conservative.
   - Keep a validated core. Do not rotate it every month.
   - **Demote** only on strong statistical evidence of decay, not on a bad recent streak. Losing streaks of 10+ are
     normal at a 35 % win rate.
   - **Promote** only after all gates: never-seen period, random benchmark, cost stress, and at least 3 months of
     shadow.
   - Risk limits are never relaxed by the loop.
4. **No rule tuning was done after seeing this result.** Testing a "slower" rule on the same data now would be
   selection bias. The slow-loop design (above) is to be evaluated on forward and shadow data only.

## Status
- **Item L:** tested. The naive monthly loop is rejected.
- **Design for the forward test:** a conservative champion/challenger loop:
  - champion = E6 core;
  - a challenger replaces it only after passing every gate plus the shadow period;
  - demotion only through the existing quarantine with revalidation.
