# Research report: ROBUST4 tie-break robustness (2026-12-10). Verdict: FRAGILE (a selection / robustness failure)

- **Pre-registration:** `PREREGISTRATION.md` (sha 22c50b37…0a05), written before the run; the criteria were fixed in advance.
- **Code and data:** `tiebreak_study.py` → `results.json` (753 s).
- **Engine and costs:** canonical sha-locked `portfolio_account.simulate`, production risk rules. Spread, slippage and swap are included; commission is 0 (verified broker setting).

**Ties are common.** 1,528 of 5,836 signals (26 %) share an entry time with another strategy, across 695 timestamps. The largest pair is bos_choch + simple_momentum, with 247 ties.

## Results (with swap is the primary case)

| Scenario | Pre-registered order | 24 priority orders: latch share | Net p5 / p50 / p95 | Random tie resolution (300 runs): latch share | Net p50 | Pre-registered order's percentile |
|---|---|---|---|---|---|---|
| B $10k, with swap | +$19,631, DD 14.75 %, no latch | **95.8 %** | $3,284 / $3,722 / $5,738 | **98.0 %** | $3,945 | 96th / 100th |
| A $2.5k, with swap | +$2,095, DD 13.0 %, no latch | 83.3 % | $57 / $305 / $2,024 | 89.3 % | $362 | 96th / 99th |
| B $10k, no swap | +$29,566, no latch | 79.2 % | $5,728 / $6,776 / $30,299 | 83.3 % | $7,537 | 88th / 99th |
| A $2.5k, no swap | +$3,512, no latch | 62.5 % | $999 / $1,412 / $3,511 | 67.0 % | $1,344 | 92nd / 97th |

- **Latched runs stop trading for good.** The latch typically hits around 2014, and their "positive net" is only the profit made before that point.
- **The median drawdown is 15.2–15.3 %, sitting right on the 15 % hard latch.**

## Interpretation

- The reported ROBUST4 account result (+$19.6k, no latch) is a **lucky tail**: about the 96th–100th percentile of equally valid tie-break orders.
- In about 96–98 % of those orders, the same trades hit the 15 % hard latch.
- The account-level figure therefore measures the **ordering choice, not the strategies**. It must not be used as evidence.
- Only order-free statistics are valid, such as per-trade R per strategy.
- ROBUST4, E6 and PAIR remain **unproven and research-only**.
- No strategy, filter or risk rule was changed because of this result. Lowering risk to escape the latch would be a new hypothesis, and it would need its own pre-registration.
