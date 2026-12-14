# Research report: entry-fill difference between the paper engine and the backtest (2026-12-10)

**Question.** In the lifecycle lab, paper P/L differed from the reference replay by $0.51–1.40 per 0.01 lot, and the difference was exactly the entry price. Is this a bug, and is the paper engine optimistic?

## Cause (from the code)

Exits and swap were identical in all cases. Spread and slippage are applied the same way by both and cancel out. The two engines differ only in **when** the entry fills:

| Engine | Fill rule | Bar used for a 01:00 H4 close |
|---|---|---|
| Paper engine (`TraderAgent`, every M15) | Decides at about 01:00:05 and fills at the **last completed M1 close** | Close of the 00:59 bar |
| Backtest / reference (`xr/engine.py`) | Market order fills at the **open of the first M1 bar after** the decision time ("never a price already in the past") | Open of the 01:01 bar |
| A real order sent at 01:00:05 (estimate) | Fills inside the 01:00 bar | Open of the 01:00 bar |

## Measurement

`fill_parity_study.py` → `results.json`, 21,774 lab trades with all three prices, 2004–2026. Δ is in USD per 0.01 lot, signed so that **Δ > 0 means the later fill is worse** for the trade.

| Comparison | Mean Δ | t | 95 % of \|Δ\| below |
|---|---|---|---|
| Reference − paper | **+$0.061** | 10.6 | $1.40 |
| Live estimate − paper | +$0.001 | 2.5 | $0.10 |
| Reference − live estimate | +$0.060 | 10.5 | $1.38 |

- **Pattern:** in the first minute after an H4 close, price tends to keep moving in the signal's direction. This is significant (t > 2) for 11 strategies, including ema_stack_pullback and simple_momentum H4.

## Conclusion

- **Not a bug.** The $0.51–1.40 cases lie inside the normal band (p95 = $1.40).
- **The paper engine is not optimistic against a realistic fill.** It matches the live estimate to within $0.001 on average.
- **The backtest evidence is slightly conservative.** It fills about one minute late, costing about $0.06 per 0.01 lot per trade. That is small compared with typical risk of $20–60 per 0.01 lot.

**Recommendation:**
- keep the conservative backtest convention;
- keep the lifecycle check "P/L difference = entry-fill difference";
- no engine change.

**NOT VERIFIED:**
- real broker latency, requotes and slippage;
- the real fill distribution.

Both need DEMO or live fills, which are not authorised. The live estimate is a model, not an observation.
