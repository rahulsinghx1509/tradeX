#!/usr/bin/env bash
# Everyday commands for TradeX on the server. Run from anywhere, e.g.:
#   ~/tradex/deploy/tradex.sh status
set -euo pipefail
cd "$(dirname "$0")/.."

dc() { docker compose --env-file .env -f deploy/docker-compose.yml "$@"; }
# Runs a one-off Python script inside the backend image, with the same settings as the collector.
script() { dc run --rm --no-deps collector python "scripts/$1" "${@:2}"; }

case "${1:-help}" in
  # Images are built one at a time so a 1 GB server doesn't run out of memory.
  start)      dc build migrate && dc build dashboard && dc up -d --remove-orphans ;;
  stop)       dc down ;;
  restart)    dc restart "${@:2}" ;;
  status)     dc ps ;;
  logs)       dc logs --tail 100 -f "${@:2}" ;;
  verify)     script verify_provider_capabilities.py && echo "Report: reports/provider_capability_report.md" ;;
  backfill)   script backfill_candles.py "${@:2}" ;;
  study)      script signal_study.py "${@:2}" && echo "Report: reports/signal_study.md" ;;
  variants)   script signal_study.py --variants "${@:2}" && echo "Report: reports/long_variants.md" ;;
  futures-history) script load_futures_history.py "${@:2}" ;;
  chain-fields) script option_chain_snapshot.py --fields "${@:2}" ;;
  oi-study)   script oi_study.py "${@:2}" && echo "Report: reports/oi_study.md" ;;
  hourly-study) script hourly_study.py "${@:2}" && echo "Report: reports/hourly_study.md" ;;
  hourly-final) script hourly_study.py --final "${@:2}" && echo "Report: reports/hourly_final.md" ;;
  vix-study)  script vix_study.py "${@:2}" && echo "Report: reports/vix_study.md" ;;
  screen)     script feature_screen.py "${@:2}" && echo "Report: reports/feature_screen.md" ;;
  vix-filter-final) script feature_screen.py --final "${@:2}" && echo "Report: reports/vix_filter_final.md" ;;
  fo-history) script load_fo_history.py "${@:2}" ;;
  option-metrics) script option_metrics.py "${@:2}" && echo "Report: reports/option_metrics.md" ;;
  option-screen) script option_screen.py "${@:2}" && echo "Report: reports/option_screen.md" ;;
  option-selling) script option_selling.py "${@:2}" && echo "Report: reports/option_selling.md" ;;
  participant-history) script load_participant_history.py "${@:2}" ;;
  participant-screen) script participant_screen.py "${@:2}" && echo "Report: reports/participant_screen.md" ;;
  sources)    script check_data_sources.py "${@:2}" && echo "Report: reports/data_sources.md" ;;
  intraday-probe) script intraday_probe.py "${@:2}" && echo "Report: reports/intraday_probe.md" ;;
  ema-probe)  script ema921_probe.py "${@:2}" && echo "Report: reports/ema921_probe.md" ;;
  ema-load)   script ema921_load.py "${@:2}" ;;
  ema-paper-once) script ema921_paper.py --once "${@:2}" ;;
  stop-paper) dc stop ema-paper && echo "Paper engine stopped until the next start/update. To keep it off, set EMA921_PAPER_OFF=1 in .env" ;;
  ema-backtest) script ema921_backtest.py "${@:2}" && echo "Report: reports/ema921_backtest.md" ;;
  straddle-load) script straddle_load.py "${@:2}" ;;
  straddle-backtest) script straddle_backtest.py "${@:2}" && echo "Report: reports/straddle_backtest.md" ;;
  orb-load)   script orb_load.py "${@:2}" ;;
  stock-load) script stock_load.py "${@:2}" ;;
  day-report) script day_report.py "${@:2}" ;;
  stock-backtest) script stock_backtest.py "${@:2}" && echo "Report: reports/stock_backtest.md" ;;
  orb-et-backtest) script orb_et_backtest.py "${@:2}" && echo "Report: reports/orb_et_backtest.md" ;;
  fut-load) script fut_load.py "${@:2}" ;;
  volume-backtest) script volume_backtest.py "${@:2}" && echo "Report: reports/volume_backtest.md" ;;
  spread-load) script spread_load.py "${@:2}" ;;
  spread-backtest) script spread_backtest.py "${@:2}" && echo "Report: reports/spread_backtest.md" ;;
  risk-sweep) script risk_sweep.py "${@:2}" && echo "Report: reports/risk_sweep.md" ;;
  et-holdout) script et_holdout.py "${@:2}" && echo "Report: reports/et_holdout.md" ;;
  et-retest)  script et_retest.py "${@:2}" && echo "Report: reports/et_retest.md (trades: reports/et_retest_trades.csv)" ;;
  slippage-report) script slippage_report.py "${@:2}" && echo "Report: reports/slippage_report.md" ;;
  dm-load)    script dm_load.py "${@:2}" ;;
  dm-backtest) script dm_backtest.py "${@:2}" && echo "Report: reports/dm_backtest.md (trades: reports/dm_trades.csv)" ;;
  dm-swing)   script dm_swing.py "${@:2}" && echo "Report: reports/dm_swing.md (trades: reports/dm_swing_trades.csv)" ;;
  dm-paper)   script dm_paper.py "${@:2}" ;;
  dm-refine)  script dm_refine.py "${@:2}" && echo "Report: reports/dm_refine.md (trades: reports/dm_refine_trades.csv)" ;;
  top5-backtest) script top5_backtest.py "${@:2}" && echo "Report: reports/top5_backtest.md (picks: reports/top5_picks.csv)" ;;
  top5)       script top5_today.py "${@:2}" ;;
  diagnose)   script diagnose_failures.py "${@:2}" && echo "Report: reports/diagnose_failures.md" ;;
  et-margin)  script et_margin.py "${@:2}" && echo "Report: reports/et_margin.md" ;;
  classic-backtest) script classic_backtest.py "${@:2}" && echo "Report: reports/classic_backtest.md (trades: reports/classic_trades.csv)" ;;
  premium-backtest) script premium_backtest.py "${@:2}" && echo "Report: reports/premium_backtest.md (trades: reports/premium_trades.csv)" ;;
  mr4-load)   script mr4_load.py "${@:2}" ;;
  agent-load) script agent_load.py "${@:2}" ;;
  agent-status) script agent_live.py status ;;
  agent-plan) script agent_live.py plan "${@:2}" ;;
  agent-approve) script agent_live.py approve "${@:2}" ;;
  agent-reject) script agent_live.py reject "${@:2}" ;;
  agent-backtest) script agent_backtest.py "${@:2}" && echo "Report: reports/agent_backtest.md (trades: reports/agent_trades.csv, picks: reports/agent_picks.csv)" ;;
  pause-live) dc stop collector signals ema-paper && echo "Collector and PAPER engines stopped (no Groww logins). Bring them back with: deploy/tradex.sh start" ;;
  mr4-backtest) script mr4_backtest.py "${@:2}" && echo "Report: reports/mr4_backtest.md" ;;
  mr4-nifty)  script mr4_nifty.py "${@:2}" ;;
  probe)      script probe_derivatives_history.py "${@:2}" && echo "Report: reports/derivatives_probe.md" ;;
  final)      script signal_study.py --variants --final "${@:2}" && echo "Report: reports/final_test.md" ;;
  chat-id)    script telegram_chat_id.py ;;
  test-alert) script send_test_alert.py "${@:2}" ;;
  backup)     deploy/backup.sh ;;
  update)     deploy/update.sh --force ;;
  *)
    cat <<'HELP'
