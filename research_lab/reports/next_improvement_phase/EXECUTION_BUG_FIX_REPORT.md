# Execution bug fix report (NEXT phase, research copy)

## Bug
In production, the execution reference price for both BUY and SELL orders came from the same side of the quote. As a
result:
- Fills, the slippage guard and stop/target checks were asymmetric between BUY and SELL.
- The agent journal and the engine disagreed on exits: E1 reconciled only 706 of 760 exits with the engine.
- 54 E1 trades were closed by `slippage_guard`, which is an artefact of the wrong reference price.

## Fix (research copy only; production unchanged)
- The reference price is now the **ask for a BUY** and the **bid for a SELL**, for entry, guard and exit.
- The symmetric `exec_ref` is used in every NEXT experiment (E2 onwards).

## Evidence

| | E1 (production execution) | E2 (fixed) |
|---|---|---|
| Trades | 760 | 745 |
| Exits reconciled with the engine | 706 / 760 | **745 / 745** |
| `slippage_guard` exits | 54 | 0 |
| Final balance ($500 start) | $2,114.29 | $536.04 |
| Profit factor | 1.159 | 1.003 |
| Random-direction benchmark p (100 runs) | - | 0.42 |
| Max closed DD | 78 % | 95 % |

- **Path dependence:** E1 and E2 share only 455 identical trades; about 300 differ on each side
  (`execution_fix/e1_vs_e2_trades.csv`). A different exit frees the single position slot at a different time, so all
  later trades change.
- **Conclusion:** E1's +$1,614 was not a robust edge. It depended on the bug-driven path. With correct execution the
  full 19-strategy universe is roughly break-even (PF 1.003).

## BUY / SELL symmetry
- **Execution is symmetric after the fix.** Every exit reconciles, and fills use the correct side of the quote.
- **P/L is not symmetric** (E2: BUY +$1,328 on 416 trades, SELL −$1,292 on 329 trades). This is a property of the
  strategies in a 2014–2026 gold bull market, not of execution. The same pattern appears in every experiment:

| Exp | BUY P/L | SELL P/L |
|---|---|---|
| E5a | +$2,348 | +$326 |
| E6 | +$808 | +$24 |
