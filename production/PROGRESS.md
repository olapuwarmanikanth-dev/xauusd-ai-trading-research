# XAUUSD AI RESEARCH - progress (READ THIS FIRST every session; never redo DONE items)

Operator brief: the "MASTER PROJECT PROMPT" of 2026-12-05 (8 agents, phases 1-8, local, no paid AI at runtime,
8 GB RAM, LIVE_TRADING=false, never touch MyLwcProject or xau_strategy_lab). Explain in Telugu, code/docs English.
Update this file after EVERY completed step so an interrupted session resumes here.

## Environment (inspected 2026-12-05)
- Intel i5-6300U (2 cores / 4 threads), 7.9 GB RAM (~1 GB free while the trading runners, 2 MT5 terminals,
  dashboards, Chrome, VS Code run), C: 170 GB free, Windows 10 Pro, Python 3.14.8, git 2.56. Ollama NOT installed.
- Installed: pandas 3.0.6, numpy 2.5.3, pyarrow 26.0.0, streamlit 1.66.0, pytest 9.1.1, opencv-python-headless,
  youtube-transcript-api, yt-dlp. Missing: optuna (py3 wheel 5.1.0 available), matplotlib, scipy, plotly.
- Data source: ~/Downloads/xau_strategy_lab/data/clean/XAUUSD_{M1,M5,M15,H1,H4,D1}.parquet (2004-06 .. 2026-10-19;
  M1 complete from 2009). IMPORTANT: its `time` is labelled UTC but is MT5 SERVER time (EET, UTC+2/+3) -> the
  importer converts with xr/clock.py (EET_EU_DST).
