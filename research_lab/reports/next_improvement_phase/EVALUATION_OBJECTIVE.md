# Evaluation objective (operator clarification, 2026-12-08)

The objective of the XAUUSD agent is **real, sustainable net profit while surviving the market**. Risk management is
a tool that protects capital; it is not the end goal. Every experiment and strategy in this phase is judged on ALL of
the dimensions below together - no single number decides.

| # | Dimension | Measured by | Minimum to count as "supported" |
|---|---|---|---|
| 1 | Net expectancy after all costs | mean R and $ per trade after spread, slippage, swap | > 0, and > 0 under +$0.40 cost stress |
| 2 | Net profitability | net $ and return % on $500 | positive in validation, OOS and forward separately |
| 3 | Statistical confidence | t-stat, Bonferroni-adjusted p, random-direction benchmark, Monte Carlo P(loss) | benchmark p < 0.05; MC P(loss) < 5 % |
| 4 | Robustness across years / regimes | % profitable years, per-regime expectancy, top-10 trade share | majority of years positive; top-10 share < 50 % |
| 5 | Path robustness (new, from E1 vs E2) | result spread across small execution / sequencing perturbations | sign of the result must not flip |
| 6 | Risk-adjusted return | return / max DD (MAR), profit factor | MAR > 1 over the test period; PF >= 1.2 |
| 7 | Drawdown and survival | max DD %, min equity, DD-stop events | max DD <= 25 % on $500 at the chosen risk |
| 8 | Scalability | risk-% sizing honoured (actual risk <= budget) at $500 and larger balances | no trade above budget; min-lot rejections reported |

Rules:
- A profitable strategy is not rejected only because another one returns more; return is weighed with DD,
  confidence and consistency.
- Historical profit is never raised by fitting on OOS/forward data or by weakening risk controls.
- NO_TRADE is valid when no candidate meets the bar.
- Profitability is never claimed without the statistical evidence above.
