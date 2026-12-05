# TradeX — Claude Start Here

TradeX is a private trading intelligence system for the Indian derivatives market.
It collects market data, validates it, calculates metrics, and applies deterministic,
testable rules to produce **LONG BIAS / SHORT BIAS / NO TRADE**, with Telegram alerts.

Read these before doing any work:

1. `docs/00_MASTER_PROJECT_BRIEF.md` — the owner's original master brief (scope, architecture, schema, rules).
2. `docs/01_DECISIONS_AND_CONTEXT.md` — decisions made in planning discussions **after** the brief. Where it differs from the brief, the decisions file wins.
3. `docs/Futures_Tracking_Sheet.xlsx` — the metric catalog (Metric Dictionary sheet: 103 data metrics, 36 of them intraday (added 2026-10-29); the 14 rule rows were removed 2026-10-28).

## Owner

- Data analyst, strong in SQL, beginner in Python (wants to learn while building).
- Explain architecture and code clearly; prefer simple, maintainable solutions.
- Build in small milestones; run tests; report what works, what is untested, what is blocked.

## Non-negotiable rules

- Never fabricate market data, endpoints, fields or provider permissions. Mark unverified things as `NOT_VERIFIED`.
- Never ask for API keys, passwords or TOTP in chat. Secrets live in `.env` (gitignored) or the environment's secret settings.
- No order placement in Version 1. Automation levels (alerts → one-tap → auto-exit → full auto) each need explicit owner approval.
- No LLM as the trade decision-maker. Signals come from versioned, deterministic, backtested rules.
- Missing values stay missing (never zero). Stale or invalid data ⇒ `NO TRADE`.
- Ask before destructive actions or anything that costs money.

## Current status