Usage: deploy/tradex.sh <command>

  start        build and start everything (safe to run again)
  stop         stop everything (the database is kept)
  restart X    restart one service, e.g. restart collector
  status       show what is running
  logs [X]     follow the logs, e.g. logs collector   (Ctrl+C to leave)
  verify       Milestone 0: check what the Groww API really provides
  backfill     load historical candles
  study        backtest the four core readings (writes reports/signal_study.md)
  variants     compare long-only variants, development years only (reports/long_variants.md)
  futures-history  load daily candles + OI of expired futures since 2020 (safe to re-run)
  chain-fields show which fields Groww sends in an option chain (stores nothing)
  oi-study     returns after each futures OI build-up, development years only (reports/oi_study.md)
  hourly-study hourly entries inside the daily trend, development years only (reports/hourly_study.md)
  hourly-final one-time final test of hourly breakout D on held-back data (reports/hourly_final.md)
  vix-study    India VIX vs NIFTY realised volatility, development years only (reports/vix_study.md)
  screen       one-shot screen of all 26 metrics with history, development years only (reports/feature_screen.md)
  vix-filter-final one-time final test of the VIX-jump volatility warning on held-back data (reports/vix_filter_final.md)
  fo-history   load NSE's free daily F&O files since 2020 (options near the money, all futures; 1-2 hours)
  option-metrics ATM IV, skew, PCR, max pain from the F&O history, with checks (reports/option_metrics.md)
  option-screen one-shot screen of the option metrics, development years only (reports/option_screen.md)
  option-selling protected monthly option selling on real NSE prices, development years only (reports/option_selling.md)
  participant-history load NSE's daily FII/DII/retail positioning file since 2020 (about 30 minutes)
  participant-screen one-shot screen of FII/DII/retail positioning, development years only (reports/participant_screen.md)
  sources      which free NSE/FRED data files download from here, how far back (reports/data_sources.md)
  intraday-probe what Groww gives for 1/5/15-min candles + NSE index member lists (reports/intraday_probe.md)
  ema-probe    9/21 EMA: how far back Groww keeps 1-min spot + expired-option candles (reports/ema921_probe.md)
  ema-load     9/21 EMA: load 1-min NIFTY spot + needed options from Groww, last 2 years (--years 3, --underlying BANKNIFTY); re-runnable
  ema-backtest 9/21 EMA: backtest 5/15/30-min x 3 modes (reports/ema921_backtest.md, ema921_trades.csv)
  straddle-load ST-1.0 straddle: load ATM + wing option 1-minute candles (--years 3 ok; safe to re-run)
  straddle-backtest ST-1.0 09:20 hedged short straddle backtest (reports/straddle_backtest.md, straddle_trades.csv)
  orb-load     ORB-1.0 breakout: load the option legs it needs (--underlying BANKNIFTY, --years 3 ok)
  orb-et-backtest ORB-1.0 breakout + ET-1.0 EMA trend filter on NIFTY and BANKNIFTY, scored on the fixed pass bar
  stock-load   intraday stocks: NIFTY 50 + Next 50 member lists + 5-minute candles from Groww, 3 years (safe to re-run)
  day-report   send the ONE PAPER day report (text + picture, every strategy) to Telegram/email now (--date YYYY-MM-DD)
  fut-load     VF-1.0: load NIFTY near-month futures 1-min candles (volume) from Groww, last 3 years; re-runnable
  volume-backtest VF-1.0: EMA-921 / ORB / ET with and without the futures volume filter, fixed pass bar
  spread-load  SP-1.0 spreads/condor + TP-1.0 pullback: load their NIFTY option legs from Nov 2023 (after fut-load)
  et-holdout   RL-1.0 ONCE: ET ATM sell + 2% trailing stop, no expiry days, on the held-back year (reports/et_holdout.md)
  et-retest    RT-1.0: re-test RL-1.0 (ET ATM sell, 2% trail) Nov 2023 to yesterday + stress grid (after spread-load)
  et-margin    Groww's margin calculator for selling 1 lot of the ATM NIFTY option (no order is placed)
  slippage-report SL-1.0: real bid/ask cost of NIFTY options from the live quotes the signals service reads
  dm-load      DM: Groww daily candles for NIFTY 50 + Next 50 stocks, NIFTYBEES and NIFTY since 2015 (resumable)
  dm-backtest  DM-1.0: daily dip-buy (RSI(2) < 10 above the 200-day average) on NIFTY 50 stocks and NIFTYBEES
  dm-swing     DM-2.0: swing dip-buy on NIFTY 50 stocks (2 x ₹50k, RSI(2) < 5, hold 5-10 days); needs dm-load
  dm-paper     DM-2.0: the live PAPER dip-buy trades so far (the signals service runs them by itself)
  dm-refine    DM-2.1: market-filter refinements of DM-2.0, judged on NIFTY 50 AND Next 50 (after dm-load)
  top5-backtest T5-1.0: how often the 09:20 top-5 NIFTY 50 picks rose, vs a random stock, and after costs (after stock-load)
  top5         T5-1.0: show today's top-5 NIFTY 50 morning picks and how they did (--date YYYY-MM-DD)
  diagnose     Read-only: split every backtest's trades into gross edge, slippage and charges (docs/08)
  premium-backtest PR-1.0: hedged NIFTY iron fly held overnight (A weekend, B weekly VRP) on NSE daily options 2020-now
  classic-backtest CL-1.0: RK's classic list (long call/put, bull/bear spreads, long + hedged short straddle/strangle) on NSE daily options 2020-now
  agent-load       AD-1.0: Groww 1-minute NIFTY options that the adaptive agent's intraday signals could trade (resumable)
  agent-backtest   AD-1.0: adaptive agent walk-forward (re-picks from 4,212 strategies monthly, after costs)
  agent-status     AD-1.1 self-fixing PAPER agent: this month's plan, picks, questions for you, last decisions
  agent-plan       AD-1.1: build this month's plan now (loads data, then asks you to approve it)
  agent-approve N  AD-1.1: answer question N with YES (approve a plan / resume after the kill switch)
  agent-reject N   AD-1.1: answer question N with NO
  risk-sweep   RL-1.0: day/week/per-trade loss limits for ₹1L on ET ATM sell + TP-1.0 (study, reports/risk_sweep.md)
  mr4-load     MR-4: load NIFTY + BANKNIFTY spot, VIX, futures volume and option legs, 3 years (resumable)
  pause-live   stop the collector and PAPER engines (so a long Groww load gets all the logins); start brings them back
  mr4-backtest MR-4 mean reversion backtest + walk-forward, NIFTY + BANKNIFTY (reports/mr4_backtest.md)
  mr4-nifty    MR-4N: NIFTY gap fill, bigger gaps, options vs futures, leave-one-year-out (reports/mr4_nifty.md)
  spread-backtest SP-1.0 credit/debit spreads + range-day iron condor and TP-1.0 trend pullback, fixed pass bar
  stock-backtest IS-1.0: 3 intraday stock setups x long/short, scored on the fixed pass bar (reports/stock_backtest.md)
  ema-paper-once 9/21 EMA: run one PAPER-engine step now (the ema-paper service does this every minute)
  stop-paper   stop the 9/21 EMA PAPER engine (off by default; EMA921_PAPER_OFF=0 in .env turns it on)
  probe        how far back Groww keeps futures/options history and OI (reports/derivatives_probe.md)
  final        one-time final test of variant C on held-back years (reports/final_test.md)
  chat-id      print your Telegram chat ID
  test-alert   send a test alert (Telegram and/or email, whichever is set in .env); --dummy sends 3 DUMMY trade alerts
  backup       back up the database now
  update       pull the latest code from GitHub and restart
HELP
    ;;
esac
