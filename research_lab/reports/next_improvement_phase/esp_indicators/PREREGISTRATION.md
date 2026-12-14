# ESP + indicator conditions - pre-registration (2026-12-11, research only)
Anchor: ema_stack_pullback H4 trades 2004-2026 (signal_conflict/trades_full, 1,172), value of each indicator on the last H4
bar closed at the fill time (known at entry). Direction-aware where marked (value x direction or mirrored for shorts).
Indicators (10): ADX14 | RSI14 (dir: shorts use 100-RSI) | ATR14 percentile in trailing 500 H4 bars | distance close-EMA50 in ATR (x dir)
| EMA200 slope over 20 bars in ATR (x dir) | MACD histogram in ATR (x dir) | Bollinger(20,2) width percentile (500 bars)
| D1 trend agreement (D1 close vs D1 EMA50, x dir; D1 bar closed before entry) | session of entry hour UTC (Asia 0-7, London 7-13, NY 13-21, Late 21-24)
| day of week.
Numeric indicators: terciles with cut points from DISCOVERY 2004-2014 only; categorical: their own groups.
Test per indicator: best vs worst group chosen on DISCOVERY; difference of mean R must have the same sign in VALIDATION 2015-2019 and
OOS 2020-2026; Welch z on 2015-2026 combined (not used for choosing); Holm over 10 indicators.
USEFUL only if: same sign in V and O, Holm p < 0.05 on 2015-2026, and the kept group has n >= 100 in 2004-2026.
USEFUL = account test next (as a filter); never a production change from this study.