- ✅ Repo created; metric catalog merged (PR #1); handoff docs merged (PR #2).
- ✅ Milestone 1: pipeline (providers → data-quality → PostgreSQL → FastAPI → Next.js), Telegram sender,
  market-hours collector. Tested with SAMPLE data only. Groww adapter written from docs, `NOT_VERIFIED`.
- ✅ Hosting chosen: AWS Lightsail Mumbai ($7 / 1 GB to start), everything in Docker Compose (`deploy/`), guide in `docs/05_CLOUD_SERVER_SETUP.md`.
- ✅ Milestone 2 core metrics (EMA, ADX, RSI, ATR, relative strength, D1–D4 readings) on each dashboard card. Not signals.
- ✅ Studies (docs/01 §11–15): no daily or hourly price-direction edge found on the 12 instruments.
- ✅ VJ-1.0 VIX-jump volatility warning passed its one-time final test: dashboard banner + Telegram
  alert, option selling NO TRADE on jump days. The only tested rule; not a buy/sell signal.
- ✅ Every catalog metric mapped to a data source (`docs/07_DATA_SOURCES.md`); free sources need checking from the server (`tradex.sh sources`).
- ✅ NSE's free daily F&O file loads into `fo_daily` (`tradex.sh fo-history` from 2020; collector adds each day from 19:00 IST).
- ✅ Option metrics (ATM IV, skew, PCR, max pain, OI walls) rebuilt from `fo_daily` (`tradex.sh option-metrics`, checked against India VIX).
- ✅ OS-1.0 option screen run: options were usually overpriced (docs/01 §17).
- ✅ FII/DII positioning file loads into `participant_oi` (`tradex.sh participant-history`); screen PS-1.0.
- ✅ PS-1.0 and VS-1.0 run: no edge. No daily rule beat costs (docs/01 §18).
- 🔀 2026-10-28 RK: **rules are out**. No buy/exit rules, rule studies, paper journal or sizing rules.
  Existing study code and VJ-1.0 stay as they are; nothing new is built on them.
- 🔀 2026-10-29 RK: focus moves to **intraday**, all NIFTY 50 + NIFTY Next 50 stocks (docs/01 §19);
  36 intraday data points added to the catalog.
- 🔀 2026-10-29 RK (later): intraday signals are back in scope: data points first, then setups tested on
  past intraday data, PAPER Telegram signals, real alerts only after RK approves (docs/01 §19). Never orders.
- 🔀 2026-11-01 RK: 9/21 EMA crossover on NIFTY weekly options (docs/01 §20). Backtest engine, Groww
  1-minute loader, Flask trade viewer (`/ema/` on the server) and live PAPER engine (`ema-paper` service,
  PAPER Telegram messages) in `backend/app/ema921/`. No real orders.
  First backtest: no edge after costs; 2026-11-01 RK added a 2 x ATR(14) chandelier trailing stop (docs/01 §20).
- 🔀 2026-11-01 RK: next strategy ST-1.0, the 09:20 hedged short straddle on NIFTY (docs/01 §21),
  `backend/app/straddle/`. Result: FAIL (net −₹1.86L over 2 years, PF 0.65); no held-back test.
- 🔀 2026-11-02 RK: backtest ORB-1.0 (opening-range breakout) and ET-1.0 (9/21 EMA + 15m trend
  filter) on NIFTY and BANKNIFTY options, pass bar fixed first (docs/01 §22). `backend/app/orb/`,
  `ema921/trend.py`, `tradex.sh orb-load` / `orb-et-backtest`. Result 2026-11-03: all 12 rows FAIL (best NIFTY ET ATM sell, PF 1.05). Auto-trading on hold.
- 🔀 2026-11-03 RK: EMA-921, ORB-1.0 and ET-1.0 run live as numbered PAPER signals (`backend/app/live/`, trade numbers `YYYYMMDD-NN` since 2026-11-05,
  `signals` service, table `signal_trades`; docs/01 §23). Real alerts only after a strategy passes and RK approves.
- 🔀 2026-11-03 RK: intraday STOCKS (NIFTY 50 + Next 50), docs/01 §24: `stock-load` then `stock-backtest`
  (IS-1.0: ORB / VWAP pullback / gap-and-go, long + short). Result 2026-11-03: all 6 rows FAIL; no scanner built.
- 🔀 2026-11-03 RK: volume in the live analysis (docs/01 §25, VF-1.0): NIFTY near-month futures 1-min volume
  (`tradex.sh fut-load`), RVOL line in every PAPER entry alert (info only), `volume-backtest` of a volume
  entry filter on EMA-921/ORB/ET. Result pending; filter goes live only if it passes and RK approves.
- 🔀 2026-11-05 RK: SP-1.0 spreads (ET credit spreads, range-day iron condor, ORB+volume debit spreads)
  and TP-1.0 trend-pullback option buying with ₹500/₹1k/₹2.5k limits (docs/01 §26), `backend/app/spreads/`,
  `backend/app/pullback/`, `tradex.sh spread-load` / `spread-backtest`. Result 2026-11-05: all 7 judged rows FAIL.
- 🔀 2026-11-05 RL-1.0 (docs/01 §26): ET-1.0 ATM sell, no expiry days, ₹2k 1R trailing stop, ₹3k day loss / ₹6k day lock / ₹6k week loss
  (`backend/app/spreads/risk.py`) **PASSED the one-time held-back-year test** (net +₹11.3k, PF 1.28). Second tested rule after VJ-1.0. PAPER only, pending RK.
- 🔀 2026-11-20 RK: backtest MR-4 mean reversion (gap fill + VWAP/Bollinger confluence fade, ITM ~0.7 delta
  option buy) on NIFTY + BANKNIFTY, 3 years, walk-forward instead of a held-back year (docs/01 §27),
  `backend/app/meanrev/`, `tradex.sh mr4-load` / `mr4-backtest`. Result 2026-11-27: NIFTY FAIL (PF 0.89, net −₹7.6k); BANKNIFTY FAIL (PF 0.67, net −₹31.5k, every year negative).
  MR-4N (`meanrev/nifty.py`, `tradex.sh mr4-nifty`): NIFTY gap fill, bigger gaps, options vs futures, leave-one-year-out. Result pending.
- 🔀 2026-11-28 RK: re-test ET-1.0 / RL-1.0 (RT-1.0, docs/01 §28): Nov 2023 to now by calendar + financial year,
  stop x slippage stress grid, best trades removed (`tradex.sh et-retest`), Groww margin check (`tradex.sh et-margin`). Result 2026-11-28: FAIL (243 trades, PF 1.18, but Nov25-Oct26 -₹1.3k; break-even at 2x slippage; naked ATM sell margin ~₹1.9L, hedged ~₹50k). PAPER only.
- 🔀 2026-11-28 RK: "be a top trader, create a profitable strategy": Theta Harvest TH-1.0 (code PR-1.0, docs/01 §29), hedged NIFTY iron fly held
  overnight, from research (short options earn overnight, lose intraday on NIFTY): A weekend theta, B weekly VRP
  to expiry with VIX > HV20; NSE daily options 2020-now, bar fixed first (`backend/app/premium/`, `tradex.sh premium-backtest`).
  Result 2026-11-28: BOTH FAIL (TH-A net -₹243k PF 0.18, negative even gross; TH-B net -₹56k PF 0.90, gross +₹32k < costs ₹88k, 6 of 7 years down).
- 🔀 2026-11-28 RK: AD-1.0 adaptive agent (docs/01 §30), `backend/app/agent/`: each month re-picks from
  4,212 building-block strategies (12 intraday entries incl. live trend/flat checks and trailing exits,
  overnight/weekend/weekly option structures) on the previous 6 months after costs, trades the unseen month.
  `tradex.sh agent-load` then `agent-backtest`. Result 2026-12-01 (after kill-switch fix PR #76): FAIL, 6 of 7 checks (257 trades, net -₹1.25L, gross -₹50k before ₹75k costs, every year down; self-fix -₹1.29L). Not tuned.
- 🔀 2026-11-30 RK: AD-1.1 self-fixing PAPER agent (docs/01 §30a), `backend/app/agent/live.py` inside the `signals`
  service: monthly plan → asks RK (`tradex.sh agent-approve N`) → live PAPER trades → pauses a failing pick and swaps
  in a reserve; kill switch asks to resume. `agent-status` shows everything. Tables agent_plans / agent_events (0010).
- 🔀 2026-12-01 RK: CL-1.0 classic list (docs/01 §31), `backend/app/classic/`, `tradex.sh classic-backtest`: long call/put and
  bull call / bear put spreads on 20-day breakouts, long straddle/strangle when VIX < HV20, hedged short straddle/strangle
  when VIX > HV20, 3-day hold on NSE daily options 2020-now. Covered call / protective put don't fit ₹1L (not tested). Result 2026-12-01: ALL 8 FAIL (only LC net +₹115k PF 1.23, but DD ₹1.06L and -₹99.9k without best 5; every other row lost).
- 🔎 2026-12-01 RK: why everything fails, DX-1.0 (`docs/08_WHY_STRATEGIES_FAIL.md`, `tradex.sh diagnose`, read-only): most rows have no gross edge;
  friction is 25-135% of capital a year and ~70% of it is the unmeasured slippage assumption (charges correct; STT now 0.15%, not yet in costs.py);
  the pass bar is near-impossible at 1 lot (true PF 1.3 passes ~12%). Next: measure real slippage; stop intraday option rule search; maybe daily cash-stock mean reversion.
- 🔀 2026-12-01 RK chose "both" (docs/01 §33): SL-1.0 live bid/ask quotes in the `signals` service (`backend/app/slippage/`,
  table quote_samples, `tradex.sh slippage-report`) to measure real slippage; DM-1.0 daily dip-buy on NIFTY 50 stocks +
  NIFTYBEES (`backend/app/dipbuy/`, table daily_bars, `tradex.sh dm-load` then `dm-backtest`). DM-1.0 result 2026-12-04: FAIL (DM-S 1,134 trades, gross +₹82k real edge t 4.2,
  but charges ₹116k: net -₹55k, PF 0.79; DM-E only 6 trades). SL-1.0 readings pending (2-3 weeks).
- 🔀 2026-12-04 RK: T5-1.0 top-5 NIFTY 50 morning picks (docs/01 §34), `backend/app/top5/`: 09:21 PAPER
  watchlist inside `signals` (table stock_picks), in the day report; `tradex.sh top5-backtest`, `tradex.sh top5`.
  A ranked watchlist, not a prediction. Result 2026-12-04: BOTH FAIL (picks no better than a random NIFTY 50 stock,
  -0.031%/pick, t -1.05; trading 2,447 picks gross -₹53k, net -₹4.23L, PF 0.62, every year down). Not tuned.
- 🔀 2026-12-04 RK: DM-2.0 swing dip-buy (docs/01 §35): NIFTY 50 stocks, 2 x ₹50k, RSI(2) < 5 above SMA200,
  hold 5-10 days, same bar; `tradex.sh dm-swing` (needs `dm-load`). Result 2026-12-04: FAIL 5 of 7 (~286 trades, net ~+₹63k,
  gross t 3.7, charges 0.34%/trade; fails max DD < ₹20k and every year > 0: 2022 -₹11.6k, 2025 -₹26.2k). First rule profitable after costs. Not tuned.
  RK 2026-12-04: DM-2.0 runs live as PAPER (`backend/app/dipbuy/live.py` in `signals`, table dip_trades, evening plan +
  fills at the next open, in the day report; `tradex.sh dm-paper`, `DIPBUY_OFF=1`). DM-2.1 (A = + NIFTY > SMA200 filter, B = A + 3 x ₹33k)
  must pass on NIFTY 50 AND Next 50 (`dm-load` then `dm-refine`). Result 2026-12-04: A FAIL, B FAIL (all rows profitable, PF 1.27-1.64, but max DD
  ₹24.7k-33.4k > ₹20k; filter cut profit, not DD). DM-2.0 on the unseen Next 50: net +₹1.21L, PF 1.62, every year up, fails only DD. PAPER stays DM-2.0.
- 👉 Also pending: RK runs `tradex.sh intraday-probe` (Groww 1/5/15-min depth, quote fields, NSE member lists),
  then collect the 100 stocks and show live intraday charts.

## Code map

- `backend/app/core/market_time.py` – IST sessions, holidays, complete-candle rules (UTC storage).
- `backend/app/providers/` – adapter interface, `sample.py` (synthetic, `is_sample=TRUE`), `groww.py`.
- `backend/app/services/` – `ingestion.py` (upserts), `data_quality.py`, `freshness.py`, `collector.py`, `nse_bhavcopy.py` (NSE F&O file).
- `backend/app/api/routes/` – read-only GET endpoints only. A test fails if a non-GET route appears.
- `backend/alembic/versions/` – schema migrations. Change models → `alembic revision --autogenerate`.
- `backend/app/straddle/` – ST-1.0 09:20 hedged short straddle: rules in `__init__.py`, engine, loader (reuses ema921 tables), report.
- `backend/app/live/` – multi-strategy PAPER signal engine: numbered entry/exit Telegram messages (`signals` service).
- `backend/app/orb/` – ORB-1.0 opening-range breakout (rules in `__init__.py`), reuses the ema921 engine's fills/costs.
- `backend/app/ema921/` – 9/21 EMA options backtest (`trend.py` = ET-1.0 filter; `store.UNDERLYINGS` = NIFTY/BANKNIFTY lot and strike step): bars/crosses, costs, engine, metrics, 1m store, Groww loader, probe,
  `web.py` + `static/` Flask trade viewer (GET only; `ema` compose service behind Caddy at `/ema/`).
  `paper.py` re-runs the same engine each minute (`as_of`) and records `paper_trades`; never orders.
  `report_card.py` draws the 15:05 day report as a PNG (Pillow) for Telegram.
- `scripts/` – backfill, collector, Telegram helpers, Groww capability check.
- `deploy/` – server Docker Compose (db, migrate, api, collector, dashboard, caddy), `tradex.sh` everyday commands,
  setup, nightly backup and 5-minute auto-update from `main`. Merging to `main` deploys to the server.
- `backend/app/spreads/` – (`retest.py` + `retest_report.py` = RT-1.0 ET re-test) SP-1.0 credit/debit spreads (extra legs via `ema921.engine.EXTRA_LEGS`, paired by
  signal time) and the range-day iron condor (straddle engine with `short_offset`); `report.py` scores SP + TP rows.
- `backend/app/pullback/` – TP-1.0 trend-pullback option buying (futures VWAP, risk limits); loader re-runs until no leg is missing.
- `backend/app/volume/` – VF-1.0: near-month futures 1m loader (`futures.py`), RVOL + entry filter (`rvol.py`); engines take `entry_filter`.
- `backend/app/meanrev/` – MR-4 mean reversion (rules R1-R31 in `__init__.py`): indicators, engine (candidates ->
  index exits -> account), report (rows, walk-forward, R26 verdict), data + loader (recorder passes like TP-1.0); `nifty.py` = MR-4N variants + futures pricing.
- `backend/app/premium/` – PR-1.0 hedged NIFTY iron fly held overnight on fo_daily closes (rules + bar in `__init__.py`, engine, report).
- `backend/app/agent/` – AD-1.0 adaptive agent: rules + blocks in `__init__.py`, `regime.py` (day labels from the day before),
  `intraday.py` (signals, exits, option pricing), `swing.py` (fo_daily), `walkforward.py` (monthly pick + account), report, loader.
- `backend/app/classic/` – CL-1.0 RK's classic option strategies on fo_daily closes (rules + bar in `__init__.py`, engine reuses premium's book/fills, report).
- `backend/app/slippage/` – SL-1.0 live quote sampler (inside `signals`, quotes only) + real-slippage report.
- `backend/app/dipbuy/` – DM-1.0 daily dip-buy (+ DM-2.0 swing W1-W5, `live.py` PAPER; DM-2.1 R1-R5, `scripts/dm_refine.py`) on NIFTY 50 stocks / NIFTYBEES: rules + bar in `__init__.py`, delivery costs, engine, loader, report.
- `backend/app/top5/` – T5-1.0 top-5 NIFTY 50 morning picks: rules + bar in `__init__.py`, engine (daily bars from
  5-minute candles, points, market filter, exits), report, `live.py` (09:21 step inside `signals`).
- `backend/app/stocks/` – intraday stocks (NIFTY 50 + Next 50): 5-minute loader (`tradex.sh stock-load`), IS-1.0 rules (`rules.py`), engine, `stock-backtest`.
- Tests: `cd backend && python -m pytest` (SQLite); set `TEST_DATABASE_URL` to run on PostgreSQL.
