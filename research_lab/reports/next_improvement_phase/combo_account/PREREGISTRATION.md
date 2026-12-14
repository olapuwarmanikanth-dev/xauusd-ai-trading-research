# Combination account test - pre-registration (2026-12-11, research only)
Sets (trades from signal_conflict/trades_full; agreement = same-side signal of the partner with fill in [fill - 8 h, fill]):
- BASE      : ema_stack_pullback H4 (ESP) alone
- ESP_OBV   : ESP trades confirmed by obv_trend H4  UNION  obv_trend trades confirmed by ESP (priority ESP)
- RSI_FI    : rsi_reversion H4 trades confirmed by force_index H4
- ESP_RSI   : ESP trades confirmed by rsi_reversion H4
Account: canonical xr/portfolio_account.simulate, $10,000, production [risk] limits (1 % / 3 % day / 6 % week / 15 % DD latch /
streak pause), variant ONE (one position), quarantine NONE, swap included (broker -12.6 long / -4.6 short USD per lot-night,
Wed x3). Periods run separately from $10k: D 2004-2014, V 2015-2019, O 2020-2026, plus FULL 2004-2026.
WINNER rule: among the 3 combos, those with NO latch in V and O, net > BASE in BOTH V and O, and net > 0 in every period;
winner = the best O net among them. If none qualifies: NO WINNER, BASE stays. A winner is only SUGGESTED for DEMO (operator decides).