- Existing research to reuse (read-only): MyLwcProject/data/research/* (AOX x3, CRT, open breakout, S3 studies),
  MyLwcProject/scripts/research/youtube_transcript.py (+ transcripts/frames in scripts/research/youtube/).

## Phase plan
1 setup/config/db/data import/basic engine | 2 strategy library + backtester | 3 metrics + validation |
4 optimisation (Optuna) | 5 video agent | 6 optional local AI | 7 dashboard + reports | 8 scheduler + final tests

## Status
- [IN PROGRESS 2026-12-05] PHASE 1. Files written: config/settings.toml, xr/{config,clock,db,safety,resources,
  engine}.py, xr/data/{store,importer,quality}.py, agents/data_agent.py, main.py, scripts/data_report.py,
  tests/test_phase1.py (+conftest). Tests: 14 passed (hang fixed: sqlite `with` does not close connections ->
  contextlib.closing; backup() rolls back a transaction left open by a failed statement).
- [DONE 2026-12-05] PHASE 1 COMPLETE. Import (DO NOT re-run): all 6 TFs -> data/historical (152 MB, UTC),
  2004-06-11 .. 2026-10-19, M1 7,074,883 rows, 0 bad OHLC, 0 duplicates; thin days ~1,200 per intraday TF over
  22 y (Sundays / holidays / thin 2004-08 M1). Check: D1 bars open 21:00 UTC in summer = 00:00 server (clock OK).
  reports/data_quality.md written. README.md, requirements.txt, scripts/setup_windows.ps1, docs/TELUGU_GUIDE.md.
  Tests 14 passed.
- [DONE 2026-12-05] ALL PHASES 2-8 IMPLEMENTED + VERIFIED: 22 tests pass; real-data smoke OK (docs/VERIFICATION.md,
  logs/smoke.log). Scheduler writes the report after the queue drains. DB now holds 17 library strategies,
  donchian_breakout H4 optimise/validate results.
- [DONE 2026-12-05] operator: "give the agent all old strategies + YouTube strategies and train": scripts/
  import_prior.py (DO NOT re-run needed; idempotent) -> 8 transcripts (real ids, 7 testable, Hindi MSNR has no
  rules) + extraction, 10 prior strategies (origin prior:MyLwcProject / prior:xau_strategy_lab) with verdicts and
  evidence paths; reports now list them. Optimise jobs deduped per family x TF. QUEUED: 34 optimise (17 families x
  H1, M15, 6 trials) + 8 develop (videos) -> each optimise queues its validate; report when the queue drains.
  RUNNING: scheduler detached (pythonw pid 5620, `python main.py scheduler run`). Check progress:
  `python main.py scheduler status`; stop: `python main.py scheduler stop`. If the PC restarts: run
  `python main.py scheduler run` again (interrupted jobs are re-queued). Est. several hours (M15 slowest).
- [DONE 2026-12-05, operator approved] (1) optuna 5.1.0 installed (used automatically). (2) Ollama 0.40.21
  (winget) + qwen2.5:1.5b (986 MB) - direct test answered in 11.5 s; settings [ai] guard: no model load below
  2,500 MB free RAM (normal while trading tools run -> rule-based fallback). (3) Task Scheduler
  "XAU_AI_Research_Scheduler" at logon +5 min, below-normal priority; scheduler single-instance lock
  (logs/scheduler.lock, verified: 2nd copy exits). Scheduler restarted (pythonw pid 6844). (4) full cycle RUNNING,
  est. 12-16 PC-on hours. Cleanup: MyLwcProject/scripts/research/youtube videos/frames/sheets deleted on request
  (3.7 GB -> 344 KB, transcripts kept). Salesforce skeleton files in MyLwc root: unrelated, NOT deleted (ask).
- [DONE 2026-12-05] Internet loss: research jobs need no internet; video jobs now raise ConnectionError on network
  failure -> scheduler re-queues them without using an attempt (offline jobs go last). Test added: 23 passed.
  Active from the next scheduler start (running pid 6844 still has the old code; training jobs are unaffected).
- [DONE 2026-12-05] Coverage gaps closed (operator list): new families bos_continuation, ema_stack_pullback
  (EMA 9/21/50/200), sr_break_retest; categories VWAP+RSI = hybrid:vwap_reversion+rsi_reversion, Trend
  confirmation = mtf:{ema_pullback,donchian_breakout,sr_bounce}. 20 families now; 23 tests pass. Queued 14 more
  optimise jobs (7 x H1/M15). Scheduler restarted with new code: pythonw pid 8868 (6844 stopped; its job re-queued).
  Queue now ~55 jobs -> estimate 16-20 PC-on hours.
- [DONE 2026-12-05] Concept learning (operator: "learn the 5 concepts from online/YouTube"): VideoAgent.search /
  learn_concept (yt-dlp ytsearch, no API key); scripts/learn_concepts.py (DO NOT re-run; idempotent) -> 20 videos,
  19 transcripts tagged concept:<name>, extracted. docs/CONCEPTS.md = rules used + 19 sources. Variants found and
  queued: mtf:bos_continuation H1/M15, ema_stack_pullback M5, mtf:ema_stack_pullback M15 (jobs 68-71).
  Queue: 59 queued + 1 running.
- [DONE 2026-12-05] Batch 2 (operator: "add the 18"): strategies/library2.py = 20 families (silver_bullet,
  power_of_3, ote_fib, orb_ny, supertrend, ichimoku, psar, adx_dmi, stochastic, squeeze_breakout, pivot_points,
  round_numbers, inside_bar, candle_patterns, double_top_bottom, wyckoff_spring, heikin_ashi, monday_gap_fade,
  dow_seasonal, nfp_breakout [NFP = rule-based first-Friday dates; calendar file covers only 2025-07..2026-10])
  merged into FAMILIES (40 families) + SPACES2. 23 tests pass (no-look-ahead over all). Queued 34 optimise jobs
  (intraday-time ones M15 only, dow_seasonal H1). Concept learning batch 2: YouTube returned IpBlocked for all 19
  -> IpBlocked/RequestBlocked/TooManyRequests now retryable; 19 video jobs queued, retried every 2 h (SQL NULL bug
  in the new filter fixed). Scheduler restarted: pythonw pid 1188. Queue 112 + 1 running (13 done).
  Est. remaining ~35-45 PC-on hours.
- [DONE 2026-12-05] Operator test: Heikin Ashi colour always-in-market (green BUY / red SELL, reverse, no SL/TP),
  scripts/research_heikin_ashi.py -> reports/rankings/heikin_ashi.md (DO NOT re-run). 2014..2026-10, $500:
  M5 -$86,076 / M15 -$28,127 / H1 -$4,682 (confirm 2: -$573) = costs + whipsaw. H4 confirm1 +$2,674 (PF 1.11,
  train +$83, val +$708, OOS +$1,124, 2026 +$759) but max DD 86 % (balance $122 in 2019). D1 confirm2 +$1,244
  (PF 1.18, 487 tr, train +$245, val +$514, OOS +$574, 2026 -$89, max DD 50 %). Only H4c1 and D1c2 positive in
  all three splits; both: no stop = unbounded risk per trade; not yet through Agent 7 (MC / cost stress / stability).
- [DONE 2026-12-05] Operator test (RESEARCH ONLY, forbidden live): HA add 0.01 BUY per green / SELL per red, never
  close, from 2024-11-01: scripts/research_ha_accumulate.py -> reports/rankings/ha_accumulate_2y.md. With $500,
  1:100, stop-out 50 %: EVERY TF stopped out in Nov 2024 (M5 day 1, M15 11-04, H1 11-06, H4 11-25, D1 11-21).
  Unlimited-capital view (swap excluded!): net-long gold exposure in the 2024-26 rally; M5 136,793 positions,
  floating +$3.64 M at 2026-04 -> +$1.41 M at the end, worst -$23,419, margin $161,924; D1 504 positions +$24,259,
  worst -$732, margin $2,238. Swap on tens of thousands of open positions would dominate. Not a strategy.
- [DONE 2026-12-05] H4 HA stop-and-reverse monthly 2024-11..2026-10 from $500 (inline, not saved as file):
  confirm1 711 tr +$2,085.98 (end $2,585.98), 19/24 positive months, max DD ~19 %; confirm2 471 tr +$3,559.02
  (end $4,059.02), 15/24 positive, DD 68 % (2025-08, balance $322.60). Swap not included.
- [DONE 2026-12-05] HA + colour stop (operator): long SL = each red candle's low - $5 (only raised), short = green
  high + $5; M1 stop checks. scripts/research_ha_sl5.py [START] [TF...]. Last 2 y from $500: H4 347 tr +$1,450
  (14/24 months +, DD 37 %, worst trade -$93); H1 1,050 tr +$1,969 (DD 28 %); M15 -$411 (DD 206 %); D1 -$96.
  12 y (2014..2026-10): H4 1,515 tr +$2,558, ALL splits + (train +$581, val +$292, OOS +$1,193, 2026 +$493), max DD
  52 %, losing years 2015/2017/2018; H1 +$1,070 but train -$804, DD 181 % (only 2025-26 positive). Candidate for
  Agent 7: H4 HA colour-stop (not yet validated: MC / cost stress / stability).
- [STATUS 2026-12-05 10:33 IST] autostart worked after the PC was off (scheduler started 10:22). Jobs: optimise
  24 done / 62 queued, validate 1 done (donchian H4 FAILED) / 23 queued, video 19 waiting (YouTube block), develop 8.
  Change: validate jobs now run BEFORE remaining optimise jobs (results arrive earlier). Scheduler restarted
  (pythonw pid 5324; the interrupted donchian M15 optimise was re-queued). 23 tests pass.
- [DONE 2026-12-05] Agent 7 on H4 HA colour-stop: scripts/validate_ha_sl5.py (research_ha_sl5.run got cost_mult/buf
  params) -> reports/rankings/ha_sl5_validation_H4.md (DO NOT re-run). VERDICT FAIL (monte_carlo, max_drawdown).
  PASS: PF train 1.12 / val 1.18 / oos 1.33, expectancy + all splits, 9/12 years +, cost stress x2 PF 1.27,
  monthly 53/54/67 %, buffer stability 4/5 ($10 train PF 0.96). FAIL: max DD 52/40/31 % (limit 35), MC p95 DD 116 %
  (p5 net +$471). Edge = longs (+$2,430, 672 tr) vs shorts -$365 (685 tr) -> mostly gold's bull drift, not a timing
  edge. Not a candidate at 0.01 lot on $500. Possible follow-up (operator decides): long-only + 1 % risk sizing.
- [OLD NOTE] PHASE 2 plan: strategy library (strategies/ as parametrised families on closed bars only: EMA cross, EMA
  pullback, RSI, MACD, Bollinger, ATR breakout, Donchian, Asian/London/NY range breakout, liquidity sweep, FVG,
  order block, BOS/CHOCH) + backtest runner writing backtest_runs/trades to SQLite (config_hash dedup) + tests
  (no-look-ahead test: signals unchanged when future bars are removed). No new packages needed.
- [DECISION 2026-12-05] Operator: keep ONE job at a time, smooth (no parallel workers / pruning / cache changes).
  Scheduler stays single-instance, below-normal priority.
- [STATUS 2026-12-05 16:45 IST] optimise 29 done / 57 queued; validate 29 done -> ALL 29 FAILED (17 base families
  H1 + 11 M15 + donchian H4; train PF 0.58-1.19, none positive in all splits). BUG FIXED: pass detection grouped
  checks by added_utc second -> showed liquidity_sweep H1 / fvg_retest H1 as passed although both failed. Now each
  validation run has detail_json.vid; decision agent + dashboard group by it (old rows without vid never count as
  passed). Test added: 24 pass. Scheduler restarted (fvg_retest M15 optimise re-queued).

## 2026-12-05 11:30 UTC - Agent 9 Market Analyst (DONE)
- NEW `xr/data/mt5_feed.py`: READ-ONLY MT5 bars (initialize/symbol_select/copy_rates_from_pos only; test enforces the
  call whitelist). `python main.py data update [TFs]`. Store now runs to 2026-12-04 21:00 UTC (M1 back-filled, only
  weekend/holiday gaps).
- NEW `agents/analyst_agent.py` + `python main.py analyze [--quick]` + dashboard tab "Market analysis":
  regime (H4 trend/ADX, H1 vol percentile, session or MARKET CLOSED), knowledge of every tested family x TF
  (train/val/OOS, verdict, fail reasons, regime R), regime-fit ranking, last-120-day edge (top 5), setups on the last
  closed bar with entry/SL/target/valid-until/ACTIVE|EXPIRED + 12-y verdict. Report: reports/daily/analysis_*.md.
- Scheduler job kind `analyze` (data update, then analyse; runs FIRST; auto-enqueued every 4 h on weekdays; MT5 absent
  -> analyses stored bars). Scheduler set to stop after job 34 and a waiter (pid 6096) restarts it with the new code.
- Tests 26 passed.
- First real analysis (bars to Fri 12-04): H4 UP, ADX 17.6 (no trend strength), H1 vol high (78th pct), price 3784.
  Active setups: double_top_bottom H1 BUY 3784.5 SL 3748.4 TP 3856.6; fvg_retest M15 BUY 3783.6 SL 3763.5 TP 3844.8 -
  both NOT validated; no family has passed 12-y validation yet -> information only, NO TRADE edge.

## 2026-12-05 12:10 UTC - GitHub + classic strategies batch 3 (DONE, training queued)
- Sources searched via the public GitHub API: freqtrade/freqtrade-strategies (5.7k stars, 32 files read as TEXT only,
  no third-party code executed), EA31337 forex strategy list, backtrader/QuantConnect classics.
- NEW `strategies/library3.py`: 39 families re-coded from the published rules, mirrored for shorts, common ATR SL +
  RR exits. 20 freqtrade (adx_momentum, adx_smas, awesome_macd, bband_rsi, cmc_winner, cluc_bb, stoch_adx_scalp,
  simple_momentum, hammer_reversal, ema_ha_cross, tema_bb, td_sequential, hlhb, power_tower, swing_cci_rsi,
  trend_rider, macd_ratio, multi_rsi, bandtastic, ema_skip_pump) + 19 classic (connors_rsi2, williams_r,
  keltner_breakout, dual_thrust, elder_impulse, aroon, hull_ma, kama_cross, zscore_reversion, fisher_transform, vortex,
  alligator, envelopes, demarker, force_index, elder_ray, obv_trend, rvi, rsi_divergence). SOURCES3 = source +
  original rule for each (stored in strategies.origin/description). Library total 79 families; all pass no-look-ahead.
- 78 optimise jobs queued (39 x H1, M15); each is followed by validation. Queue: 135 optimise (avg 10 min) + validate
  (avg 8 min) -> ~40-45 PC-on hours.
- Analyst: setups show their source; new "Active-signal consensus" line (BUY bias / SELL bias / MIXED -> stand aside).
- Tests 26 passed.

## 2026-12-05 13:00 UTC - Agent 10 Method Learner + Trader Playbook (DONE)
- YouTube search (yt-dlp, 6 queries: XAUUSD live/today/weekly/top-down/scalping) -> 61 videos. 28 transcripts saved
  (15 en, 13 hi) in data/videos/live_analysis + DB; 33 others (IpBlocked / disabled) queued as video jobs (auto-retry).
- NEW agents/method_agent.py (`python main.py methods`, scheduler job `methods`, auto after each new transcript):
  30-method taxonomy (English + Devanagari), % of videos, typical workflow order, co-occurrence, evidence quotes ->
  knowledge/analysis_methods.json + docs/ANALYSIS_METHODS.md. 54 videos / 43 channels: candles 89 %, S/R 80 %,
  LTF entry 78 %, TP 76 %, SL 72 %, HTF bias 67 %, structure 61 %, breakout-retest 61 %, scenarios 59 %, news 56 %,
  liquidity 56 %, patterns 54 %, fib 48 %, RSI 46 % ... OB 22 %, FVG 19 %, pivots 7 %.
- NEW agents/playbook.py, used by the analyst report: D1/H4 structure + BOS + EMA trend -> bias; levels (H4 S/R
  clusters, PDH/PDL, PWH/PWL, round 50/100, pivots, Fib of last H4 leg), equal-high/low liquidity, unfilled H1 FVGs
  -> confluence zones; RSI/divergence; 4 scenario plans (pullback buy, rally sell, breakout/breakdown + retest) with
  entry/SL/TP1/TP2/RR/invalidation; verdict needs bias + RR >= 1.5 else WAIT. History stats 2015-2025 cached in
  knowledge/level_stats.json (PDH taken 50.4 %, close beyond when taken only 51.8 %; H1 FVG filled in 24 h 76.3 %;
  H4 swing high taken in 30 bars 74.9 %).
- mt5_feed: when the market is closed it also takes the final bar (symbol_info_tick, whitelisted in the safety test).
- Bug found + fixed: backspace chars from an escaped replace in method_agent regexes.
- Tests 27 passed.

## 2026-12-05 12:40 UTC - Operator: remove LAB bot/runner, free space, self-healing (DONE)
- @Mani_Gold_Lab_Bot / <LOCAL_DIR>/xau_runner REMOVED: task XAU_LAB_Runner stopped + unregistered, runner killed, LAB
  MT5 terminal closed, LAB steps removed from <LOCAL_DIR>/autostart\start_all.ps1. Backups in <LOCAL_DIR>/backups (runner zip,
  task XML, old start_all.ps1). MT5_Lab folder kept (lab data source). LAB demo <DEMO_LOGIN_3> still has 1 open BUY
  (entry 3785.15, server SL 3737.30) - not touched. P3 12-y and SELL results were already in xau_strategy_lab (no rerun).
- Space: pip cache purged + temp files > 2 days removed (305 MB). C: 170 GB free. Downloads installers not touched.
- NEW agents/doctor.py (Agent 11) + `python main.py doctor [--no-fix] [--no-tests]` + Task Scheduler XAU_AI_Doctor
  every 30 min: scheduler alive/restart (respects PAUSED), stuck-job kill+requeue (3 h no progress / 12 h age),
  transient failed jobs re-queued (max 2 heals), code bugs parked -> reports/health/bugs.md, DB quick_check + restore
  newest good backup, daily backup keep 7, disk cleanup < 10 GB, log rotation > 20 MB, stale data -> analyze job,
  daily pytest. Report reports/health/health_latest.md (also on dashboard System tab). First run: all OK, backup
  written, 28 tests passed. Scheduler lock now always on byte 0 (doctor probes the same byte).
- Scheduler was restarted by the waiter with the new code (library3 + analyst + methods).

## 2026-12-05 13:10 UTC - Skills curriculum, no-miss coverage, hot reload, golden rules (DONE)
- library3 +2 families learned from the YouTube analysts: topdown_confluence (EMA bias + PDH/PDL / swing / round-50
  confluence + rejection wick) and trendline_break (line through last 2 lower highs / higher lows). No-look-ahead OK.
  Library = 81 families.
- NEW agents/skills.py (Agent 12, `python main.py skills [--queue]`): 26 skills in 14 levels (instrument & costs ->
  psychology), each mapped to families / methods / modules; audit -> docs/TRADING_SKILLS.md + knowledge/skills.json.
  ensure_coverage(): every family x (H1, M15, H4) optimise job, extract for every transcript, develop for every video
  strategy, video job for every pending transcript, methods relearn. First run queued 137 (78 H4 + 28 extract +
  19 develop + ...). Queue now ~225 optimise + 28 extract + 27 develop + 52 video.
- Audit now: 9 skills LEARNED (tested, no edge yet), 13 BUILT/testing, 4 GAPS = NEXT to build:
  (a) chart patterns H&S / triangles / flags, (b) volume profile / VWAP bands, (c) DXY / yields series (synthetic DXY
  from MT5 FX pairs, read-only) + economic calendar, (d) trade management in the engine (trailing / breakeven /
  partials) - engine change needs its own tests.
- Doctor: + check_code_reload (scheduler_started_utc in meta vs code mtime -> graceful stop -> restart next run) and
  check_coverage (Agent 12 every 30 min; broken skill refs reported as bugs). Hot reload triggered 13:05 UTC.
- video_agent: yt-dlp caption route when the transcript API is IpBlocked; today both routes get 429 -> the 52 video
  jobs stay queued (retry every 2 h, no attempt lost); on success methods relearn + extract are queued automatically.
  9 videos have NO captions (TranscriptsDisabled) -> need offline speech-to-text (faster-whisper; install needs the
  operator's OK) - NEXT.
- Golden rules (operator): CLAUDE.md rewritten for the whole project (memory/resume, tokens, can-do mindset, trader
  thinking, safety, self-running). docs/SESSION_PROMPT.md = prompt for a new terminal. Tests 29 passed.

## 2026-12-05 13:45 UTC - Offline speech-to-text for videos without captions (DONE, operator OK)
- Installed (pip --user, operator OK): faster-whisper 1.2.1 (ctranslate2 4.9.2, PyAV 19.0.2). ctranslate2.dll needed
  the MSVC runtime (missing in System32) -> copied msvcp140.dll + concrt140.dll (x64, Microsoft, from EdgeCore
  158.0.4370.45) INTO the ctranslate2 package folder only (no system change). Whisper "small" model cached in
  ~/.cache/huggingface (~480 MB, one-time download, then fully offline).
- video_agent route 3 `stt_transcribe()`: no captions (TranscriptsDisabled / NoTranscriptFound) -> yt-dlp audio ->
  faster-whisper small, CPU int8, 2 threads, translate -> English, `clean_stt()` (spaced/dotted prices, goal->gold);
  audio deleted after. Live / upcoming streams -> STTWait (retried every 2 h until archived); > 4 h skipped; RAM <
  1.5 GB -> wait. PyAV 19 `metadata_errors` kwarg patched at call time; VAD off (needs onnxruntime).
  Check: 8-min gold video -> 1,224 words in 268 s, prices/terms correct (base model was too inaccurate).
- Scheduler priority now: analyze > validate > video/extract/develop/methods > optimise (learning content first).
- New test: no control characters in any source file (this escape bug happened 3 times today). Tests 31 passed.
- The 2 "TranscriptsDisabled" videos tested are LIVE streams right now -> they wait and are transcribed once archived.

## 2026-12-06 - Skill gaps (a) chart patterns, (b) VWAP bands / volume profile, (d) trade management (DONE)
- Health at start: 0 bugs, scheduler running (job 87 optimise).
- xr/engine.py: optional Order fields be_r/be_lock (breakeven), trail_r (trail by x initial risk, only tightened),
  partial_r/partial_frac (partial exit). Default off -> old results unchanged. Conservative: a stop moved by a bar's
  extreme only applies from the NEXT bar; fill minute cannot move/partial; SL before partial/TP in the same bar;
  R always on the initial risk. Exit reasons SL/BE/TRAIL/TP/EXPIRE; to_frame has partial_exit.
  library.generate passes MANAGE_KEYS from params (only when set).
- strategies/library3.py batch 3c (+7 families, library = 88): head_shoulders (+inverse, measured-move target),
  triangle_breakout, flag_breakout, vwap_bands (revert to VWAP) / vwap_bands_trend, volume_profile (prior-day POC /
  70 % value area rejection -> POC) / volume_profile_accept. All pass no-look-ahead. 2015+ H1 orders: 524 / 1665 /
  273 / 5721 / 9877 / 7248 / 2558. Optimise jobs for them are queued by coverage (H1, M15, H4).
- NEW agents/manage_study.py + scheduler job `manage` (auto after every validate; coverage back-fills the 69 done
  validations; priority with video/extract tier): 6 fixed variants (base, be_1r, trail_1r, trail_1.5r, partial_1r,
  partial_1r+be) on train/val/OOS; skipped when the base has expectancy <= 0 in validation AND OOS; "better" only if
  expectancy improves in all 3 splits. Reports reports/research/manage/<family>_<tf>.md.
- skills.py: gaps (a) (b) (d) closed. Tests: new engine / generate / manage tests pass (targeted).
- NEXT: (c) DXY / yields + economic calendar.

## 2026-12-06 04:50 UTC - 2 temporary helper workers (operator: "add 2 agents, remove when done") (DONE)
- jobs.worker column (auto migration). Scheduler: worker id, atomic claim (UPDATE ... WHERE status='queued'),
  recover() re-queues only its own / dead workers' running jobs (lock probe), helpers take CPU kinds only
  (optimize / validate / manage), need +300 MB more free RAM than the main worker (back off first), exit when no CPU
  work is left (--until-empty) or when meta helpers = 0 / state stopped.
- CLI `python main.py scheduler helpers N` (sets meta helpers=N, starts them). Doctor check_helpers every 30 min:
  restarts a dead helper while CPU work is queued (e.g. after reboot / hot reload); when none is left sets helpers=0
  = REMOVED automatically. Stuck-job check per worker (kills only the owning worker). Doctor-started workers run at
  BELOW_NORMAL priority (production bots first).
- Started 04:44 UTC: main 4576 + helper 1 (3840) + helper 2 (8844), all below-normal; free RAM 1.31 GB; production
  heartbeat OK. Tests 35 passed (new: helpers take CPU work only, never steal a live worker's job, exit when done).
- Estimate (not measured yet): ~206 optimise + validate + ~70 manage ≈ 22-26 PC-on hours with 3 workers (was 60-65).

## 2026-12-06 08:00 UTC - Engine speed-up x~9 (results identical) (DONE)
- Profiled a 2-year M15 backtest: 29.1 s, of which 24.4 s in np.searchsorted - the M1 time array is datetime64[us]
  (pandas 3) while _utc64() gives [ns], so numpy cast the whole ~700k-row array for EVERY order.
- xr/engine.simulate: one ns copy `tns` used only for the search (outputs keep their unit - an all-ns version broke a
  merge). Same backtest now 3.3 s. Verified against stored runs (stochastic M15 x2, squeeze H1 x2, donchian H4 x2,
  pivot M15, squeeze H1, donchian H4): trades / net / PF / expectancy / max DD identical in 9 of 9. Tests 35 passed.
- Workers killed + restarted by the doctor at 07:55 UTC with the fast engine (their 3 jobs re-queued and resumed,
  0 failed). Remaining estimate will be re-measured (expected several times faster than 27-30 h).

## 2026-12-06 - QUEUED (operator): "Driverless-car style" regime-aware training (start ONLY after the queue is empty)
Operator order: change nothing now; let the current optimise/validate/manage queue finish completely. Then solve all
of the gaps below plus anything else we lack, to improve the agent. DEMO account only - never a real account.
Analogy (operator is an autonomous-vehicle annotator): annotation -> perception -> operating domain (ODD) ->
edge-case scenarios -> simulation -> shadow mode (demo) -> disengagement (WAIT when unsure).
1. Regime annotation: label every day/week of 12 years (trend up / trend down / range / high-volatility / news spike),
   from causal (real-time, no look-ahead) features; operator can review a sample of labels.
2. Per-strategy ODD: split every validated strategy's trades by regime; a strategy is active only inside the regimes
   where it is proven (Train + Validation + OOS); outside -> NO_TRADE.
3. Regime router: picks the fitting strategy for the live regime, none fits -> NO_TRADE; must itself pass OOS
   (routers can curve-fit too).
4. Edge-case library: COVID crash 2020-03, 2022 rate-hike cycle, NFP/CPI/FOMC spikes, flash crashes, gaps; report how
   each strategy behaves; event blackout rules if needed (uses calendar + DXY/yields gap (c), update_macro).
5. Disengagement beyond RR >= 1.5: drift/novelty detection (live features far from the training distribution),
   confidence score, losing-streak/regime-flip kill switch -> WAIT.
6. Also look for further gaps (e.g. spread/slippage stress, Monte-Carlo trade order, walk-forward re-training cadence)
   and keep everything research/demo only; never claim profitability.
7. Operator decision (2026-12-06): real account ONLY if the demo forward test proves profit; otherwise keep developing
   other methods. Pass criteria to be fixed BEFORE the demo starts (no moving goalposts), proposed: >= 3 months and
   >= 100 demo trades, profit factor >= 1.2 after spread/commission, max DD within the backtest's range, live results
   inside the backtest's expected band, zero risk-rule violations. Going live is the operator's own explicit decision
   with a separate safety review; the research system itself never connects to a real account.
8. Claude-as-trader additions (queued 2026-12-06, same rule: start after the queue is empty), priority order:
   a. Multiple-testing guard: 88 families x 3 TFs x many Optuna trials -> lucky winners are likely. Add Deflated
      Sharpe / White reality-check style test + purged, embargoed walk-forward; a strategy must beat it to pass.
   b. Meta-labeling: the strategy gives the signal, a second simple model (regime, session, volatility, news distance,
      DXY) decides TAKE / SKIP - the "disengagement" layer, validated OOS.
   c. Realistic costs: spread by session/news, slippage stress (x2 / x3), swap for multi-day holds.
   d. Real-trade feedback loop: read-only import of the production DEMO bots' closed trades (MyLwcProject audit store)
      -> compare real fills vs backtest, label each trade's regime / session / news -> "why won / why lost".
   e. Context data: economic calendar history (NFP/CPI/FOMC dates), CFTC COT gold positioning (weekly, public),
      DXY / real-yield proxy (update_macro), silver - only as features, tested causally.
   f. Annotation tool for the operator (AV annotator skills): small local page showing a chart window -> operator
      labels regime / setup quality; used to check and improve the automatic regime labels.
   g. Portfolio view: correlation between surviving strategies; combine only uncorrelated ones under the 1% risk cap.

## 2026-12-06 17:10 UTC - Interim status (queue still running, nothing changed)
- Done: optimize 197, validate 195, manage 193, develop 55, extract 28. Pending: optimize 78 queued + 1 running,
  manage 2 running, video 51 (waiting for YouTube). Failed 0. ETA ~2026-12-07 00:00-01:30 UTC (H4 jobs are heavy:
  long holds simulated on M1, up to 44 min per optimise; CPU 91% on 4 cores, power plan Balanced - not changed).
- Validation: 0 of 195 pass all 11 checks (monte_carlo fails 194, max_drawdown 181). Near misses (10/11): 
  ema_stack_pullback H4 (PF train/val/oos 1.57/2.02/2.76, 112 OOS trades; fails monthly_consistency), dual_thrust M15
  (1.36/1.14/1.33 but only 37 OOS trades; fails monte_carlo). PF > 1.1 in all three splits: 6 (also rsi_reversion H4,
  bos_choch H4, ema_pullback H4, atr_breakout H4). Mostly H4; with ~200 sets tried, multiple-testing guard (8a) needed.
- Validation details already hold regime splits (vol low/mid/high, with/against H4 trend) - reuse for regime work.

## 2026-12-07 11:55 UTC - Training queue COMPLETE (final report to operator; nothing changed in strategy code)
- Done: optimize 276, validate 272 (+1 in flight: donchian_breakout M15, job 28 - both attempts had been lost to the
  12-05 restarts and it sat queued but ineligible; attempts reset, it ran), manage 272 (157 studies written, others
  skipped = no entry edge), video 17 done (16 overnight), 35 video waiting for internet/YouTube. Failed 0.
- Validation: 0 of 272 sets pass all 11 checks. Fails: monte_carlo 271, max_drawdown 246, walk_forward 229.
  Top: ema_stack_pullback H4 10/11 (PF 1.57/2.02/2.76, OOS 112 trades, MC p95 DD 34.2% pass, stress PF 2.40,
  walk-forward 83% positive years; fails ONLY monthly_consistency: train positive months 43.0% vs 45% rule;
  OOS profit mostly 2025 gold rally +$2152 - regime caveat). Also 10/11: dual_thrust M15 (only 37 OOS trades),
  triangle_breakout H1. PF > 1.1 in all splits: 11 sets, 17 of top 20 are H4.
- Management: better in all three splits only 25 times (trail_1.5r 14, be_1r 9, trail_1r 5, partial 5);
  132 none; for ema_stack_pullback H4 the base (no management) is best.
- Small doctor bug to fix later: ensure_helpers counts queued CPU jobs even when attempts >= max_attempts
  (such a job would keep helpers "on" forever). Analyst reports now every ~30 min (check whether intended).
- NEXT: discuss with operator which changes to make (plan items 1-8 above); nothing starts without agreement.

## 2026-12-07 - Operator roadmap (pasted, 9 sections) -> status map; operator: "anni nerpinchandi"
BUILDING NOW (agent 13 regime lab, agents/regime_lab.py + xr/data/context.py, CLI `main.py context` / `regime`):
 regimes (trend up/down/range, vol tercile causal, shock, news window), ODD per strategy (train only), router
 (one position, no duplicate entries), edge cases (named crises + 10 biggest days + FOMC/NFP), meta-labeling, WAIT
 (novelty + losing-streak pause), lucky-winner tests (deflated Sharpe + random-entry benchmark), clean FORWARD 2026
 holdout (candidates were ranked with OOS -> selection bias acknowledged). Context: FOMC (federalreserve.gov),
 NFP rule (approximate, checked vs M5 spikes), FRED DFII10/DGS10, CFTC COT managed money, synthetic DXY (MT5 FX).
 CPI dates: bls.gov refuses automated clients (not bypassed) -> covered by data shock label; gap stays open.
ALREADY IN PLACE: same-M1-bar SL+TP -> SL (conservative); costs + spread/slippage x2 stress; optimisation on train
 only; validation Monte Carlo; BE / trail / partial study; 1% risk, no martingale (RiskEngine lives in MyLwcProject).
QUEUED (order = operator's 5 priorities):
 P2 backtest integrity: optimistic (TP-first) vs conservative run side by side; tick data via MT5 copy_ticks_range
   for recent months (read-only, add to whitelist test) to measure how often the same-bar ambiguity matters;
   look-ahead audit of all 88 families (shifted-data test), nested walk-forward (re-optimise per window),
   bootstrap confidence intervals on PF / expectancy, OOS lock flag (refuse optimisation touching OOS dates).
 P3 broker execution sim: spread by hour / news from real MT5 spread history, entry delay, stop-level / lot-step /
   min-lot rules, swap, margin; limit vs stop vs market orders; rejected / requote modelling as a cost stress.
 P4 risk (research simulation of the final rules): daily / weekly max loss, max equity DD, losing-streak pause,
   max open positions / exposure, size from SL distance + contract spec, news blackout, emergency stop, strategy
   quarantine on decay. Rule: the AI can never raise a risk limit (config locked, test enforced).
 P5 demo feedback loop: read-only import of demo trades (MyLwcProject audit store + LAB account history),
   per-trade journal (reason, regime, fill vs plan, similar past setups); rule changes only after enough sample
   and re-validation, never from one loss.
 Price-action rules to define explicitly (each a testable feature): rejection / absorption / exhaustion candles,
   displacement, premium / discount, dealing range, internal vs external liquidity, inducement, failed auction,
   MSS, S/R zone strength, MTF conflict resolution; advanced exits (invalidation, time, momentum fade, opposite
   structure) each with its own backtest; strategy conflict rules + decay detection + quarantine.

## 2026-12-07 - GAP AUDIT (docs/GAP_AUDIT_REPORT.md) - checklist (evidence = code + 42 passing tests)
- [~] 1 Regime detection (regime_lab labels causal + tested; no choppy class; analyst uses another definition;
      validation_agent.regimes within-year rank leak) - Critical
- [~] 2 News (FOMC official dates, NFP rule 91.8 % spike-confirmed, shock label; CPI / speeches missing) - High
- [~] 3 DXY / US10Y (synthetic DXY corr -0.97 EURUSD; DFII10 / DGS10; COT; loaders untested; broker USDX is NOT DXY)
- [~] 4 Price action (SMC families + playbook; displacement / premium-discount / inducement / etc. not rules) - Medium
- [~] 5 Ambiguous M1 bar -> SL (tested); no tick data, no optimistic bound - Critical
- [~] 6 Look-ahead test all families; DSR + random benchmark exist but not validation rules; selection bias - Critical
- [~] 7 walk_forward() exists, never run; not nested; no OOS lock - Critical
- [~] 8 Costs: bar spread + slippage + stress; no swap / latency / stop-level / rejects / partial fills - High
- [ ] 9 Risk controls (daily / weekly / DD / exposure / emergency) - High
- [~] 10 BE / trail / partial / max_hold tested; one-position router; no conflict rules / advanced exits - Medium
- [ ] 11 Degradation + quarantine - High
- [ ] 12 Demo feedback journal - High
- [~] 13 Doctor never edits strategy / config (read), but no enforcing test; TEMP cleanup too broad; helper count bug
- [x] 14 Persistence / audit / backups / restart (tested); parquet + knowledge not backed up - Low
Plan order: 1) OOS lock + leak fix + doctor safety 2) lucky tests as rules 3) engine bounds + ticks 4) nested WF
5) execution sim 6) risk layer 7) shared regime + choppy 8) news CPI + intermarket 9) price-action rules +
conflicts + exits 10) quarantine 11) demo feedback 12) backups. Nothing rewritten during the audit.

## 2026-12-07 - MASTER DIRECTIVE (12 steps, operator: "ivanni complete cheyandi") - checkpoints
Rule kept: DEMO execution is built as a separate stage, OFF by default, account must be verified DEMO by MT5
trade_mode; which demo account (production bots already use <DEMO_LOGIN_2>) is decided with the operator at Step 11.
- [x] STEP 1 (done 13:xx UTC): xr/guard.py OOS lock (settings [guard] locked = oos, forward; optimiser calls
  assert_fit_range, fail closed); validation_agent.regimes volatility rank now causal (past 500 bars); doctor
  cleanup = app-owned files only (tmp/*, logs/*.log.old, data/raw/context/*.htm), retention days, dry-run,
  logs/cleanup.log; pip purge + %TEMP% sweep removed; helper count ignores exhausted jobs.
  Tests tests/test_step1_safety.py (6): OOS lock, optimiser refuses OOS, causal vol rank (later trade cannot change
  earlier label), doctor run with disk-full leaves agents/strategies/xr/config byte-identical, cleanup only old
  app-owned files + dry run + log, disk-full recovery.
- [x] STEP 2: xr/stats.py (deflated Sharpe, bootstrap CI, PBO-CSCV, PF), agents/proof_agent.py (10 gates, cheap
  first, base failures get diagnostics only; append-only edge_proofs table), settings [proof], CLI `main.py proof`,
  docs/STATISTICAL_STANDARDS.md (thresholds justified), docs/EDGE_PROOF.md. Run 2026-12-07: proven 0 of 20
  (all stop at base validation); PBO of candidate set 0.429 (<= 0.5). Tests tests/test_step2_stats.py (5).
- [x] STEP 3: engine Costs.ambiguity (conservative / optimistic), ambiguous-bar flag, delay_bars, swap (22:00 UTC
  rollovers, Wednesday x3), r_net; defaults unchanged (ema_stack_pullback H4 742 trades identical R).
  Verified broker spec via read-only symbol_info -> data/context/broker_spec.json (contract 100, min lot 0.01,
  step 0.01, stops level 0, swap -12.6 / -4.6 pt). Ticks available ~12 months only (730 d probe = 0 ticks).
  xr/tickcheck.py resolves ambiguous bars with real ticks (bid for BUY exits, ask for SELL); settings
  [costs_realistic]; whitelist test extended with read-only symbol_info / copy_ticks_range.
  Tests tests/test_step3_execution.py (6).
- [x] STEP 4: agents/walkforward_agent.py nested walk-forward (outer rolling windows up to the lock; inner fit on
  first 75 % only, inner-validation decides trade / FLAT; outer test once), final_oos() single locked view with a
  view counter, append-only walkforward_runs, regime split per window; scheduler job kind `walkforward`
  (helper kind); CLI `main.py nestedwf FAMILY TF` / `nestedwf --queue N`. Queued top 5 candidates (jobs 986-990,
  12 trials per window, 6 yearly windows 2018-2023 + final OOS). Tests tests/test_step4_walkforward.py (2).
- [x] STEP 5: xr/broker.py - Broker interface (shared with the future DEMO adapter) + SimBroker: market / limit /
  stop, bid/ask, spread expansion, adverse slippage, latency, rejects, requotes, partial fills (IOC), min lot /
  step, stops / freeze level, margin only with verified leverage, commission, swap rollover, duplicate client id
  refused, disconnect -> every request fails, stops only tightened, reconcile(local vs broker). Spec loaded from
  data/context/broker_spec.json or refuses (never invented). Tests tests/test_step5_broker.py (8).
- [x] STEP 6: xr/risk.py deterministic RiskEngine (final authority): settings [risk] checked against ABSOLUTE caps
  in code (config above cap / below safety minimum -> engine refuses to start), frozen limits, size from verified
  spec + stop distance rounded DOWN (below min lot -> reject, never round up), rules: per-trade 1 %, daily 3 %,
  weekly 6 %, max DD 15 %, 1 open position (no stacking / averaging), total risk 1 %, 4-loss streak -> 24 h pause,
  max spread $0.80, slippage check $0.50, 60 min news block, free margin >= 50 %, disconnect, must reconcile after
  restart, EMERGENCY_STOP file / flag; every rejection -> append-only risk_events. Tests tests/test_step6_risk.py (16).
- [x] STEP 7: xr/regime.py = the ONE regime definition (strong / weak up / down, range, choppy via efficiency
  ratio, vol low / mid / high causal rank, expansion / contraction, abnormal = shock or FOMC / NFP +-2 h); regime lab
  labels + analyst `unified` regime use it; regime_rules(): a rule is proposed on train and ACCEPTED only if it
  beats the no-filter baseline on validation AND OOS (rejections reported). Tests tests/test_step7_regime.py (4).
- [x] STEP 8: context provenance registry (source, timezone, release time, max age) + freshness() ok / STALE /
  UNAVAILABLE; all_events() = scheduled FOMC / NFP + operator manual_events.csv (CPI, Fed speeches, geopolitics -
  bls.gov refuses automated clients, never bypassed; template data/context/manual_events_TEMPLATE.csv);
  intermarket_study -> knowledge/intermarket.json: same-day corr gold vs DXY -0.435, silver +0.798, US10Y chg -0.283,
  real 10y chg -0.318; LEAD (yesterday -> today) all |corr| <= 0.04 = context, not a signal. Gold-DXY corr negative
  every year 2014-2026 (-0.38..-0.64). Tests tests/test_step8_context.py (4, offline parsers).
- [x] STEP 9: xr/price_action.py explicit causal rules (rejection, exhaustion, absorption, displacement, dealing
  range / premium-discount, internal / external liquidity, inducement, failed breakout, MSS after sweep, momentum
  fade, S/R touch strength; swings known only k bars later). agents/decision_engine.py (agent 16): as-of store (no
  unclosed bars), eligible = PROVEN (UNPROVEN allowed in PAPER only) and not quarantined, 13-question evidence record,
  conflict rules C1-C10 (stale data, news window, chase > 0.3 ATR, R:R < 1.5, max 2 trades/day, 120 min cooldown,
  240 min revenge block after a loss, opposing signals -> NO_TRADE), RiskEngine approval last; every decision
  (incl. NO_TRADE + reason) -> append-only decisions. xr/exits.py: 4 exit rules each backtested on the top 6
  candidates (knowledge/exit_rules.json). ACCEPTED (validation AND OOS improve): `invalidation` for bos_choch H4
  (val 0.062 -> 0.069 R, OOS 0.184 -> 0.224) and ichimoku H4 (val 0.091 -> 0.094, OOS 0.229 -> 0.283); all other
  rule / strategy pairs REJECTED. Tests tests/test_step9_price_action.py (4) + test_step9_decision.py (4).
- [x] STEP 10: agents/health_agent.py (agent 17): ACTIVE / WATCH / QUARANTINED from realised trades vs backtest
  baseline - Q1 drawdown > 1.5 x backtest DD, Q2 8-loss streak, Q3 decay (last 30 mean < 0, t <= -2), Q4 parameter
  drift (spec hash != validated), W1 underperformance vs baseline; per-regime-cell disabling; small samples never
  trigger decay; quarantine sticks until reactivate() with a passing re-validation on post-quarantine data;
  append-only history; rollback_target() = newest proof-passing params. DecisionEngine already skips QUARANTINED.
  Tests tests/test_step10_health.py (7).
- [x] STEP 11: agents/trader_agent.py (agent 18) cycle = reconcile -> manage (only VALIDATED exit rules, i.e.
  `invalidation` for bos_choch H4 / ichimoku H4) -> decide (agent 16) -> RiskEngine -> execute (Broker interface,
  client id xr-<mode>-<decision id>, duplicate refused, bad fill closed by slippage guard) -> journal (opened /
  closed / missed / review, append-only) -> health (agent 17) -> review() (win rate, expectancy, Brier score of
  confidence, critical risk events; rule changes only PROPOSED after >= 50 closed trades and re-validation).
  `main.py papertrade [--cycles N]` = PAPER loop (read-only bar feed, SimBroker, M1 replay adverse-extreme-first,
  decision at every M15 close); smoke run 2026-12-07 13:09 UTC: WAIT (C3 no eligible signal), regime weak_up / high
  vol. `main.py review`. execution/demo_broker.py = the ONLY module with order calls: OFF by default
  ([execution] demo_orders_enabled = false, demo_login = 0); before EVERY request it verifies LIVE_TRADING false,
  the approved login, and MT5 trade_mode == ACCOUNT_TRADE_MODE_DEMO (never by name); market orders with a stop only,
  idempotent client id in the comment, stops only tightened. NOT ENABLED - needs the operator to name the DEMO
  account. Tests tests/test_step11_trader.py (8, fake MT5 - no terminal orders).
- [x] STEP 12: xr/backup.py full backup (online DB copy as a single file + knowledge / config / context / trader /
  processed / macro / docs zip + optional parquet store) with MANIFEST sha256 and restore_test() (hashes, integrity
  check, row counts, every parquet opens; tamper detected in test); prune only own full_* folders after a passing
  test. Real run full_20261207_131141: restore test PASSED (174 parquet, 21 tables). Doctor: context freshness, MT5
  terminal, risk (EMERGENCY_STOP / critical events / quarantined), weekly full backup. xr/status.py +
  `main.py trader-status` + dashboard tab "Trader / health". `main.py fullbackup [--history]`.
  Tests tests/test_step12_reliability.py (3).
- [x] MASTER DIRECTIVE COMPLETE (2026-12-07): full regression 119 passed (45 s). Reports: docs/IMPLEMENTATION_REPORT.md,
  docs/TEST_RESULTS.md, docs/DEMO_READINESS_REPORT.md, docs/HUMAN_TRADER_SKILL_GAP_REPORT.md, GAP_AUDIT statuses
  updated. Walk-forward jobs 986-990 failed on a stale scheduler process ("unknown job kind") -> re-queued, doctor
  restarted the scheduler. OPEN: operator to choose the DEMO account + whether unproven candidates may trade in DEMO;
  manual_events.csv for CPI / speeches; re-run regime lab with the new code after the walk-forward jobs.
- [x] ACCEPTANCE CHECKLIST verified 2026-12-07: 12 steps done; data intact (9,121 runs / 426,886 trades / 138 parquet,
  16 append-only triggers); 119 tests pass; OOS lock refuses 2023-25 and 2026 fits; DSR passes a planted 0.4 R edge
  (dsr 1.0) and rejects noise / 0.2 R; no LLM path to risk (local_ai only in extraction_agent); no Claude/Anthropic
  dependency in core. GAPS: DEMO execution OFF (operator account choice pending); paper loop not auto-started and
  paper positions not persisted across restart (orders -> 'unknown'); research scheduler / doctor DO resume
  (logon task + doctor every 30 min, interrupted jobs re-queued).
- [x] NESTED WALK-FORWARD RESULTS (jobs 986-990, done 2026-12-07; the single locked-OOS view of each is now USED):
  outer windows 2018-2023 exp R / final OOS 2024-26:
  dual_thrust M15   0.14, 0.22, FLAT, 0.12, FLAT, FLAT  | OOS 0 trades (inner validation said FLAT)
  ema_stack_pb H4   0.08, -0.44, FLAT, -0.21, 0.37, -0.16 | OOS 181 tr 0.338 R  (3 losing years - unstable)
  triangle_bo H1    0.02, -0.06, FLAT, 0.02, 0.04, 0.21 | OOS 251 tr 0.018 R  (~zero)
  rsi_reversion H4  FLAT, -0.15, 0.18, FLAT, FLAT, 0.14 | OOS 551 tr 0.243 R
  bos_choch H4      0.22, FLAT, 0.22, 0.02, 0.22, 0.11  | OOS 240 tr 0.015 R  (consistent in-sample, ~zero OOS)
  Verdict: none is a proven, stable edge. These OOS numbers must not be used to pick a winner (selection bias).
- [x] CONTINUOUS PAPER TRADER (operator-approved 2026-12-07): Windows logon task XAU_AI_PaperTrader (pythonw
  main.py papertrade; IgnoreNew, no time limit, 3 restarts / 5 min) - started 16:50 UTC, first decision WAIT (C3).
  State + paper broker persisted in the DB (new tables trader_state, paper_broker; legacy JSON migrated once):
  positions, balance, closed trades, used client ids, last M1 / last decided M15 bar. On restart: restore ->
  replay every missed M1 bar (adverse extreme first) -> reconcile; SL / TP hit while down are journaled.
  Duplicates: one client id per decision (orders UNIQUE + broker seen-set persisted), one decision per M15 bar,
  RiskEngine 1 position. Uncertain state (order 'submitted' / 'unknown' after a crash, or > 3 h of missing market
  data while a position was open) -> not reconciled -> no new entries until `main.py paper resolve REF`.
  Controls: `main.py paper status|pause|resume|stop|emergency on|off|resolve REF` (files control/PAPER_PAUSE,
  PAPER_STOP, EMERGENCY_STOP; emergency flattens paper positions + blocks). Heartbeat every minute; logs/papertrade.log
  with tracebacks; errors never stop the loop (20 in a row -> exit, Doctor check_paper restarts the task when the
  heartbeat is > 10 min old); single-instance file lock. Tests tests/test_paper_continuous.py (11: restart, stop hit
  while down, crash between submit and save, DB restore from backup, pause / emergency, loop heartbeat + no
  re-decision, errors + lock, price gap, stop file, weekend gap, readiness script read-only).
  Note: main.py had a syntax error for ~5 min during this work (newline in a string) - fixed; scheduler unaffected.
- [x] XM MT5 READINESS (read-only) -> docs/XM_MT5_READINESS_REPORT.md: FAIL - XM MT5 Desktop NOT installed (only
  MetaQuotes MT5 + MT5_Lab). Chrome login cannot be used by Python. scripts/mt5_readiness.py (read-only calls only)
  proven on the MetaQuotes DEMO terminal: DEMO PASS, XAUUSD spec + live bid/ask PASS. Operator: install XM MT5
  desktop in its own folder, log in the XM DEMO there (AutoTrading OFF), then run the script.
- [x] Full regression after the continuous paper trader: 130 passed (119 old + 11 new), 38 s.
- [x] 2026-12-07 17:10 UTC: the AI agent gets its OWN MT5 terminal <MT5_TERMINAL_DIR> (portable; launched 17:06 UTC; the
  main project stays on Program Files MT5 / <DEMO_LOGIN_2>, runner pinned there). [execution] terminal_path pinned in
  settings; DemoBroker refuses without it and attaches only to that path (test updated; 23 pass). Read-only check of
  MT5_Lab: logged into OLD LAB demo <DEMO_LOGIN_3> (balance 9,910.53, equity 9,860.58 -> has open LAB positions) - NOT
  to be used; operator to open a NEW MetaQuotes demo ($500, 1:100) in MT5_Lab. DEMO orders still disabled.
  Note: config/settings.toml failed to parse for ~2 min during this edit (backslash path) - fixed; no job failed,
  paper trader unaffected (config loaded at start).
- [x] 2026-12-07 17:15 UTC: operator opened NEW MetaQuotes demo <DEMO_LOGIN> in MT5_Lab (deposit 100,000 USD, 1:100;
  the operator's screenshot showed the passwords - never stored; advised to change it). Read-only check
  (docs/AI_AGENT_MT5_READINESS_REPORT.md): connected, DEMO, AutoTrading OFF, XAUUSD trade_mode 4, bid/ask live - all PASS.
  xr/data/mt5_feed.py now reads from <MT5_TERMINAL_DIR> (portable=True; env XR_MT5_TERMINAL overrides; backup
  backups/mt5_feed_2026-12-07_before_lab.py) - feed verified. Doctor check_mt5 watches / starts ONLY that terminal.
  Logon task XAU_AI_MT5_Lab (terminal64.exe /portable). [execution] demo_login = <DEMO_LOGIN>, demo_orders_enabled =
  false (unchanged policy). Paper trader killed + restarted -> restored=True (real restart test). Regression 130 passed.
  Note: mt5_feed.py was half-edited for ~1 min (NameError) - fixed before any job used it.
  OPEN: account balance 100,000 vs the $500 / 1 % = $5 plan -> before any DEMO order either a $500 account or a
  risk-capital cap of $500 (only ever LOWERS risk) is needed.
- [x] 2026-12-07 (operator: "capital does not matter - use only what the trade needs"): [trader] risk_capital_usd = 500.
  TraderAgent.virtual_account(): the agent sees cap + P/L since the account was first seen (never above the real
  value) -> lot size (1 % = $5), daily / weekly / max-DD limits all on $500 even on the 100,000 DEMO account.
  Risk limits unchanged; this only lowers risk. Test added (test_paper_continuous, 12 tests). Gap closed.
- [x] 2026-12-07 17:30 UTC EVIDENCE MODE (operator: "remove the risk limit - what we need is trading accuracy").
  Finding first: last 18 months every candidate's stop was $28-$101 median (0 % <= $5) -> with $5 risk / 0.01 min
  lot EVERY trade was rejected (below_min_lot) - paper collected no evidence. Now [risk] evidence_mode = true
  (PAPER / DEMO only; engine refuses it if LIVE_TRADING is not false): always 0.01 lot; no % sizing, no total-risk,
  daily / weekly / DD / streak halts. KEPT: stop required + right side, never widened, 1 position (no averaging),
  spread, slippage, news window, margin, disconnect, reconcile, EMERGENCY_STOP. Accuracy measured in R / win rate.
  ABSOLUTE caps unchanged (normal mode still available: evidence_mode = false). Backups backups/risk_*,
  settings_*_before_evidence_mode. Tests +2 (133 passed). Paper trader restarted -> restored=True.
- [x] 2026-12-07 18:06 UTC PAPER RELIABILITY HARDENING (report docs/PAPER_HARDENING_REPORT_2026-12-07.md):
  - Evidence mode is PAPER-only: `RiskEngine(mode=)` defaults to the strict demo profile, and TraderAgent refuses
    an evidence engine on a demo trader.
  - DemoBroker: independent 0.10-lot cap and `portable=True`.
  - BUG FIX in calibrated(), a merge `direction` clash: every live signal used to crash, so the trader could never
    trade.
  - Signal freshness: a signal is valid for 20 min after its bar close; an H4 signal used to stay live for 4 h.
  - Corrupt or inconsistent snapshot: blocks entries and never crashes.
  - Health: strategy / data / execution checks plus alerts after every M15 cycle; daily review(record=True).
  - New tests/test_e2e_pipeline.py on real historical bars (BUY, SELL, WAIT, spread rejection, duplicate, M1 replay
    to SL matching the backtest).
  - Full suite: 150 passed.
  - Paper trader restarted 18:02 UTC: restored=True. FIRST paper trade: SELL asian_range_breakout H4, 0.01 lot @ 3750.81,
    SL 3858.37, TP 3327.44.
  - Scheduler: running (Doctor restart 17:36 UTC); 0 failed jobs; no duplicates.
  - NEXT: TRADING_PHILOSOPHY_VALIDATION.md (audit only).
- [x] 2026-12-07 18:09 UTC TRADING PHILOSOPHY VALIDATION (audit only; nothing changed):
  docs/TRADING_PHILOSOPHY_VALIDATION.md. The read-only re-evaluation script and its results are in docs/audit_2026-12-07/.
  - Entry: completed candles only; market order at the close. Median deviation vs the backtest is about $0, p90 below
    0.05 R on the H4 strategies.
  - CRITICAL: the validated max_hold time expiry (backtest EXPIRE, 10-55 % of trades) is MISSING in the live path, so
    live positions are held to SL / TP.
  - HIGH: the -0.5 R invalidation exit lowers train+val expectancy for all 6 strategies (CI below 0 for 5, including
    the two "ACCEPTED" bos_choch / ichimoku). Its acceptance used OOS as a gate.
  - Recommendations R1-R6 await operator approval.
- [x] 2026-12-07 18:23 UTC R1 + R2 (operator approved; report docs/R1_R2_IMPLEMENTATION_REPORT.md; backups in
  backups/2026-12-07_r1_r2/, including a DB copy):
  - R1: the live PAPER path now applies each strategy's validated max_hold expiry, with the same definition, bar,
    price and costs as xr/engine.simulate.
    - Stored in the order plan, so it survives restarts.
    - SL / TP keep priority; no duplicate exits.
    - A missing or invalid max_hold blocks the strategy.
    - Historical parity: EXPIRE exit time and price are identical in 6/6 cases (incl. a weekend expiry).
  - R2: [exits] disabled_rules switches the -0.5 R invalidation exit OFF for bos_choch H4 and ichimoku H4.
    exit_rules.json and the code are kept.
  - Tests: 165 passed.
  - Paper trader restarted 18:19:55 UTC. xr-paper-7 is UNTOUCHED: it has no expiry (opened before R1), is held to
    SL / TP, and was warned once.
  - OPEN (needs approval): SimBroker fills SL / TP at the bar extreme. TP is optimistic (+$1.6..16) and SL
    pessimistic, vs the backtest's level fills (report section 7.2).
- [x] 2026-12-07 18:47 UTC FINAL PAPER EXECUTION PARITY (reports in docs/final_2026-12-07_1845UTC/; backups in
  backups/2026-12-07_final_parity/):
  - SimBroker.bar() fills SL / TP / gaps / ambiguity / spread / slippage exactly like xr/engine.simulate:
    real history 186/186 trades exact, live pipeline 11/11 exits exact. Entry slippage is fixed; swap is charged
    per rollover.
  - New guards and features: duplicate-signal guard, C0 invalid-data guard, local notifications.jsonl, intermarket
    info recorded with each decision (information only), paper evidence stats (exec_model backtest_parity_v1 only).
  - Tests: 184 passed.
  - Paper trader restarted 18:40:48 UTC. xr-paper-7 is preserved and excluded from evidence.
  - Proven strategies are still 0/20.
- [x] 2026-12-08 HISTORICAL AUTONOMOUS AGENT REPLAY, $500 (report reports/historical_agent_replay_500/
  HISTORICAL_AGENT_REPLAY_REPORT.md; separate DB; production untouched, verified):
  - The production agent was replayed over 2014-01-01..2026-12-06: 24,902 cycles, 6,006 decisions, 760 trades.
    PAPER evidence mode, fixed 0.01 lot.
  - Result: $500 -> $2,114.52 (+$1,614.29). Win rate 34.6 %, PF 1.16, +0.129 R per trade.
  - Max DD 79 % intrabar ($834 -> $174, 2018-2021, recovered 2024-04).
  - Train 2014-21 was -$140; OOS 2024-25 was +$1,639; forward 2026 was -$200.
    Top 10 trades = +$2,338. Random-direction benchmark p = 0.18 (not significant). NOT evidence of an edge.
  - Agent problems found (NOT fixed, need approval):
    (1) post-fill slippage guard is BUY-only: planned BUY entry = bid, so the spread counts as slippage;
        54 BUYs were closed instantly.
    (2) Q2 quarantine is permanent: 9/19 strategies were stopped, incl. rsi_reversion after 13 trades;
        strategy_health rows are re-inserted every check.
    (3) fixed lot means risk grows with the gold price (about $92/stop in 2026).
    (4) health baselines are not as-of.
  - Strict 1 % ($5) DEMO risk would reject 742/760 trades.
  - Verification: all trades, cycles and the balance reconcile (rounding $0.23 explained); 706/760 exits match the
    backtest engine exactly; the 54 others are the guard.

## 2026-12-08 NEXT phase - progress note (research copy XAUUSD_AI_RESEARCH_NEXT; production untouched)
- E2 corrected execution FINISHED (24,902 cycles): $500 -> $536.30, 745 trades, PF 1.003, max DD 96 % (intrabar min
  equity $38.29, 2021-10), random benchmark p = 0.42. Engine exit reconciliation 745/745 (E1: 706/760).
- E1 vs E2: only 455 trades identical; ~300 differ each side (one-position-at-a-time + quarantine path dependence).
  On the 14 shared ex-guard trades the fix gave +$14.65 vs -$8.50. E1's +$1,614 depended on the path (4 of its top-10
  winners never occurred in E2; E2 lost $1,334 in 2026) -> the baseline result was not robust.
- New: scripts/next_risk_per_trade.py (expected vs actual risk per trade). E1: actual risk mean $24.13 (3.5 % of
  balance), max $236.53 (15.5 %); 747/760 trades above the 1 % budget. E2: mean $25.28, max 45.9 % of balance.
- Auto-resume queue (task XAU_NEXT_Research_Queue) running E2q, E4a, E4b; then E3a, E3b, E5a, E5b, E6.
- 2026-12-08 (later): E3a/E3b finished early by design (DD latch 2014-02-04 after 5 trades / 2014-07-31 after 38).
  Read-only recovery research (permanent halt vs operator-reviewed resume) written to
  XAUUSD_AI_RESEARCH_NEXT/reports/next_improvement_phase/recovery_research/RECOVERY_RESUME_RESEARCH.md - NOT implemented;
  recommendation: reject resume-at-same-risk (B); keep reviewed-resume + probation risk cap (C) as a candidate to test
  only on an edge-positive strategy set. Speed audit delivered in chat (no code changed). Queue: E4a, E4b, E5a running.
- 2026-12-08: reports + verify done for E3a ($463.26, 5 trades), E3b ($484.19, 38 trades), E2q (identical to E2:
  $536.30, 745 trades). E2q lifecycle worked (6 quarantines -> cooldown -> revalidation) but NO strategy passed
  re-validation (5 REJECTED, rest still REVALIDATION), so blocking equalled the permanent quarantine -> same trades.
  E2 had 431 duplicate QUARANTINED rows (run started before the dedupe fix; no effect on trades); E2q: 44 rows.
- 2026-12-08: TEMPORARY power plan High performance (9f7e6cd2-...) activated with operator approval; MUST revert to
  Balanced (381b4222-...) when the NEXT phase completes - see XAUUSD_AI_RESEARCH_NEXT/reports/next_improvement_phase/POWER_PLAN_REVERT.md

### 2026-12-08 evening (NEXT copy) - all 9 experiment replays finished; entry and exit studies
- E4a, E4b, E5a, E5b, E6: report, risk-per-trade and verify done (E6 with a 100-seed benchmark).
  Verify's only problem is the known small swap rounding.
- E6 result: $1,331.63, 210 trades, PF 1.30. Random benchmark p = 0.14, so NOT significant.
  P/L by split (price only): train -$42, forward -$236.
- E4a/E4b: below_min_lot_for_risk rejections on 10,400 / 8,224 decision cycles. The agent's median stop is $17/oz;
  1 % of $500 at 0.01 lot needs about $4.35.
- Entry precision study (read-only): reports/next_improvement_phase/entry_precision_study/.
  Losses are mainly direction failures; 37 % of SL losers go straight to the stop. A limit entry alone does not fix
  stop size.
- T5 exit study (read-only): reports/next_improvement_phase/training/t5_*.
  - 41 % of E2 SL losers reached +$9/oz before the stop.
  - Fixed small targets (0.5-1R) cut net profit on every stream.
  - BE and trailing raise the win % but no rule beats the original robustly.
  - TRAIL1.5 was best on train for E2 and E5b, with lower drawdown.
- Operator asked (2026-12-08) to train T1-T5 (meta-label filter, LTF entry, liquidity, news/session, exits).
  Research copy only, train-only selection.
- NEXT: write the 9 final phase reports, then training T4 -> T3 -> T1 -> T5 -> T2.
- 2026-12-08 late: T2 scalping training, attempt 1 (pre-registered; H4 bias + ADX >= 20 + H1, M5 sweep -> CHoCH ->
  FVG limit entry, M1 fills, real spread). Report: NEXT/reports/next_improvement_phase/training/t2_scalp/T2_SCALP_REPORT.md.
  - FAIL: all 6 variants lose. Primary (SL <= $5, 2R): -$107.92, PF 0.76, 65 % SL.
  - Train-selected (SL <= $8, 1.5R): -$65.56. Under cost stress both are worse.
  - Not tuned on these results (to avoid overfitting).
  - The job runner was added to next_experiment_queue.py (jobs.json, auto-resume after a power cut / logon).
  - Operator rule: never use the NO-ADX / NO-H4 scalp variants.
- 2026-12-09: KNOWLEDGE REUSE AUDIT (NEXT/reports/next_improvement_phase/KNOWLEDGE_REUSE_AUDIT.md; old project read-only).
  - Analysis cache: reused from the E4a DB (16 s instead of 6-7 h).
  - T1 training data: the existing lab trades.
  - Scalping (all variants), FVG limit entry, BE/resistance TP, indicator/COT/order-flow filters: already answered
    NEGATIVE by the old project, so not re-tested.
  - News blackout: the old result is invalid (calendar timezone bug), so it is still open.
  - Phase B is deferred until T1 shows an edge.
  - NEXT: T1 meta-filter.
- 2026-12-09: OLD PROJECT REVIEW (read-only, full RESUME_V7 history) -> NEXT/reports/next_improvement_phase/OLD_PROJECT_LESSONS.md.
  - Key finding: the old S3/M5 also fail on never-seen 2015-23 (PF 0.92 / 0.90). The edge exists only in 2024-26,
    the same pattern as our agent.
  - The 2004-2013 data in NEXT has never been used, so it is the decisive test.
  - Adopt the 12-year pass rule.
  - Dropped from the plan as already answered: exit modifications (T5), scalping, indicator/PA/liquidity filters,
    CPI guard, YouTube strategies, S3/M5 as pool candidates.
  - NEXT: T1 meta-filter (stable features: cost/stop, H1 EMA50 extension, volatility, ADX), then a 2004-2013 test.
- 2026-12-09: MULTI-POSITION study (lab trades, 44 s) -> NEXT/.../training/multi_position/MULTI_POSITION_REPORT.md.
  - More positions multiply both profit and DD. E6: MAX3 DD 55 -> 80 %.
  - UNLIMITED: the ALL20 account died.
  - Flat at end of day: every variant dead or near dead. Closing on an opposite signal (FLIP): the ALL20 account
    died.
  - Each trade must close on its own SL/TP/expiry. Concurrency is a scaling tool only (heat cap still TODO).
  - MASTER_TRAINING_CHECKLIST.md created (every skill A-N with status).
  - NEXT: T1 meta-filter, then the 2004-2013 never-seen test.
- 2026-12-09: same-direction adding.
  - SAME_UNLIMITED: ALL20 had 69 open positions, worst-case DD 107 % (stop-out), worst day -$3,400. Rejected.
  - PYRAMID_MAX3 (add only while every open leg is in profit): ALL20 DD 48.5 % vs ONE 57.8 %, $5,765 vs $4,450.
    Candidate for the 2004-13 test.
  - AVGDOWN: DD up, forbidden anyway. Next: T1.
- 2026-12-09: AGENT SETUP STACKING (operator's scenario; 6,410 agent-confirmed setups from the E4a DB; 7 s).
  - STACK_ALL (every BUY and SELL setup at 0.01): $500 -> $2,720 (2017) -> dead in 2022 ($14), 19 open.
  - STACK_SAME: $10,629 but DD 90 % (fell to $391 in 2022), worst day -$1,097.
  - PYRAMID_MAX3: $4,947, lowest equity $457, DD 70 %.
  - Verdict: stacking amplifies the (weak) edge. It is not a fix.
  - Next: T1.
- 2026-12-09: NEVER-SEEN 2004-07..2013-12 (NEXT research copy; lab trades for the 20 candidates in 7 min, same fixed parameters; nothing fitted).
  - E6_3 (ex-ante, chosen on 2014-2023): exp R 0.116, t 3.18, 8/10 years; ONE 0.01 $500 -> $1,221.60, DD 27.3 %, lowest $425. Holds out of sample (about half the 2014-26 edge).
  - ALL20: exp R 0.063, ONE $638, DD 78 %. Weak.
  - Robust: ema_stack_pullback (t 3.38), simple_momentum and bos_choch (9/10 yrs), ichimoku. Fragile: adx_momentum, trend_rider, trendline_break.
  - Exploratory (selection bias, chosen after seeing 2004-13): ema_stack_pullback + atr_breakout ONE 2004-2026 $3,846.82, DD 19.8 %, 21/23 yrs. Needs a pre-registered test.
  - Also on record: E5a benchmark p 0.01, E5b p 0.06. Production regime_lab already answered T1 (meta-label adds nothing) and has FOMC/NFP edge cases, so no re-run.
  - Report: NEXT/reports/next_improvement_phase/never_seen_2004_2013/NEVER_SEEN_REPORT.md
- 2026-12-09: NEXT PHASE COMPLETE (research copy only).
  - Monthly last 5 years (E6_3 lab, ONE, 0.01, $500 from 2022-01): final $1,758.93, max DD 33.3 %, 34/60 positive months (NEXT/.../monthly_last5y/).
  - Final checks: stop-size filter not added (confounded with price level); FOMC/NFP +-2h no reliable effect (regime_lab FOMC/NFP fields were empty, so checked fresh from data/context/calendar.parquet); heat cap 5 % chosen on train: E6 MAX3 DD 79.7 % -> 47.8 %, all splits positive (lab, candidate only).
  - Final reports written: STRATEGY_VALIDATION_REPORT, EXPERIMENT_COMPARISON, FINAL_RECOMMENDATION. ZERO strategies proven; E6 best candidate (benchmark p 0.14).
  - Production integrity check 2: 0 unexpected changes; LIVE_TRADING false; demo orders disabled.
  - Tests: 219 passed, 1 flaky (test_local_ai_is_optional: calls the local AI twice, the 2nd call timed out; passes alone).
  - Power plan reverted to Balanced; scheduled task XAU_NEXT_Research_Queue disabled.
  - Next (pre-registered): E6 agent replay with MAX3 + 5 % heat cap; 3-month signal-only shadow; ema_stack+atr pair forward-only.
- 2026-12-09: PENDING ITEMS (operator "ok" to the 3 pre-registered tests + "complete all pending one by one").
  - PRODUCTION DATA REPAIR (operator approved): 6 production parquet files (M1/M15/H1/H4/D1 2026, D1 2025) were truncated at 2026-12-08 10:33 IST (power cut); the paper trader had crashed since ("20 errors in a row"). Broken copies kept in backups/corrupt_parquet_20261209/; valid copies restored from backups/full_20261208_030859 (data to 2026-12-08 03:07 UTC). The production feed refills the gap. Recommendation: atomic parquet writes (tmp + replace), a code change needing approval.
  - E7 (NEXT, research only): E6 + up to 3 legs + 5 % heat cap, full agent replay running via the queue (xr/research_multi.py; production RiskEngine unchanged, max 1 position). Smoke test OK (2 legs, 20 heat-cap rejections). About 6-8 h, then report + benchmark.
  - Shadow forward: scripts/next_shadow_forward.py (reads the production bar store, no orders), task XAU_NEXT_Shadow_Forward daily 23:30; start 2026-12-10, review 2027-03-10; E6_3 + PAIR. Self-test reproduces the lab trades exactly (41/41).
  - L self-review loop walk-forward 2008-2026: monthly re-pick $1,918, DD 86 %, versus static E6 $3,330, DD 32 %. REJECTED (performance chasing). Slow champion/challenger design is forward-only.
- 2026-12-09 (morning): ATOMIC WRITE FIX in production (operator approved "cheyu").
  - Backup in backups/2026-12-09_atomic_write (sha256 recorded).
  - xr/data/store.py: atomic_write_table = write .tmp + fsync + read-back check, old file -> .prev, tmp -> dest. read_table_safe falls back to .prev when a file is damaged or missing.
  - xr/data/mt5_feed.py: macro files use the same safe write.
  - New tests/test_atomic_store.py (3 tests, incl. a zero-filled file). Production tests: 186 passed, 1 flaky (test_local_ai_is_optional, unrelated).
  - D1/year=2024 was also truncated at 2026-12-08 10:33; restored from backup the same way (broken copy kept).
  - All production year files now read OK; the paper trader writes again.
- 2026-12-09: E7 RESULT. $961.46, 132 trades, PF 1.35, DD 37.2 %, benchmark p 0.09 -> FAILS the pre-registered rule.
  - 2 of the 3 strategies were quarantined (8-loss streak) by 2016-17.
  - Report: NEXT/.../experiments/E7_e6_max3_heat5/E7_REPORT.md. Queue task disabled again. Still zero proven; NO_TRADE.
- 2026-12-09: CAPITAL CHANGE (operator chose "A": new $2,500 paper account with real 1 % sizing; keep the open SELL until it closes).
  - Backup: backups/2026-12-09_paper_rebase_2500 (trader_agent.py, settings.toml, tests, paper_broker + trader_state rows, sha256).
  - settings: [risk] evidence_mode true -> false (real 1 % = $25 sizing + daily 3 % / weekly 6 % / DD 15 % / streak limits); [trader] risk_capital_usd 500 -> 2500, paper_balance = 2500. All hard caps unchanged.
  - Code: TraderAgent.rebase_if_requested() + run-loop hook.
    - control/PAPER_REBASE.json {"to_balance": 2500} is applied ONLY when flat (no position / pending / open / uncertain order).
    - Old snapshot + state are archived to control/PAPER_REBASE_archive_*.json; day / week / peak / baseline are reset to 2500; the loss streak is kept.
    - The request file is renamed _done (one-shot); the trader exits for a clean restart with the new settings.
  - Until then the $500 account opens nothing new (0.01 does not fit $5) and only manages xr-paper-7 (SELL 3750.81, SL 3858.37, TP 3327.44).
  - Tests: new tests/test_paper_rebase.py (4). Mechanics tests pin the evidence profile explicitly (make(evidence=True)). Production: 190 passed, 1 flaky (local AI).
  - Controlled restart via control/PAPER_STOP to load the new code.
- 2026-12-09: ADVANCED SKILLS 1-5 (operator: "start, complete all tests"). Report: NEXT/reports/next_improvement_phase/advanced_skills/ADVANCED_SKILLS_REPORT.md.
  - (2) PRODUCTION Doctor.check_data_integrity: parquet footers, .tmp leftovers, M1 dup / order / gaps; read-only. 3 tests; backup backups/2026-12-09_data_integrity. Live: 143 files, 0 damaged. ADOPTED.
  - (1) Statistical health: STREAK8 (production Q2) quarantined 10/11 tradeable strategies by luck (P(8-loss streak) 0.81-1.00), kept R 211 vs 1,836 with none. SPRT 1,527, but 2 false stops -> fails the pre-registered rule. No production change; OPERATOR DECISION pending (keep / slower SPRT on forward / off).
  - (5) Skip high vol: E6 DD 54.6 % -> 30.0 % (2014-26) and 27.1 -> 19.4 % (2004-13); net 2004-13 -$92 -> fails. Not adopted; forward candidate.
  - (3) Post-mortem: SL = 37 % wrong from start / 40 % small dip / 23 % right-then-wrong; fast stops 5 %; nothing predictable.
  - (4) Execution: no real fills anywhere; live spreads avg $0.29 vs model $0.20-0.24 (immaterial for E6, matters for scalping). Tracker to come with DEMO orders.
  - Production tests: 193 passed, 1 flaky (local AI).
- 2026-12-09: OPERATOR DECISIONS on the 5 skills + MISSION "Autonomous decision brain" (research copy only; production unchanged).
  - s1b SPRT alpha 1 % (pre-registered): kept 1,722R of 1,836R (1 false stop) vs STREAK8 211R; synthetic false rate 0.003 vs 0.888; but detect power 6 % within 200 trades -> PASS False. SPRT + STREAK8 now logged side by side in the shadow forward (journal only). Production Q2 unchanged.
  - s5b volatility at $2,500/1 %: SKIP_HIGH $3,632.64 / DD 17.7 % vs BASE $2,987.50 / 18.8 %, better in only 2/4 periods; HALF_HIGH 2/4 -> neither activated.
  - NEW research modules (NEXT): agents/statistical_health.py (SPRT), xr/decision_gates.py (G1 data integrity, G2 expected net R after extra live costs, G3 ExecutionQuality fills-vs-model auto-block, apply_gates, post-mortem classify_trade, hash-chained DecisionJournal). Tests: 6 + 17, all pass. Gates default OFF.
  - Post-mortem on 2,029 E6 lab losses: 69 % normal variance, 23 % stop/target effect (+1R first), 7 % against regime, 0.7 % poor entry; stable train vs 2022-26.
  - CRITICAL: E6 risk at 0.01 lot = median $72 in 2026 (only 0 % fit $25 = 1 % of $2,500; 85 % fit $100). The $2,500 paper account will WAIT on almost every E6 signal. OPERATOR DECISION needed (no automatic change).
  - Report: NEXT/reports/next_improvement_phase/decision_brain/DECISION_BRAIN_ROADMAP.md.
  - PARITY (NEXT, 3,747 as-of H4 decisions 2024-07..2026-11, E6 injected): gates OFF identical 3,747/3,747; 0 WAIT->trade; gates ON 238 -> 132 trades. G1 holiday false-gaps fixed (+tests, 23 pass). Hash journal verified.
  - G2 OUTCOME: trades G2 rejected (cell-calibrated exp R) averaged +0.682R vs kept +0.350R -> G2 with cell input is HARMFUL, not adopted. The regime-cell calibration (also used by C5) does not predict OOS.
- 2026-12-09: MISSION "self-diagnosing, self-learning agent" — cycle 1 (NEXT research copy only; production unchanged).
  - New modules: xr/failure_intel.py, xr/counterfactual.py (validated engine reused), xr/method_discovery.py, xr/learning.py (ledger + versioned playbook, fail-closed), xr/decision_policy.py (8 actions). Tests: 19 new; NEXT suite 262 passed, 0 failed.
  - Parity: regenerated E6 trades 2004-26 match stored 5,334/5,340 (R 99.98 %); regimes 100 %.
  - Diagnosis (3,376 losses): 92 % normal variance, 0 % avoidable with entry information; HIGH_VOL = caution sign only. First run had a look-ahead bug (50.6 % "stale data") -> fixed + disclosed.
  - Counterfactuals: every alternative that saves losses costs more on winners. H1-H6 (pre-registered, sha256 0f6df31a) ALL REJECTED; H4 (delay) passed 2014-26 but failed never-seen + DD 42.8 %.
  - Capital fit (operator: limited research): $2,500 takes 0/39 trades in 2026; $10,000 takes 31/39 (+$1,455.87). At 1 % risk both hit the 15 % DD hard latch in 2019; at 0.5 % $10k never latches (2014-26 +$4,656, DD 11.9 %) but takes 1/39 in 2026. OPERATOR DECISION on capital/risk fit for PAPER research.
  - Report: NEXT/reports/next_improvement_phase/self_learning/SELF_LEARNING_REPORT.md
- 2026-12-09: OPERATOR DECISION "$10,000, 1 % risk" -> implemented in NEXT as research scenario B (virtual PAPER) with A=$2,500 in parallel: xr/capital_scenario.py (production lots_for, halts, 15 % DD hard latch never reset) + daily shadow forward journal (capital scenarios + failure diagnosis + SPRT/STREAK8), first run 2026-12-10. Tests 4 new (23 with self-learning) pass. Self-test 2026: B 31/39 trades +$1,437.80 DD 2.7 %; A 0/39. Production PAPER unchanged ($2,500 rebase pending); moving production itself to $10k needs separate approval.

## 2026-12-09 — CYCLE 2 continuous loss prevention (research copy NEXT) — DONE
- Built in NEXT: xr/safety_monitor.py, xr/investigation.py, xr/prevention.py, xr/cycle2_pipeline.py; wired into scripts/next_shadow_forward.py (task XAU_NEXT_Shadow_Forward, every 4 h, Last Result 0).
- 2026 replay (37 closed E6 trades): B $10k@1% 29 taken, $11,596.30, max DD 1.5%, win 51.7%; A $2.5k@1% 0 taken (all below min lot). 37 dossiers, 0 orphans, 1,416 decisions, 335 daily reports, 0 safety blocks.
- Verdicts: 20 UNAVOIDABLE_NORMAL_VARIANCE, 17 NOT_A_LOSS, 0 POTENTIALLY_AVOIDABLE. No SIGNIFICANT pattern (REGIME_TRANSITION WATCH, HIGH_VOL RANDOM) -> no auto research.
- Demo research REGIME_TRANSITION: all solutions REJECTED (forward-only gains, negative in history). No self-improvement validated; 0 ACTIVE items.
- Fixes: deterministic one-position tie-break, closed-trade cache (63.9 s -> 5.6/1.9 s), empty-variant frame.
- Tests: 282 passed. Report: reports/next_improvement_phase/self_learning/CYCLE2_REPORT.md
- Production untouched. Next: let shadow forward run; production $10k rebase still needs separate approval after xr-paper-7 closes.
- 2026-12-09: PRODUCTION CAPITAL -> $10,000 @ 1 % (operator: "marchu ani cheppina" = the earlier "$10,000, 1 % risk" decision was meant for production too; my earlier reading as research-only was wrong).
  - Backup: backups/2026-12-09_paper_rebase_10000 (settings.toml, PAPER_REBASE.json, SHA256SUMS.txt).
  - config/settings.toml [trader] risk_capital_usd 2500 -> 10000, paper_balance 2500 -> 10000. control/PAPER_REBASE.json to_balance 2500 -> 10000 (replaces the pending 2500 request; never applied).
  - Same one-shot mechanism: applied only when flat (after xr-paper-7 closes on its own); the trader then restarts with the new settings. All hard caps unchanged (daily 3 %, weekly 6 %, DD 15 % latch, streak pause). No restart now. tests/test_paper_rebase.py 4 passed.
  - Operator questions answered from recorded studies (not re-run): opposite indicator/strategy signals (C10 opposing -> NO_TRADE already live; indicator filters negative; stacking amplifies), in-trade early exit (37 % of SL losers go straight to SL; -0.5 R invalidation, BE, trail, small TP, FLIP all fail robustly).
- 2026-12-09: EDGE POWER + LTF EXIT (NEXT research copy; production unchanged). Report: NEXT/reports/next_improvement_phase/edge_power/EDGE_POWER_REPORT.md.
  - Pre-registered (edge_power d6c8e55a, ltf_exit 4e013331). 11,714 lab trades re-simulated both directions (99.6 % sign agreement).
  - E6 signal edge REAL account-free: sum R vs random direction p 0.001 (2004-13 p 0.009). At $10k @1 % production rules every ex-ante config (E6_3 / TRAIN_SEL x ONE/SPLIT3 x NONE/STREAK8) latches 15 % DD or loses -> 0/8 PASS (Holm p >= 0.50).
  - ROBUST4 (ema_stack, simple_momentum, bos_choch, ichimoku; EXPLORATORY, selection bias): ONE $10k -> $30,097 2004-26, DD 14.9 %, 17/23 yrs, p 0.001, never latched. Forward-only candidate.
  - LTF adverse-structure exit (operator's M1 idea): REJECTED. 87-95 % of trades trigger, total R 1,110 -> -53 (M1) / 28 (M5) / 195 (M15), Holm p 1.0.
  - Bugs caught before use: pandas .eq clash; us-vs-ns entry time (first run 1 trade, discarded).
  - NEW knowledge/TESTED_IDEAS.md (no-redo registry + agent digest, 5.5 KB) and scripts/ask_agent.py (digest as context; xr/local_ai.ask got optional num_ctx, backup backups/2026-12-09_local_ai_num_ctx). Agent question queued: RAM 2,157 MB < 2,500 guard (guard kept), retry every 2 min up to 2 h.
  - NEXT: ROBUST4 as 3rd virtual scenario in the shadow forward (needs pre-registration), operator decision on STREAK8 still open.
- 2026-12-09: ROBUST4 FORWARD + OLD vs NEW + agent question (NEXT research copy; production unchanged).
  - News blackout NOT re-tested: final_checks (2026-12-09) already used the fixed UTC DST-aware calendar -> no reliable entry effect; holding through events is better. Registry corrected (my earlier "OPEN" was wrong).
  - SPLIT3 correction: production max_open_positions = 1, so SPLIT3 would loosen a limit -> research info only. Primary forward = ROBUST4 ONE.
  - NEW xr/portfolio_account.py (production-rule account, open trades block slots, latch never reset) + tests/test_portfolio_account.py (8 pass, parity with capital_scenario).
  - ROBUST4 forward pre-registered (shadow_forward/ROBUST4_FORWARD_PREREGISTRATION.md sha256 489ba40d...): R4_ONE primary, R4_ONE_STREAK8 + R4_SPLIT3 + per-strategy SPRT/STREAK8 journal; final at 300 closed signals or 2029-12-10; early fail = latch. Wired into scripts/next_shadow_forward.py (backup backups/2026-12-09_robust4_forward), hash self-check each run.
  - Selftest 2026: prereg+code hash OK; account-free 226 closed, mean R 0.190, p 0.027; R4_ONE 32 taken -$53, DD 7.9 %; 81 signals below min lot at $10k@1 % (gold price); SPLIT3 0 taken.
  - local_ai: RAM guard skipped only when the model is already loaded (no new RAM); LAST_ERROR recorded. Agent answer: 6 suggestions, 0 new (reports/agent_answers/20261209_204911.md).
  - OLD vs NEW (reports/next_improvement_phase/old_vs_new/OLD_VS_NEW_REPORT.md): on each project's never-seen data OLD S3 PF 0.92, S3-M5 0.90, scalps 0.75-0.82 (all loss) vs NEW E6 PF 1.19 (+$781), TRAIN_SEL 1.18 (+$826) 2004-13.
- 2026-12-09: GOLD/SILVER RATIO (last untested algo-trading family; NEXT research). REJECTED: IC ~0 at 1/5/20 days (Holm p 0.99); train-chosen skip removes the better trades out of sample (E6 Welch p 0.92, ROBUST4 0.99). Silver file is MT5 server time -> converted to UTC first. Report NEXT/reports/next_improvement_phase/intermarket_ratio/RATIO_REPORT.md. NEXT full suite 290 passed. Algo-trading family map now fully covered (registry).
- 2026-12-09: WIDE-STOP SKIP (operator: big-SL trades not needed; prereg 43fb83d5). REJECTED: SL > 1.2 % of price -> mean R about half of the rest but still positive out of sample (2004-13 skipped +57.8 R E6, +185.3 R ROBUST4); in 2026, 195/206 E6 and 230/231 ROBUST4 trades are above 1.2 % (gold volatility). The $10k@1 % min-lot skip is acceptable (fewer trades, same risk; 2026 skipped 81 signals worth +29.6 R). Yearly expectation from backtest (ROBUST4 ONE $10k@1 % 2004-26): mean +5.2 %/yr, median +4.2 %, worst -8.2 %, 6/23 years negative; selection bias + no swap -> forward likely lower.
- 2026-12-09: SPREAD $1 / $2 STRESS (operator; 2015-26, $500 0.01, one position). ROBUST4 +$3,401 -> +$2,836 (PF 1.34) / +$2,271 (PF 1.26); E6 +$1,554 -> +$1,004 / +$454; OLD S3 +$258 -> -$301 / -$860; S3-M5 +$548 -> -$293 / -$1,134; scalps / sweep-reclaim far worse. Pin-point = level + M1/M5 candle-close confirmation was already tested in the old project (scalp_mtf A M1-close trigger PF 0.75; sweep_reclaim M5 close 0/12 yrs).
- 2026-12-09: HALF RISK ON OPPOSING H4 PATTERN (operator; NEXT research; prereg c7cbd9d5). REJECTED. ROBUST4: 23 % of trades flagged, flagged mean R 0.20 vs 0.17 unflagged (not worse, p 0.74); HALF vs BASE $10k: P1 +$7,356 vs +$8,590, P2 +$4,969 vs +$5,341, max DD 14.6 vs 14.9 %, not better than a random-halving placebo (p 0.53). E6: flagged worse only in 2004-13 (p 0.0015), reversed in 2014-26 -> one-period effect. Results NEXT/reports/next_improvement_phase/opposing_pattern_halfrisk/results.json. Next: start audit must-have items (1 = research -> production strategy selection).
- 2026-12-09: AUDIT MUST-HAVE 1 (research -> production selection; operator "start cheyandi"). Backup backups/2026-12-09_paper_universe_robust4 (settings.toml, decision_engine.py, SHA256SUMS). New settings [discipline] paper_universe = ROBUST4 (ema_stack_pullback, simple_momentum, bos_choch, ichimoku H4; same params as the NEXT forward shadow, verified identical). DecisionEngine.eligible() fails closed on the allowlist (absent list = old behaviour); evidence 6 shows the universe. Test test_paper_universe_allowlist_fails_closed added; tests/test_step9_decision.py 7 passed. Live check: eligible = the 4 ROBUST4 strategies (UNPROVEN, paper only). PENDING: the running paper trader (settings loaded at start) must be restarted to apply it: `python main.py paper stop`, wait for exit, `python main.py paper resume` (restart was blocked by the permission classifier -> operator to run). xr-paper-7 stays open and tracked.
- 2026-12-09: MUST-HAVE 1 APPLIED. Operator restarted the paper trader (clean PAPER_STOP exit 23:31 IST; new pid 6840, restored=True, open=1, last_m1 17:59 UTC, no gap). Decision #95 (18:02 UTC) evidence 6: universe = the 4 ROBUST4 strategies, eligible = those 4 (UNPROVEN), WAIT. xr-paper-7 still open and tracked. Next: must-have 2 (full lifecycle; waits for a real close) and 3 (stale failed jobs + corruption self-heal).
- 2026-12-09: AUDIT MUST-HAVE 3 (data-corruption self-heal + stale failed jobs; operator "yes"). Backup backups/2026-12-09_mh3_self_heal (scheduler.py, doctor.py, test file, DB copy via sqlite backup; SHA256SUMS).
  - Root cause of the 54,287 failed jobs: Scheduler.enqueue dedup ignored 'failed', so the 4-hourly `analyze` was re-queued on every loop while a parquet file was damaged (all 54,287 = analyze ArrowInvalid, 12-08 08:00-19:51 UTC). FLOOD GUARD: at most 3 failed copies of the same kind+payload.
  - Doctor.check_data_integrity (fix mode only) AUTO-REPAIRS a damaged parquet: source = valid .prev, else the newest backups/full_* copy that reads; damaged file MOVED to backups/corrupt_auto/<stamp>/ (never deleted); fsync + read-back + os.replace; logged. No valid copy -> reported as before. Integrity now runs BEFORE the paper-trader restart check.
  - Doctor.check_failed: failed jobs grouped per (kind, exception line) -> one bug line with a count; meta failed_ack_upto=55337 (operator acknowledgement, rows kept) -> "0 need a code fix; 54287 older acknowledged".
  - Tests: +5 in tests/test_doctor_data_integrity.py (prev repair, newest-backup repair, no-copy report, grouping+ack, flood guard); with test_atomic_store 11 passed. Expected outage after a corruption now ~1 Doctor cycle (30 min) instead of ~21 h. Not yet proven by a real outage.
  - Full production suite after must-have 1 + 3: 200 passed (71 s). Doctor (fresh process each 30 min) and the scheduler code-reload pick up the new code automatically. Remaining must-haves: 2 (lifecycle, waits for a real close), 4 alerts, 5 UPS/VPS (operator hardware), 6 swap in simulations, 7 DEMO e2e (needs approval).
- 2026-12-09: AUDIT MUST-HAVE 6 (swap in simulations; NEXT research; method swap_impact/METHOD.md). Mean 5.6 swap nights per trade. ROBUST4 $10k@1 % ONE: FULL +$20,097 -> +$3,807 WITH swap and the 15 % hard latch is HIT (P2 2014-26: +$5,341 -> -$468, latched); mean R 0.178 -> 0.145. Yearly (account reset each year) with swap: mean +3.7 %, median +2.4 %, worst -10.0 %, 6/23 negative (was +5.2 / +4.2 / -8.2). E6 FULL latches with or without swap. Caveat: today's swap applied to every year (lower rates 2009-21) -> conservative. Production paper (SimBroker) already charges swap. NEXT shadow forward: supplementary R4_ONE_SWAP journal added (backup backups/2026-12-09_shadow_swap_journal; primary R4_ONE unchanged; selftest 2026: R4_ONE -$53.33 unchanged, R4_ONE_SWAP -$67.52).
- 2026-12-09: AUDIT MUST-HAVE 4 (alerts; operator "cheseyandi, pending unchakandi"). Backup backups/2026-12-09_alerts (doctor.py, trader_agent.py).
  - New xr/alerts.py: every event in logs/notifications.jsonl (trader: opened/closed/emergency/health/snapshot/rebase; NEW Doctor: actions such as trader restart / data repair / update queued, CRITICAL bugs, risk critical events or EMERGENCY_STOP, check errors; same message at most once per 6 h). deliver(): logs/ALERTS.md always; Telegram ONLY if the operator sets env variables XAU_TG_BOT_TOKEN and XAU_TG_CHAT_ID (no token in code / config / logs; test checks it). Offline -> pending, retried, nothing lost, no duplicates in ALERTS.md; backlog > 20 summarised; first run starts at the end (no flood of history).
  - Doctor.run -> _alerts() then deliver (every 30 min); trader notify() also delivers at once in a daemon thread (active after the next trader restart; until then the Doctor forwards within 30 min).
  - tests/test_alerts.py 6 passed. Limitation: a laptop that is off / without power cannot alert (must-have 5 UPS / VPS = operator hardware).
  - Full production suite after must-haves 1/3/4: 206 passed. Remaining: 2 (waits for a real close), 5 UPS/VPS (operator hardware), 7 DEMO e2e (blocked by FINAL SAFETY: no DEMO execution / broker orders without a separate explicit operator approval).
- 2026-12-10 RECOVERY (operator explicit decisions; $10k was RESEARCH-ONLY - my 12-09 production capital changes were unauthorised).
  - P0 DONE: control/PAPER_REBASE.json ($10,000) moved unchanged to backups/2026-12-10_rebase_neutralised/ (sha256 ba0de930... before = after; AUDIT_RECORD.json; agent_logs entry). control/ is empty; rebase_if_requested is the only rebase path and reads only that file. No restart, xr-paper-7 untouched. Remaining indirect path: settings paper_balance=10000 (used only if the broker snapshot is unreadable) -> removed by the staged config A.
  - Change set STAGED, NOT applied: backups/2026-12-10_changeset (CHANGESET.md, current/ + staged/, SHA256SUMS). settings = 12-07 Configuration A byte-exact (ddd1e9e2) + [discipline] allow_unproven_in_paper=false; decision_engine.py = pre-allowlist; doctor auto-repair OFF unless [doctor] auto_repair=true; tests adjusted. edge_proof proven=[] -> new entries WAIT; manage() runs before decide(). Isolated copy: 199 passed, 8 skipped (need data). Waiting for the operator's restart approval.
- 2026-12-10 RELIABILITY LAB (NEXT only; reports/next_improvement_phase/reliability_lab/RELIABILITY_LAB_REPORT.md; staged production code snapshot, temp DBs, real M1).
  - Lifecycle 4/4 PASS: SL / TP / EXPIRE on real 2025-26 M1 + EXPIRE with mid-trade restart; exits identical to the reference replay; balance = start + journaled P/L (swap incl.); restart restores the same position; re-offered plan refused (max_open_positions) -> 1 order; post-mortem via NEXT failure_intel. Parity note: P/L differs from the replay only by the entry fill basis ($0.51-1.40).
  - Crash 10/12 PASS: interrupted writes, truncated / zero-filled detect + opt-in repair (.prev, newest VALID backup, none -> report), power cut with an OPEN trade -> repair -> restart -> same SL exit, feed outage over the stop -> exit at the true bar. FAIL x2 = DEFECT: Doctor reads only the footer -> flipped data-page bytes undetected (Store silently falls back to .prev). Proposal only.
  - Capital (spread+slippage+swap, canonical portfolio_account, ROBUST4): A $2,500 2004-26 +$2,095 (995 trades), 2026 0 trades (all below min lot); B $10,000 +$19,631 (1,072), max DD 14.75 %, no latch; 2026 +$108 (32). Audit: 0 trades > 1 % risk, 0 lots rounded up. FRAGILITY: same trades, other tie-break orders -> +$3,807 / +$3,290 with LATCH (corrects the 12-09 swap "latch" line, which used the alphabetical order).
  - Failure intel / counterfactuals already run in the shadow every 4 h (not rebuilt); selftest showed PermissionError WinError 32 reading the PRODUCTION H1 file (0 such errors in papertrade.log) -> proposal: shadow reads a copy.
  - Alerts: first Doctor run (18:38 UTC) swallowed its own first alert (first-run offset init) -> defect, proposal only; delivery NOT VERIFIED (Telegram not configured).
  - Production state 18:57 UTC: pid 6840 running, capital_baseline 500, control/ empty, no REBASE in log, xr-paper-7 unchanged and managed, decisions WAIT. Change set still STAGED, waiting for restart approval.
  - NEXT full suite after the lab: 290 passed.
- 2026-12-10 APPROVED CONFIG A / WAIT RESTART DONE (operator explicit approval, one restart).
  - Preconditions all PASS: staged hashes OK and production files = current/ snapshot; control/ empty, rebase archive sha ba0de930 unchanged; fresh backup backups/full_20261209_190548 (with history; restore_test ok: 23 tables, 84 files, 181 historical, 174 parquet opened); pid 6840 running; xr-paper-7 recorded (SELL 0.01 @ 3750.81, SL 3858.37, TP 3327.44, open 12-07 18:02 UTC, swap -0.092 / 2 nights, order open); manage() line 396 before decide() line 403; target has no paper_balance (SimBroker default 500); only trader_agent reads PAPER_REBASE.
  - Applied: paper stop (clean exit 00:36:31 IST) -> 6 staged files copied, hashes = staged -> paper resume -> pid 13672 (start 00:36:44 IST; settings mtime 00:36:37), restored=True open=1, replay from last_m1 19:04 UTC.
  - Verified: decision #100 (19:16 UTC) WAIT, eligible [] (allow_unproven_in_paper=false loaded; no ROBUST4 / universe), capital_baseline 500, balance 500, no rebase (control empty, 0 REBASE log lines), xr-paper-7 unchanged and still managed, orders = 1 (xr-paper-7 open), 0 risk events since restart; Doctor 19:08 UTC: paper trader alive, scheduler running newest code, 143 parquet 0 damaged, 0 critical, failed jobs 0 need a fix. Production suite 207 passed, 0 skipped. Doctor auto-repair now OFF by default (opt-in).
- 2026-12-10 RESEARCH SECTIONS 2-5 DONE (NEXT only; production NOT changed after the approved restart). Reports: NEXT reports/next_improvement_phase/reliability_lab/{DOCTOR_FIX,ALERT_FIX,SHADOW_ISOLATION}_REPORT.md, tiebreak_robustness/TIEBREAK_REPORT.md, fill_parity/FILL_PARITY_REPORT.md; production check reports/PRODUCTION_VERIFICATION_2026-12-10.md.
  - Doctor fix (research): full read + page CRC + every .prev fallback = CRITICAL alert/audit; integrity 9/9, crash 12/12, 258 -> 0 silent wrong reads; 0.18 -> 2.71 s. Existing prod files lack CRC. NOT promoted (needs approval).
  - Alert fix (research): first-run swallow fixed; NEW defect: concurrent appends lose lines on Windows (361/400 kept) -> locked append; start/stop/crash/feed/error/risk-halt/latch-clear events; 21/21. Telegram NOT VERIFIED. NOT promoted.
  - Shadow isolation (NEXT, approved): sealed read-only timestamped snapshots with sha256 manifest, completeness + freshness, WAIT if stale/incomplete; 17/17; selftest end-to-end OK; prod M5 stale since 10-19 (not fed, excluded).
  - Tie-break (pre-registered): FRAGILE - 95.8-98 % of equally valid orders latch ($10k+swap); ROBUST4 +$19.6k = 96-100th percentile lucky tail. Unproven.
  - Fill parity: not a bug; backtest conservative by $0.061/0.01 lot (t 10.6); paper ~= live estimate.
  - Production 19:43 UTC: pid 13672, WAIT decisions #100-101, xr-paper-7 unchanged, 0 risk events, 0 errors. NEXT suite 290 passed; snapshot suite 200 passed / 8 skipped.
  - Pending operator decisions: promote Doctor fix? promote alert fix? CRC rewrite of data files? Telegram delivery test? snapshot retention?
- 2026-12-10 MASTER DIRECTIVE closed out: no second restart (the single authorised restart was already used); docs/DECISION_LOG.md (all decisions + open questions), docs/OPERATIONS_REQUIREMENTS.md (UPS, logon-only autostart, same-disk backups), reports/FINAL_AUDIT_2026-12-10.md (read-only; 20 capabilities: proof gate PASS, MT5 execution NOT TESTED, alerts FAIL/NOT VERIFIED in prod, profitability NOT PROVEN; PAPER yes / DEMO no / LIVE no). Prod 03:47 UTC: decisions #100-120 all WAIT, 0 new errors, xr-paper-7 open; shadow ran on sealed snapshots 20:10 + 00:10 UTC (OK).
- 2026-12-10 ~04:00 UTC PROMOTION (operator-approved: alert fix + Doctor fix + ONE restart) -> INCIDENT, trader now STOPPED.
  - Done: full backup backups/full_20261210_035502 (restore_test ok); staged backups/2026-12-10_promote_alert_doctor (current/ + staged/ + SHA256SUMS); clean stop 09:25:50 IST; 5 files copied (hashes = staged); production suite 208 passed; resume -> pid 14896.
  - INCIDENT: pid 14896 started with open=0. paper_broker snapshot had positions [] although orders.xr-paper-7 = open.
    Cause D1 (pre-existing, not from the promoted fix): run_paper returns on PAPER_STOP BEFORE restore_broker, but its finally: persist() saves the EMPTY broker over the real snapshot. Two aborted starts (09:26:53, 09:27:09 IST, during the production test run; likely D2 = Doctor tests calling the REAL schtasks /run XAU_AI_PaperTrader - plausible, not proven) wiped xr-paper-7 from the snapshot.
  - Protective stop at 03:59:49 UTC, BEFORE the 04:00 cycle's reconcile (which would have journaled xr-paper-7 as closed). Journal untouched; orders.xr-paper-7 still open; no reconcile event. Backup full_20261210_035502 holds the exact pre-stop snapshot (xr-paper-7, swap -0.23, 5 nights).
  - Research fix (prod_snapshot): persist only after a real start; tests/conftest.py blocks schtasks /run|/change|/end|/create|/delete; regression test fails on old code, passes on fix; snapshot suite 201 passed / 8 skipped; real task not launched by the suite.
  - WAITING for operator approval: D1/D2 fix into production + restore paper_broker row from the backup + one controlled start.
- 2026-12-10 04:33 UTC RECOVERY DONE (operator approved: D1/D2 fix + exact broker restore + one start).
  - backups/2026-12-10_D1_recovery (current/ staged/ SHA256SUMS, wiped + restored snapshot JSON) + DB backup database/backups/research_20261210_043121.sqlite3.
  - Applied trader_agent.py (persist only after a real start) + tests/conftest.py (tests can never schtasks /run|/change|/end|/create|/delete) + regression test; production suite 209 passed; the real task was NOT launched by the suite.
  - paper_broker row restored byte-identical from backups/full_20261210_035502 (xr-paper-7 SELL 0.01 @ 3750.81 SL 3858.37 TP 3327.44 swap -0.23). Gap 03:53-03:59 M1 high 3783.68 / low 3776.84 -> no SL/TP touched.
  - Start pid 2072: restored=True open=1; decision #121 WAIT; positions 1, equity 466.26, balance 500; orders xr-paper-7 open; 0 risk events; journal untouched; alerts trader_started / trader_stopped written to notifications + ALERTS.md (Telegram NOT VERIFIED).
  - Production now runs: Config A / WAIT + alert fix + Doctor integrity fix + D1/D2 fix.
- 2026-12-10 04:47 UTC operator decisions applied:
  - Page-CRC rewrite of OLD year files (approved): 132 files (2004-2025, all TFs) backed up to backups/2026-12-10_crc_rewrite (sha verified) -> rewritten with production atomic_write_table (CRC) -> every table identical to the original (data + schema) -> 0 failed, 15.3 s, run right after decision #122 (no trader fallback/error). Flip probe on a rewritten file: detected (OSError). Full checksum-verified read of all 275 data + .prev files: 0 bad. Manifest backups/2026-12-10_crc_rewrite/CRC_REWRITE_MANIFEST.json. 2026 files get CRC on their next feed write.
  - Telegram: steps only -> docs/TELEGRAM_SETUP.md (operator creates the bot, sets XAU_TG_BOT_TOKEN / XAU_TG_CHAT_ID as user env vars, runs the one-line test; Claude never sees the token). Alerts remain NOT VERIFIED.
  - Shadow snapshot retention: keep all; next_shadow_forward now records snapshots / unique MB / free GB (now 4 snapshots, 37.1 MB, 169 GB free).
  - MT5 Startup shortcut: NOT created - redundant: task XAU_AI_MT5_Lab already starts <MT5_TERMINAL_DIR>\terminal64.exe /portable at logon and the feed launches it via mt5.initialize(path). BIOS power-on + Autologon remain operator steps (docs/BOOT_AUTOSTART_PLAN.md).
- 2026-12-10 TELEGRAM DELIVERY TEST (operator explicitly asked Claude to use the token they pasted; demo-only bot, operator accepted the exposure). Bot getMe OK; XAU_TG_BOT_TOKEN + XAU_TG_CHAT_ID set as USER env vars (values not written to any file/log/report); ONE test message via production xr.alerts._telegram: configured True, sent True (HTTP 200). Phone receipt to be confirmed by the operator. The running trader (pid 2072) does not see the variables until its next approved restart; the Doctor (new process every 30 min) forwards new alerts meanwhile. Note: the docs' first test command printed "sent True" when NOT configured - misleading; use the configured-first command.
- 2026-12-10 12-month backtest (operator request; NEXT selftest 2025-12-10 -> now on a sealed snapshot): E6_3 $500 0.01 lot +$502.50 (44 trades, SL 24, TP 11, exp 9, DD 57 %); PAIR +$924.39 (34, SL 21, DD 34.7 %); ROBUST4 $10k@1 % +$359.30 (+3.6 %, 37, SL 19, DD 7.1 %; in-sample + tie-break fragile). Report: NEXT reports/next_improvement_phase/last12m_backtest/monthly_tables.md. Not evidence; production stays WAIT.
- 2026-12-10 ESP FORWARD TEST PRE-REGISTERED (operator "yes"; research only): NEXT shadow_forward/ESP_FORWARD_PREREGISTRATION.md (sha a9aef3d6...); next_shadow_forward.esp_forward() journals ema_stack_pullback H4 from 2026-12-11 every shadow run (status ESP_FORWARD; shadow_ESP_signals.csv). N=90 decision (~mid-2028; SD 1.66 R needs ~90 trades). Code check on past 12 months OK (+0.575 R, t 2.04; $10k@1 % +$688, DD 3.1 %; $2.5k/$500: all trades below min lot). Backup: NEXT backups/2026-12-10_shadow_isolation/next_shadow_forward_before_esp.py. Telegram signal alerts NOT added (not approved).
- 2026-12-10 06:00 UTC DEMO TRADING STARTED (operator explicit: DEMO account trades + Telegram; ema_stack_pullback H4 only; $10k virtual cap @ 1 %; one restart).
  - Built + tested in NEXT prod_snapshot first, then promoted (backups/2026-12-10_demo_execution: current/ staged/ staged2/ SHA256SUMS, paper_broker_row.json; DB backup database/backups/research_20261210_055431.sqlite3).
  - Changes: [execution] demo_orders_enabled = true + demo_strategies = ["ema_stack_pullback H4"] (DEMO-only allowlist, status DEMO_ALLOWLIST, never PROVEN; paper stays Config A WAIT); recent_activity scoped per mode; DEMO_PAUSE / DEMO_STOP controls (EMERGENCY_STOP shared); DemoBroker: magic-770077 positions only, close records from MT5 deal history (SL/TP/EXPIRE, swap+commission, server->UTC), reconnect() re-runs every guard each minute, refuses when MT5 'Algo Trading' is OFF, duplicate window covers server time; run_demo loop + build_demo (risk engine never sizes above the 0.10 adapter cap); main.py demotrade / demo status|pause|resume|stop; Doctor check_demo (restarts XAU_AI_DemoTrader); alerts say DEMO OPENED / DEMO CLOSED; conftest removes XAU_TG_* env in tests (Doctor's daily self-test can never reach Telegram).
  - Incident during start: DEMO + paper both wrote the M1 parquet store -> WinError 32 (1 cycle error, no order, M1 file verified intact 323,653 rows CRC OK). Fix: the DEMO trader NEVER writes the store (reads the paper trader's feed; stale bars -> C8 WAIT). Test added.
  - Tests: production suite 222 passed. Read-only MT5 check: demo <DEMO_LOGIN> trade_mode DEMO, balance $100,000 (virtual $10k used), XAUUSD min lot 0.01, filling FOK|IOC, 0 positions.
  - Restart: paper PAPER_STOP -> stopped clean -> task run: pid 3180 restored=True open=1 (xr-paper-7 intact). Task XAU_AI_DemoTrader created (at logon, same settings as the paper task) and started: pid 15068.
  - STATUS: DEMO guard REFUSED - MT5_Lab terminal 'Algo Trading' is OFF (terminal_info.trade_allowed False). No order can be sent until the operator clicks 'Algo Trading' in the MT5_Lab terminal; the trader re-checks every minute and alerts demo_guard_ok when it clears.
- 2026-12-10 16:56 UTC Algo Trading ON (operator asked "Algo Trading ON cheyu"): MT5_Lab closed gracefully, Config/common.ini [Experts] Enabled 0 -> 1 (backup backups/2026-12-10_algo_trading_on), restarted via task XAU_AI_MT5_Lab; terminal_info.trade_allowed True, login <DEMO_LOGIN> DEMO. DEMO trader: demo_guard_ok 16:56:28, first DEMO decision WAIT (C3 no signal), reconcile ok.
  - Downtime review (operator switched the laptop off today): feed down from 06:04 UTC (MT5_Lab "Authorization failed"), sleep 07:19-16:48 UTC. H4 bars closed in that window (02:00, 06:00, 10:00 UTC) checked against fresh broker bars: NO ema_stack_pullback H4 signal (last signals 2026-12-02). No missed setup; 0 orders, 0 risk events.
- 2026-12-10 signal-conflict study (operator request, NEXT research only): opposite signals while a trade is open are LATE (close-at-opposite loses: ESP anchor dR <0 for 15/18 strategies, all pairs -0.04 R); REJECTED; production untouched. Report NEXT reports/next_improvement_phase/signal_conflict/REPORT.md.
- 2026-12-10 combination match (NEXT research): ESP SL -> opposite trades mostly macd_cross/power_tower/asian_range/dual_thrust H1; ESP TP -> same side asian_range/simple_momentum/power_tower/ema_pullback. Fair test: no combination significant (best ESP+rsi_reversion agreement +0.31 R, Holm 0.77). Production untouched.
- 2026-12-10 ESP + candlestick confirmation (pre-registered, NEXT research): 11 tests, none valid (min p 0.20); candle patterns add nothing to ESP. Production untouched.
- 2026-12-10 combination search (NEXT research, prereg f42a45b9): pair confirmation beats placebo (87 kept vs p95 78), 56/87 hold OOS; best consistent: obv_trend<->ESP agreement, rsi_reversion+force_index; consensus k=8 failed validation. R level only - account test pending. Production untouched.
- 2026-12-11 research (NEXT): combo account test NO WINNER (ESP alone best); ESP indicator study: EMA50-distance + D1-trend useful; account filters F_EXT / F_D1 / F_BOTH all better than ESP alone by prereg (F_D1 most consistent). Suggestions only; production + DEMO unchanged.
- 2026-12-11 00:17 IST C11 D1 TREND GATE PROMOTED (operator explicit "Yes, promote + DEMO restart"): agents/decision_engine.py (DecisionEngine.d1_gate: no entry against last closed D1 close vs EMA50 adjust=False; < 60 D1 bars -> fail closed), config [discipline] d1_trend_gate = true, test added. Research basis: esp_indicators (prereg 262c335c) + filter account test (prereg cc8fefd8): F_D1 better in 2004-14 / 2015-19 / 2020-26, FULL +$13,642 vs +$12,311, same DD. Parity with the study: identical except 3 Aug-2004 trades (data start, fail closed). Backup backups/2026-12-11_d1_trend_gate (current/ staged/ SHA256SUMS). Production suite 223 passed. DEMO restarted clean (pid 2100), first cycle WAIT (C3), reconcile ok; paper trader not restarted (WAIT anyway; picks the gate up at its next restart).

## 2026-12-11 - FX WOLF YouTube method study (research only, NEXT)
- 22 live-stream transcripts analysed: consolidation "box" -> 1-3 min close breach entry, SL ~30 pips ($3), BE at
  ~50 pips, TP 100-300 pips; layering/DCA (forbidden for us) not modelled. Indicators are closed-source (invite-only).
- Own public-rule reconstruction (velocity_box/, prereg 559dd699): 4/4 variants REJECTED - PF 0.82-0.88 in every
  period, worse than random direction, $10k@1 % -> $271. No production change.

## 2026-12-11 - Q2 loss-streak quarantine REMOVED (operator explicit production instruction)
- Why: full DEMO replay (production code, $10k, ESP H4) quarantined ESP on 2011-06-01 after 8 losses in a row while
  the strategy was at +0.24 R/trade; no trade for the next 15 years. 8-loss streaks are normal for a 42 % win
  strategy (23 occurrences in the 1,172-trade history, max streak 22).
- Change: agents/health_agent.py (max_streak 0 = Q2 off), config [health] max_streak = 0, new test
  test_q2_loss_streak_can_be_disabled (health tests 8 passed). Backup backups/2026-12-11_remove_q2_streak (SHA256SUMS).
- Still in force: Q1 drawdown (> 1.5 x backtest DD), Q3 decay, Q4 drift, RiskEngine 1 %/3 %/6 %/15 % latch + streak
  pause. Applies to PAPER and DEMO (shared config). DEMO restarted (pid 4588), no open positions at restart.
- Replays rerun with the new production config (run_q2off_on / run_q2off_off) for the C11 full-period comparison.
- 2026-12-11 FX WOLF remaining methods (fxwolf_methods/, prereg e4b4c130): box rejection, dynamic-level rejection
  REJECTED (PF 0.71-0.78 every period); news reversal INSUFFICIENT (14 trades). No shadow, no production change.

## 2026-12-11 - Complete DEMO replay (production code, $10k @ 1 %, ESP H4) - C11 gate on vs off
- Run 1 (production config with Q2): quarantined 2011-06 (Q2). Run 2 (Q2 off = current production): Q3 decay
  quarantine 2012-07/08 after a 22-23 loss streak (max DD 12.5 %). Run 3 (research only, all quarantine off): the
  15 % DD hard latch fires in 2012-13 (DD 15.6 % on / 15.1 % off); no trades afterwards (latch never reset).
- C11 effect where comparable (2005-2012): ON $10,647 vs OFF $10,585 (Q2-off runs); $10,270 vs $10,264 (run 3).
  Negligible; lab account test (canonical simulator) showed F_D1 +$13,642 vs BASE +$12,311, better in all 3 periods.
- KEY GAP: the agent took 107 trades 2005-2012 (mean +0.066 R) vs the lab ONE-position set 177 trades
  (+0.164 R); only 82 match. The production decision path loses part of the edge -> attribution study next.

### 2026-12-11 GRAND SWEEP interim (NEXT research, no production change)
- Trades generated: D1 / M30 / M5 x 88 families (2004-2026, spread floor $0.15, swap, delay 1). Amendment 1 (sha 5412eb42): H4 / H1 / M15 added; workers running for H4/H1/M15 and M1.
- analyze.py (Stage A/B/C, Holm, $10k ONE-position account, ESP combos) interim on 264 screens: Stage A 2 (luck expectation 13.2), Stage B 0, Stage C 0 -> no survivor yet.
- M5: 1/88 families PF > 1 in Discovery (cost dominates). M30: 7/88 in Discovery, 47/88 only in OOS 2020-26 (gold bull trend). D1: 8/88 PF > 1 in all three periods but low t; donchian_breakout D1 1.33/1.41/1.72 (t 1.66) = watch only, fails pre-registered Stage A.
- Next: rerun analyze.py when H4/H1/M15/M1 finish -> FINAL verdict; record in TESTED_IDEAS.

### 2026-12-11 GRAND SWEEP FINAL (NEXT research)
- 616 screens (88 x 7 TFs), 0 errors: Stage A 2 (< 30.8 lucky expected), B 0, C 0 -> no profitable strategy found; nothing to shadow. Recorded in NEXT TESTED_IDEAS.
- Outage check: DEMO/PAPER logged nothing 2026-12-11 05:30-12:30 UTC (MT5 IPC timeout / net off). Recomputed ESP H4 signals: last signal 2026-12-02 -> no call was missed.

### 2026-12-13 ATTRIBUTION (NEXT research, read-only; reports/next_improvement_phase/attribution/)
- Production replay (run_nq_off) vs lab ESP H4 ONE-position, 2005-01 .. first max_drawdown reject 2012-09-07: 168 lab trades; agent took 78 (lab sum +8.05 R), skipped 90 (lab sum ~ +21.9 R).
- Skipped by cause (lab R): C2 choppy regime alone 19 / +8.25 R (mean +0.43) = biggest loss; no agent decision with that signal 14 / +5.55; C9 chase alone 6 / +4.44; C1 news alone 16 / +0.66 (neutral); C1+C9 15 / -3.42 (helped); C2+C9 9 / -0.17.
- In-sample only (2005-12, small n, C2 t ~ 1.4) -> NOT a decision. Next: pre-registered OOS check 2013-2026 (replay with latch off, research only) before any production proposal.
- Also: 2026-12-12 MT5 build 6410 update needed UAC (operator approved); ~100 stale updaters stopped; DEMO restarted by operator approval (pid 17488, no connection error). Full regression running.

### 2026-12-13 NEWS SENTIMENT via local Ollama (NEXT research; reports/next_improvement_phase/news_sentiment/)
- Prereg 743fc0fd. Data: free HF gold headlines (Sinha & Khandait, 10,570, 2000-2019, CC-BY-NC-ND research only) in NEXT data/external/gold_news_sinha.
- label.py: qwen2.5:1.5b, temperature 0, batches of 20, resumable labels.csv (~3-4 h). backtest.py: daily score -> next D1 bar open->close, cost $0.25, R / ATR14; D 2000-10 / V 2011-14 / O 2015-19; human-label upper bound, 200 random shuffles, always-long benchmark.
- First 60 labels: the small model marks most negative headlines NEUTRAL (weak classifier). Final verdict pending.
- Attribution OOS (prereg 3202cf0f): segmented 2013-2026 replay running (no latch bypass: the RiskEngine refuses max_drawdown_pct > 15).

### 2026-12-13 PRODUCTION: OLD SIGNAL message + MT5 link backoff (operator approved: "signal miss aithe vadileyali ... messages raavali, ekkuva messages vaddu, anni oke bot lo"; "MT5 auto-update ni niyantrinchadam ... ok")
- Backup backups/2026-12-13_old_signal_mt5_backoff (trader_agent.py, alerts.py, SHA256SUMS).
- TraderAgent.report_old_signals: a strategy signal whose bar closed while the trader was off / disconnected is NOT traded; ONE "OLD SIGNAL (missed while system was off)" message (old-project format) through the same notify -> Telegram bot; dedup in state old_signals_sent; last 24 h; never raises. Called before each new-bar cycle in PAPER and DEMO loops.
- link_backoff: after consecutive MT5 link failures the loop waits 1, 2, 4, 8 min (cap 8 < Doctor 10-min heartbeat); success -> every minute. MT5 has no off switch for forced updates; this stops the relaunch / UAC storm.
- Tests: tests/test_old_signal_backoff.py 7 passed; full regression 230 passed + 1 Windows file-lock flake (test_atomic_store, passed on rerun).
- Restarted cleanly via PAPER_STOP / DEMO_STOP flags (flags removed): PAPER pid 1912 restored open=1, DEMO pid 18404. No ESP signal was missed through Friday close (last signal 2026-12-02).

### 2026-12-13 ATTRIBUTION OOS RESULT (NEXT research)
- 2013-2026 replay (production rules, gate on, quarantine off): no 15 % latch, $10,000 -> $14,664, 1414 cycles.
- Pre-registered verdict: C2 NOT confirmed (56 skipped, mean +0.165 R, t 0.73); C9 n=3 (untestable); control C1+C9 flipped sign (+0.348 R). -> No production change. Discovery 2005-12 finding was noise.
- Post-hoc observation only: the C1/C2/C9 wait layer does not visibly select better ESP trades (skipped groups mean > 0). Candidate for a future pre-registered FORWARD test, not for a change now.

### 2026-12-13 ADX-only (no H4) sweep variant (NEXT research)
- 878 screens, 0 survivors; fewer profitable families than with the H4 bias (Discovery PF>1: 10 / 4 vs 19; all 3 periods: 3 / 1 vs 7). H4 + ADX rule confirmed again. No change.

## 2026-12-13 - News sentiment test (research, NEXT) - REJECTED
- Prereg sha 743fc0fd. 10,570 headlines labelled by local Ollama qwen2.5:1.5b (41 missing -> neutral).
- LLM lag1 next-D1: Validation mean -0.046R (t -1.38), OOS +0.024R (t 0.92). Human labels: OOS +0.001R (t 0.04). Same-day corr 0.02.
- Verdict REJECTED (pre-registered rule: V and O mean > 0 and O t >= 2). No production change. Ollama labelling finished; no further Ollama use scheduled.

### 2026-12-13 PRODUCTION: [PERSONAL SETUP] daily-open +/-10 rule on the DEMO account (operator EXPLICIT)
- Operator rule: broker-day open L; price >= L+10 BUY / <= L-10 SELL, SL = L, 0.01 lot, one trade at a time, same rule again when price is back in the band. Operator choices: daily (broker day) open, DEMO orders 0.01 lot + calls, exit = SL or DAY END close.
- Backtest first (NEXT reports/personal_setup, M1 2004-2026, spread $0.30, worst-case same bar): literal no-TP rule = 2 trades in 22 years (a buy held forever). Day-end close: 6,128 trades, win 34.9 %, +$600 total, maxDD $1,080, 2015-19 -$297, 13/23 losing years. TP10 -$2,303, TP20 -$1,708, daily-open trail +$1,292 (15/23 losing years). NO EDGE - UNPROVEN, observation on DEMO only.
- Code: agents/personal_setup.py (PersonalSetup.step every 5 s, run_personal; late trigger > $5 skipped, spread cap $1, no entry after 22:50 server, day-end close 22:55 server - XAUUSD trades 01:00-22:59 server Mon-Fri; PERSONAL_STOP / EMERGENCY_STOP; MT5 link backoff 1-8 min), execution/demo_broker.py (magic parameter; PERSONAL_MAGIC 770078; ESP account() removes the personal book's realized + floating P/L so the ESP virtual account / limits / 15 % latch never see it; unknown -> connected False = fail closed), xr/alerts.py ([PERSONAL SETUP] opened / closed / error texts, same Telegram bot), main.py personaltrade, settings [personal_setup].
- Backup backups/2026-12-13_personal_setup (SHA256SUMS). Tests tests/test_personal_setup.py 13 passed (+ demo / old-signal 21 passed).
- Read-only check on MT5_Lab: guard OK, day open read from the D1 bar, personal book 0, ESP exclusion 0.
- Deploy: DEMO / PAPER restarted via flags (DEMO pid 7904, PAPER pid 14976 restored open=1); new logon task XAU_AI_PersonalSetup (pid 7960) - weekend: no_entry_window.
- Next: Monday first broker day - watch the first [PERSONAL SETUP] call, its SL and the 22:55 server close; confirm ESP virtual account unchanged by personal P/L.
- Full regression after deploy: 244 passed (logs/regression_personal_setup.log).

### 2026-12-13 [PERSONAL SETUP] update (operator)
- Spread cap REMOVED (operator: "Spread $1 dataithe entry ledu - e rule thiseyandi"); backup *.v1 in backups/2026-12-13_personal_setup; tests 14 passed; personal process restarted (pid 17428).
- Daily net target backtest (operator idea: when the day's net P/L = SL losses recovered + $20, close and stop for the day), NEXT reports/personal_setup/variants_target.py, 2004-2026 M1, day-end close kept:
  day-end only +$600 (maxDD $1,080, 13/23 losing yrs) | target +$20 -$1,611 (maxDD $1,920, 15/23) | +$10 -$1,991 | +$30 -$457. Target cuts the few big trend days that carry the rule -> WORSE. NOT applied; awaiting operator decision.

### 2026-12-13 [PERSONAL SETUP] full audit (operator: "ekkado mistake chesthunnavu, malli correct ga check cheyu")
- Backtest re-written from scratch (NEXT reports/personal_setup/audit.py, per broker day): reproduces exactly 6,128 trades / +$600 (worst-case same-bar order). Best-case same-bar order: 6,022 / +$2,746 (2026 alone +$2,148) -> the M1 same-bar ambiguity matters mostly in 2026 (median M1 range ~$5). True result lies between; 12/13 of 23 years losing either way.
- Data check: 2026-12-11 day open 3678.60 = MT5 live D1 open. Worst day 2026-03-24 verified by hand: price crossed the +/-$10 band 31 times (day range $178) -> 32 trades is real, not a bug. Last-week trade list printed for a chart check.
- Production bug FOUND + fixed: an SL close not yet visible in MT5 history could be overwritten by the next trade (close message + P/L lost). Now the next entry waits for the close record (reports without P/L after ~1 min). Test added; 15 + 14 tests passed. Backup personal_setup.py.v2. Personal process restarted.

### 2026-12-13 [PERSONAL SETUP] re-arm bug (found from the operator's 2026-12-10 chart question)
- BUG (backtest AND bot): after an SL the next trade waited for a later price INSIDE the band; an SL hit already means price touched the day open, so the rule ("malli aa level lo ki vaste") re-arms at once. 2026-12-10 missed the 15:31 sell (+$104.62).
- Fixed in NEXT audit.py (old copy audit_v1_rearm_bug.py): worst-case +$278 (6,232 trades, 12/23 losing years), best-case +$2,942 (2026 +$2,429). Still no robust edge.
- 2026-12-10 (MT5 broker day, open 3816.12): 4 SL hits (3 buys, 1 sell) then sell 15:31 @3797.93 -> day end 3693.31 +$104.62; day net ~ +$63. TradingView FOREX.com day differs (open 3863.99, bad 3050 wick) - the bot uses MT5 prices.
- Late-entry guard: $5 removed 69 fast-move trades worth +$328 -> raised to $20. Bot: armed=True after every reported close. Tests 29 passed; backups *.v3; personal process restarted.
- 2026-12-13 TP re-test with fixed re-arm (NEXT audit_tp.py): TP $10 worst -$3,592 / best -$433; TP $20 -$2,764 / +$522; No TP (running rule) +$278 / +$2,942. Bot unchanged (no TP, day-end close).
- 2026-12-13 Session-wise personal rule (NEXT sessions.py): all 3 sessions No TP -$3,733 (worst) / -$81 (best); best single session NY No TP -$651 / +$851; London and Asia negative. Worse than the broker-day rule -> bot unchanged.
- 2026-12-13 NY session +/-$5 rule (NEXT ny_distance.py): -$4,173 worst / -$813 best, 19/23 losing years; $10 NY: -$651 / +$851. Rejected; bot unchanged.

### 2026-12-14 PRODUCTION: Telegram = trade messages only, V7 style (operator: "ivanni messages vaddu, v7 lo osthunnatu ravali")
- xr/alerts.py: telegram_wanted() - Telegram gets only opened / closed / old_signal / personal_opened / personal_closed + trading-stopping problems (demo_guard_refused / ok, risk_halt / risk_halt_cleared (latch never clears silently), emergency_flatten, CRITICAL personal_error). trader_started / stopped, Doctor, data_fallback etc. -> logs/ALERTS.md only.
- V7-style multi-line texts: "<strategy> (DEMO|PAPER) NEW TRADE - XAUUSD BUY/SELL", Entry / SL / TP / Lot / Exit by, IST time, MT5 chart time; TRADE CLOSED with Reason, Entry -> Exit, P/L, R; [PERSONAL SETUP] with day-end time in IST (DST-safe). trader_agent closed payload now carries entry + stop.
- Backup backups/2026-12-14 -> backups/2026-12-13_telegram_v7_format (SHA256SUMS). Full regression 247 passed. DEMO pid 7056, PAPER pid 3672, PERSONAL pid 20116 restarted (no Telegram noise).
- The 17:05Z data_fallback alert: M1/year=2026 part.parquet was briefly missing during an atomic rewrite; file present and fine now (.prev fallback worked).

### 2026-12-14 All methods x all TFs + pairwise combos, cross-checked (NEXT research, operator request)
- Singles (grand-sweep screen, no re-run): losses concentrate in M1 (0/88 profitable; fvg_retest M1 -395,708 R) / M5 / M15 (costs); H4 39/64 profitable, 17 positive in all 3 periods.
- Grand-sweep gate check: no bug - near-misses failed only Discovery t >= 2.5. On the canonical $10k@1 % ONE-position account: atr_breakout H4 +$9,883 (DD 13.0 %, no latch), macd_cross H4 +$8,328 (DD 14.3 %), donchian D1 +$2,895.
- Combos (51,116, prereg bbf4aa5b): 173 pass; account-level best ESP|force_index H4 +$11,162 (DD 14.3 %), sr_break_retest|ESP H4 +$10,355 (DD 11.5 %). Post-hoc (selection bias) -> proposal: PAPER shadow forward test of these 4, awaiting operator approval. No production change.

### 2026-12-14 PRODUCTION: DEMO switched to the best combo only (operator: "edaithe best undo ade calls ravali, migithavi kadu"; chose sr_break_retest+ESP H4, DEMO orders + calls)
- settings [execution] demo_strategies = ["sr_break_retest H4"], demo_combos = {"sr_break_retest H4" = "ema_stack_pullback H4"} (was ESP H4). DecisionEngine: combo leg built with library DEFAULT params (as in the study); confirm_in_position() = ESP H4 (default params) simulated trade open in the same direction at signal time (same-bar ESP signal counts), fail closed; unconfirmed -> no signal, no OLD SIGNAL.
- Parity vs the combo study, 874 sr_break_retest H4 signals 2023-2026: 99.5 % agreement (4 extra confirms: production accepts ANY open ESP trade, the study only the last-entered one).
- Telegram: only DEMO trade lines (PAPER opened / closed / old_signal -> ALERTS.md). Personal setup OFF ([personal_setup] enabled=false, PERSONAL_STOP flag kept, task XAU_AI_PersonalSetup disabled).
- Production C-checks (C1 news, C2 regime, C7 RR, C9 discipline, C10 risk, C11 if enabled) still apply on top of the combo - the backtest had none of them (documented difference).
- Backup backups/2026-12-14_combo_switch. Tests 253 passed (tests/test_combo_demo.py new). DEMO pid 14688 (guard ok, cycles running, eligible = [sr_break_retest H4 + confirm ESP H4]), PAPER pid 17600.

### 2026-12-14 PRODUCTION: PAPER SHADOW forward test of the 4 post-hoc candidates (operator: "permission granted")
- Candidates ([shadow] in config/settings.toml): ema_stack_pullback|force_index H4, sr_break_retest|ema_stack_pullback H4, atr_breakout H4, macd_cross H4. Start 2026-12-14 00:00 UTC (first market day after the study data).
- agents/shadow_forward.py: exactly the study rules - BacktestAgent.trades (DEFAULT params, grand-sweep costs), combo = confirming strategy in a same-direction position (combos.py), singles = H4+H1 bias with ADX >= 20 (grand_sweep analyze.py), ONE position per candidate, $ = R x $100 (1 % of $10k, fixed; 15 % latch not modelled). No production C-checks (the DEMO has them).
- LOG ONLY: no orders, no Telegram. Hooked into the PAPER loop; recomputed only when a NEW H4 bar closes (~6x a day, ~2-3 s each); never raises into the trader. Output reports/SHADOW_FORWARD.md, data/shadow/forward_trades.csv + forward_summary.json.
- Parity vs the study trade files (2026-01-05 .. 2026-12-01): 87 / 87 trades identical incl. R (ESP|FI 28, SR|ESP 16, ATR 19, MACD 24).
- Tests: tests/test_shadow_forward.py 8 passed; full regression 261 passed (logs/regression_shadow_forward.log). Backup backups/2026-12-14_shadow_forward (SHA256SUMS).
- PAPER restarted via PAPER_STOP (flag removed), restored open=1; first shadow update OK (0 trades so far). DEMO untouched.
- Decision rule: none before >= 30 closed trades per candidate (post-hoc picks from ~53k tests).
- Load reduction (operator: "sadhyam ainantha load thagginchu"): research scheduler PAUSED (`python main.py scheduler resume` restores; Doctor leaves a paused scheduler alone) - research finished, only 4 video jobs left that loop on low RAM, and the 4-hourly analyst report was the main CPU cost; background Edge (no window) and Ollama (no further use) stopped. Trading processes untouched.
