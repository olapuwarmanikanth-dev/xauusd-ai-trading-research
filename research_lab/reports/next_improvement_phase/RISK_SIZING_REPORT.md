# Risk sizing report (E4a 0.5 %, E4b 1 %; $500)

## Expected vs actual risk per trade

| Exp | Policy | Trades | Expected risk | Actual risk mean | Actual % of balance (median / max) | Trades above expected |
|---|---|---|---|---|---|---|
| E1 | fixed 0.01 lot | 760 | ($5 = 1 % reference) | $24.13 | 3.13 % / 15.5 % | 747 |
| E2 | fixed 0.01 lot | 745 | ($5 reference) | $25.28 | 2.99 % / **45.9 %** | 712 |
| E5a | fixed 0.01 lot | 515 | ($5 reference) | $25.62 | 2.76 % / 19.3 % | 505 |
| E5b | fixed 0.01 lot | 660 | ($5 reference) | $26.62 | 1.51 % / 10.2 % | 517 |
| E6 | fixed 0.01 lot | 210 | ($5 reference) | $21.36 | 2.57 % / 11.5 % | 210 |
| **E4a** | 0.5 % of balance | **1** | $2.50 | $2.32 | 0.46 % / 0.46 % | 0 |
| **E4b** | 1 % of balance | **116** | ~$5.00 | $5.20 | **0.98 % / 1.11 %** | 45 (cost overrun only, ≤ 1.11 %) |

Per-trade tables are in `experiments/*/report/risk_per_trade.csv` and `risk_per_trade_yearly.csv`.

## Does risk sizing work?
- **Mechanically, yes.**
  - With risk-% sizing, the RiskEngine never let a trade risk more than the policy. E4b's maximum was 1.11 %; the
    extra 0.11 % is spread plus slippage.
  - Trades that could not fit were rejected (fail closed). They were not forced to the minimum lot.
- **Practically, at $500, no.**
  - A $5 risk at the 0.01 minimum lot allows a stop of about $4.35/oz after costs. The agent's median stop is about
    $17/oz.
  - E4a: 10,400 decision cycles rejected as `below_min_lot_for_risk`; **1 trade in 13 years**.
  - E4b: 8,224 such rejections; 116 trades, **all between 2014-01 and 2020-02**. After early 2020 gold's higher price and
    volatility made every stop wider than $4.35, so E4b never traded again (validation, OOS and forward = 0 trades).
  - E4b P/L +$76.44 (PF 1.22, closed DD 10.2 %) on train-period trades only. This is not evidence of an edge.
- **Conclusion:**
  - Strict 1 % sizing on $500 is safe but makes the H1/H4 strategies untradeable.
  - Fixed 0.01-lot trading takes about 3 % of balance (median) per trade, which is 3× the budget. One E2 trade risked
    46 %.
  - The fix is either a lower-timeframe entry with stops of $5–8 (training T2), or an account size where 1 % covers
    the stop. Weakening the budget is not an option.
