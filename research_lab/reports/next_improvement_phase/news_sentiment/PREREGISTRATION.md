# NEWS HEADLINE SENTIMENT (local Ollama LLM) - pre-registration 2026-12-13

RESEARCH ONLY (NEXT). No production change. No paid API: the local Ollama model and a free public dataset.

## Data
- Sinha & Khandait gold news headlines (Hugging Face SaguaroCapital/sentiment-analysis-in-commodity-market-gold),
  10,570 headlines dated 2000-02 .. 2019-02, license CC-BY-NC-ND (research use only).
- Saved in NEXT data/external/gold_news_sinha (train sha b1a169fe..., test sha 65b0f4ab...).
- Each headline has only a DATE (no time) and human "Price Sentiment" labels.
- Gold prices: NEXT D1 store.

## Classifier
- Ollama qwen2.5:1.5b (the model configured in [ai]), temperature 0, fixed seed.
- Prompt: is the headline bullish / bearish / neutral for the gold price over the next day.
- Batches of headlines, numbered. A missing or garbled answer counts as neutral.
- The labels are produced BEFORE any return is looked at.

## Signal (no look-ahead)
- Daily score S_D = (bullish - bearish) / headlines on date D.
- Trade on D+1 from the D+1 open to the D+1 close, side = sign(S_D); S_D = 0 -> no trade.
- Cost: $0.15 spread + $0.05 slippage per side.
- Robustness: D+2 (skip one day).
- R unit: the D+1 return divided by ATR(14) of the D1 bars up to D.

## Periods
- Discovery 2000-2010.
- Validation 2011-2014.
- OOS 2015-2019.

## Benchmarks
1. Human labels (positive / negative) through the same pipeline. This is the upper bound of the data.
2. Random labels: 200 shuffles of the LLM labels across headlines. Placebo p95.
3. Always long on the same trade days (gold drift).
4. Same-day (D) correlation. This is a sanity check that the LLM reads headlines correctly; it is NOT tradable.

## Pass rule (fixed now)
USEFUL only if ALL of these hold:
- Validation and OOS mean R > 0;
- OOS t >= 2.0;
- OOS total R above the random p95;
- OOS mean R above always-long on the same days.
Otherwise REJECTED.

A USEFUL result would still need a free live headline source and a separate operator approval before any
production use. LLM / human label agreement is reported.
