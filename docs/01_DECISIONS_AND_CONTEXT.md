# Decisions and Context (from planning discussions)

This file records what was decided after the master brief was written.
Where it differs from `00_MASTER_PROJECT_BRIEF.md`, **this file wins**.

Last updated: 2026-10-15

---

## 1. Trading profile

| Topic | Decision |
|---|---|
| Style | **Positional** (days to weeks). Intraday is not a focus. |
| Instruments traded | **Options** (buying, preferably debit spreads). Futures later, when capital allows. |
| Capital | ₹50,000 – ₹1,00,000 |
| Risk per trade | Owner initially said 5–10%; agreed guidance is professional practice: **1–3% max loss per trade** (₹1,000–3,000 on ₹1L), target ≥ 2× risk. Make it a configurable setting. |
| Portfolio limits | Max 2 open trades; monthly loss limit ~₹10,000; stop real trading and return to paper if down ~₹25,000. |
| Alerts | **Telegram** |
| Decision needed | Exact **entry and exit** (direction, strike, expiry, entry, stop, target, trailing stop). |

### Why options, not futures (with ₹1L)
- SEBI minimum F&O contract value ≈ ₹15 lakh. No "small lot" futures exist.
- BANKNIFTY lot = **30** (since Jan 2026; NIFTY = 65). Futures margin ≈ ₹1.8–2.2L — more than total capital.
- A sensible BANKNIFTY futures stop (~1.5%) ≈ ₹25,000 risk ⇒ needs ~₹12–13L capital at 2% risk.
- Lot sizes are revised ~every 6 months — always read them from the provider instrument list, never hard-code.

## 2. Instrument pool (12)

| Group | Instruments |
|---|---|
| Indices | NIFTY, BANKNIFTY |
| Banking | HDFCBANK, ICICIBANK, SBIN, AXISBANK |
| IT | INFY, TCS |
| Others | RELIANCE, BHARTIARTL, LT, TATAMOTORS |

Notes:
- 6 of 12 are bank-heavy ⇒ needs a **correlated exposure limit**.
- TATAMOTORS was demerged in late 2025; confirm current F&O symbol from Groww's instrument list.
- BANKNIFTY options have **monthly expiries only**.
- Milestone 1 starts with NIFTY + BANKNIFTY; stocks come in Milestone 2.
- 2026-10-17: the dashboard tracks all 12 (`UNDERLYINGS` in `.env`), with **FINNIFTY in place of TATAMOTORS** until its post-demerger F&O symbol is confirmed. Symbols missing from Groww's instrument list are skipped with a warning.

## 3. Roadmap (agreed order)

```
✅ Repo + metric catalog
👉 Foundation docs
   Milestone 0: verify Groww data (capability matrix)
   Milestone 1: data → PostgreSQL → FastAPI → dashboard (sample data first, clearly labelled)
   Milestone 2: core metrics (incl. options metrics: Greeks, IV vs HV, expected move, strike OI)
   "My Trades" page (read-only positions/orders/P&L from Groww, PAPER vs REAL labels)
   Telegram alerts
   Strategy spec → backtest → paper trade (1–2 months)
   Real options trading, small size
```

Defaults for Milestone 1: NIFTY + BANKNIFTY; daily + 1-hour timeframes; as much history as Groww allows; local/dev first, cloud only after owner approves cost.

## 4. Data sources

- **Primary:** Groww Trade API (paid plan ~₹499/month + tax). Owner is buying it.
- **Free supplements:** NSE daily reports (participant-wise OI / FII-DII, F&O ban list, corporate actions), economic calendar maintained in DB, a free global-data API for crude / USD-INR / US indices / yields (to be chosen).
- NSE sells data only to institutions/vendors; not needed. Paid vendors (TrueData, Global Datafeeds) or other broker APIs are fallbacks.
- No scraping or bypassing access restrictions.

### Groww — what is known (all NOT_VERIFIED until tested on owner's account)
- Quote includes `open_interest`, `previous_open_interest`, `oi_day_change_percentage`, `implied_volatility`, depth.
- Option chain includes Greeks.
- Historical candles: OHLC + volume + OI (FNO). Per-request windows: 1–5 min → 30 days; 10–30 min → 90 days; 1h–1M → 180 days. Older historical endpoint is deprecated — use the backtesting "historical candles" API.
- Portfolio / positions / orders / margin APIs exist.
- Rate limits reported ~10 req/s, 300/min for live data (sources conflict — verify).
- **Biggest open question:** historical data for **expired option contracts** (decides how option strategies are backtested).
- India VIX availability not confirmed.
- IV history not provided ⇒ store ATM IV daily ourselves (IV Rank needs ~1 year).

## 5. Signal & exit concepts agreed

- Starting hypothesis (untested): bullish when price > 50 EMA, 20 EMA > 50 EMA, ADX > 20, RSI 50–70, long buildup, no major event soon ⇒ bull call spread. Mirror for bearish. Otherwise NO TRADE.
- Positional option rules: monthly expiry with ≥15–20 days left; exit before last week; premium stop (30–40%); time stop.
- **Trailing stop-loss**: trail on the underlying (ATR / swing low / EMA), premium stop as backup. Methods to be compared by backtest.
- Paper trading before real money; slippage and full costs included.

## 6. Automation and "trade partner"

- The 24/7 partner is the **TradeX rule engine** (deterministic Python), not an LLM.
- Claude's role: developer and analyst (build, test, review results, improve rules).
- Automation levels, each requiring explicit approval:
  0. Alerts only (start) · 1. One-tap confirm in Telegram · 2. Auto-exit (stops/trailing) · 3. Full auto (only if proven)
- Safety: stop-loss orders resting at broker, kill switch, hard daily/monthly limits, heartbeat alert, full action log.
- Check SEBI retail-algo / Groww requirements (static IP, algo tagging) before Level 1.

## 7. Website

- Private (login), HTTPS, secrets server-side only.
- Pages: Market Overview, Futures/Options Analysis, Options & Context, Signal Explanation, Signal History & Performance, **My Trades** (read-only, PAPER vs REAL).

## 8. Hosting

- Development: Claude Code cloud session or owner's personal laptop.
  - Cloud session needs `groww.in` and `api.groww.in` in allowed domains and Groww credentials as secrets (`GROWW_API_KEY`, `GROWW_API_SECRET`). The Groww key can place orders — owner decides whether to store it in the cloud environment.
- 24/7 running (approved 2026-10-16): **AWS Lightsail Mumbai**, static IP included. Started on the **$7 / 1 GB plan** (~₹785/month incl. GST)
  because the new AWS account was blocked from the $12 / 2 GB plan; move up via snapshot if needed.
  The dashboard is built with webpack (~400 MB) so builds fit next to the running stack, plus 2 GB swap.
  All services, including PostgreSQL and the dashboard, run on that one server with Docker Compose (a managed database
  would cost ~₹1,700/month more). Dashboard is private via Tailscale; public port 80 stays closed.
  The server pulls `main` every 5 minutes, so Claude never needs SSH access. Groww key lives only in the server's `.env`.
  Setup guide: `docs/05_CLOUD_SERVER_SETUP.md`.

## 9. Core metrics (Milestone 2, version M2-1.0, 2026-10-18)

- Computed on the underlying's own VALID, completed daily candles (index value / stock cash price), not on futures.
- EMA 20/50/200, weekly EMA 20, ADX/+DI/−DI 14, RSI 14, ATR 14 (Wilder smoothing), ATR % of price,
  distance from EMA20 in ATRs, and 20-day relative strength vs NIFTY (ratio of 20-day returns; >1 = stronger than NIFTY).
- Warm-up: EMA/ADX/RSI/ATR are hidden (missing) below 250 daily candles, EMA200 below 400, weekly trend below 60 weeks.
- The four direction readings D1–D4 from the strategy spec (§5) are shown as UP / DOWN / NEUTRAL / MISSING.
  They are information only. No LONG/SHORT signal is produced until the rules are backtested.
- Code: `backend/app/services/indicators.py`, `backend/app/services/metrics.py`; served in `/api/market/overview` → `metrics`.

## 10. Data-quality badge rules (2026-10-18)

- The badge answers "can I trust the recent data?". FAIL = the newest candle is invalid or the source failed.
  WARN = a problem in the last 30 days of the batch (`RECENT_DAYS`). Older problems are still logged with counts
  and examples in `data_quality_log`, but give PASS.
- Exact duplicate candles (where two 180-day request windows overlap) are merged and counted, PASS.
  Conflicting duplicates stay FAIL.
- Missing open price is always PASS (counts still logged). Groww sends no 09:15 open for stocks and stock futures:
  the daily candle and the first 1h candle both lack it (checked on the server 2026-10-18). No metric uses the open.

## 11. Backtest of the four readings (2026-10-18)

- Signal study SS-1.0: the readings as specified have no edge. Shorts lost money in both periods,
  and longs were only slightly positive. Shorts are dropped.
- Long-only variants LV-1.0, scored on the development years only. The trailing stop (variant C:
  highest close − 3 ATR, no target, at most 40 days) was the only candidate: 107 trades, +0.23R,
  profit factor 1.45. It was flat in the second half, though, and BHARTIARTL carried most of it.
- RK chose a one-time final test of C on the held-back years. The pass bar was agreed before
  any result was seen: at least 30 trades, expectancy +0.15R or more, profit factor 1.3 or more,
  and no instrument above 50% of total R. If C fails, the rules are not tuned and re-tested on
  the same data.
- **Result (2026-10-18): FAILED.** On validation, from 2025-04-01, C made 52 trades at +0.21R with
  a profit factor of 1.37, but SBIN and AXISBANK made all the profit: together they earned more
  than the total, and the rest lost 0.7R. The instruments that won and lost in development
  swapped places. Price-trend rules on these underlyings stop here.
- Next (RK's choice): study the derivatives data, futures open interest and options. Step 1 is
  `deploy/tradex.sh probe`, which measures how far back Groww keeps that history.

## 12. Open interest study and option-chain collection (2026-10-18)

- The expired monthly futures since 2020 are loaded (`deploy/tradex.sh futures-history`, 80 of 81
  months per underlying). In the OI study OI-1.0 the textbook build-up readings failed: at most a
  faint contrarian effect, about 0.2% over 10 days, whose sign flips between years. Five studies
  now agree that daily data on these 12 instruments has no dependable direction edge.
- RK's choice: collect our own option-chain history. From 15:15 IST each trading day the collector
  stores the full chain of the next 2 expiries for every underlying, exactly as Groww sends it
  (table `option_chain_snapshots`). Field names were checked with `deploy/tradex.sh chain-fields`
  on 2026-10-18: chain `strikes`, `underlying_ltp`; each CE/PE leg `ltp`, `volume`,
  `open_interest`, `trading_symbol`, `greeks` (`delta`, `gamma`, `theta`, `vega`, `rho`, `iv`).
  No bid/ask and no OI-change field. Units (IV in % or decimal, OI in contracts or shares) stay
  `NOT_VERIFIED` until the first stored snapshot is checked. After 6–12 months this supports volatility studies (IV vs
  realised volatility, PCR, OI by strike).

## 13. Hourly chart reading next to the daily history (2026-10-18)

- RK asked for live chart reading together with the history and chose "both together":
  - Each dashboard card shows hourly readings H1 trend, H2 momentum, H3 pullback (version H-1.0)
    from the underlying's completed 1h candles, refreshed after each completed hour. Information
    only, like D1–D4.
  - Study MTF-1.0 (`deploy/tradex.sh hourly-study`, development years only) tests whether timing
    long entries on the hourly chart inside the daily trend beats entering on the daily trend
    alone. Needs hourly history first: `deploy/tradex.sh backfill --timeframes 1h --days-1h 2400`.
- Live option prices and bid/ask at entry are not built; they come after a rule passes its test.
- MTF-1.0 development result (2021-10 to 2025-03): hourly timing adds little. A (daily trend only)
  +0.09R over 1212 trades; only D (hourly breakout) beat A in both halves, +0.14R, PF 1.30, edge
  +0.05R (within noise). B, C, E failed a half. Final test of D (`deploy/tradex.sh hourly-final`),
  bar fixed before any validation result: ≥100 trades, ≥+0.10R, PF ≥1.2, beats A on the same
  period, no instrument >50% of total R. Run once; if it fails, this rule family stops.
- **Final test of D FAILED** (2025-04-01 to 2026-10-16): D 327 trades, −0.07R, PF 0.86; A 482
  trades, −0.03R, PF 0.94. Only the trade count passed; NIFTY −11R, FINNIFTY −9R. Six studies
  now agree: no price-direction edge (daily or hourly) on these 12 instruments. Not re-tuned.

## 14. India VIX study (2026-10-18)

- RK chose to test a volatility edge instead of direction: does India VIX (30-day implied
  volatility of NIFTY options) usually exceed NIFTY's realised volatility over the next 21
  trading days? Study VRP-1.0 (`deploy/tradex.sh vix-study`), development years only, a study
  and not a trade. VIX history is fetched as `NSE-INDIAVIX` (`NOT_VERIFIED` until it loads) and
  stored as an inactive instrument; VIX candles are not spike-checked (real 50% jumps happen).

## 15. One-shot screen of every metric with history (2026-10-18)

- RK asked why metrics were being added one at a time when about 60 were agreed. Sorted the
  catalog: about 22 are rules or controls (stale data, risk limits), not predictors; about 16
  are option-chain metrics with no history yet (collected daily from PR #18); about 14 need a
  source outside Groww (FII/DII, GIFT Nifty, global markets, events), which costs money and
  needs RK's approval; **26 can be tested now**. RK chose "Build full screen".
- Study FS-1.0 (`deploy/tradex.sh screen`): one table per instrument per day with all 26 metrics
  (price, trend, RSI, MACD, ADX, weekly trend, relative strength, correlation, HV, ATR, India
  VIX, basis, carry, OI change, build-up, futures volume, rollover, days to expiry). Targets:
  return over the next 5/10/20 days from D+1's close, and volatility surprise
  (log of next-21-day realised volatility over HV20).
- Scoring: monthly Spearman IC, t across months, Benjamini–Hochberg q < 0.10 over all 104
  tests, same sign in both halves. Metrics built from recent volatility relate to volatility
  surprise by construction (volatility mean-reverts): shown, marked `m`, never survivors.
- At most 3 survivors go forward, combined into one rule whose pass bar is fixed in code before
  a single final test on the held-back data. If none survive, the price/derivatives history on
  these 12 has no usable daily edge, and the next evidence comes from the option chains being
  collected.
- **FS-1.0 result was a scoring bias, not a signal.** RK's first run showed 50 survivors (RSI,
  EMA distance, DI, weekly trend "reversing", t up to −8). The same screen on simulated random
  prices that move together like these 12 gave the same picture (IC about −0.2, t about −9):
  correlating each month's days over time shows false reversal when everything moves together.
  FS-1.1 replaces the scoring before any rule was built on it:
  - per-instrument metrics: instruments ranked against each other on each day (cross-sectional
    IC), each instrument's own average target taken out first (a stock that drifted up all
    period cannot make momentum look predictive), Newey–West t across months;
  - market-wide metrics (India VIX, VIX minus HV20, VIX change, days to expiry): NIFTY, one
    non-overlapping observation per month;
  - pass bar |t| >= 4.0 (cross-section) / 3.0 (market) on top of BH, calibrated on 40 simulated
    random-price worlds so a false survivor appears in about 1 world in 20.
- **FS-1.1 result on the server (2026-10-18):** 1 survivor of 104. No metric predicts price
  direction (VIX vs returns t 1.7; build-up, OI, basis, volume near zero): the seventh study to
  find no daily direction edge on these 12. The survivor: `vix_chg_5d` vs volatility surprise
  (market test, IC +0.41, t 3.3 vs bar 3.0, halves +0.33 / +0.46): after India VIX rises over 5
  days, NIFTY's next month tends to be more volatile than its HV20. A volatility warning, not a
  buy/sell signal; one simulated random market also reached t 3.3, so it is treated as "maybe".
- One-time final test written (`deploy/tradex.sh vix-filter-final`), bar fixed in code before any
  held-back day was looked at: "VIX jumped" = 5-day change above its development 80th
  percentile; held-back NIFTY days need >= 30 jump days, >= 3 separate episodes, next-month
  volatility surprise after jumps above other days by >= 0.10 (log), >= 55% of jump days followed
  by a month above HV20, and a positive month-end rank correlation. If it passes, its only use is
  a NO TRADE filter for option selling. If it fails, it is dropped, not re-tuned.
- **Final test PASSED (2026-10-18), the first rule to pass.** Held back (2025-04-01 to
  2026-09-15, 360 NIFTY days): 64 jump days in 9 episodes; volatility surprise after jumps minus
  other days +0.27 (development +0.12); 58% of jump days followed by a month above HV20
  (development 59%); month-end rank correlation +0.32 over 18 months. Threshold: 5-day VIX rise
  above 7.8%.
- RK chose "Dashboard + Telegram". Rule **VJ-1.0** (`backend/app/services/vix_warning.py`):
  WARNING when India VIX's latest complete close is more than 7.8% above its close 5 trading
  days earlier, which means option selling is NO TRADE. Missing or stale VIX (more than one trading
  day behind) gives NO_DATA, which is also NO TRADE for option selling. The dashboard shows a banner, and the
  collector loads VIX after the close and sends one Telegram alert on the first day of each
  jump. Not a buy/sell signal; no orders. Changing the threshold means a new version and a new
  test.

## 16. Option history from NSE's free F&O file, and the option screen (2026-10-18)

- RK asked for every catalog metric's data. `docs/07_DATA_SOURCES.md` maps them. The server can
  download NSE's archive files (checked with `tradex.sh sources`); NSE's home page answers 403,
  but the archive works. FRED timed out (retry later).
- NSE's daily F&O file is loaded into `fo_daily` from 2020 (`tradex.sh fo-history`, 1,679 days,
  0 failures) and the collector adds each day from 19:00 IST. Kept: every future, and options of
  the nearest 2 expiries plus 2 monthly expiries within ±15% of the price that traded or had OI.
- Option metrics (`tradex.sh option-metrics`) on the nearest monthly expiry with 7+ days left.
  Checks passed on the server: NIFTY ATM IV vs India VIX correlation 0.97 (IV 1.4 points below
  VIX, as expected); OI is in shares in both the old and new file (ratios 0.75–1.18), so OI
  history is comparable across NSE's July 2024 switch.
- Option screen OS-1.0 (`tradex.sh option-screen`): FS-1.1's rules, plus target rv_vs_iv
  (next month's realised volatility vs today's ATM IV). Run on random worlds first: IV-based
  metrics "predicted" both volatility targets on pure noise (|t| 15–30: IV knows today's
  volatility better than HV20, and its measurement noise reverts), so those pairs are marked
  mechanical. Market-wide bar raised from 3.0 to 3.3 (25 market tests here, not 16), giving a
  false survivor in about 1 random world in 20. Bars fixed before the real run.

## 17. Option screen result and FII/DII positioning screen (2026-10-19)

- OS-1.0 on the server (section 3): options were usually overpriced. On every name the next
  month's realised volatility was below ATM IV on 59–74% of development days (median log ratio
  −0.06 to −0.19), but in the worst 5% realised volatility was 1.3–1.7× IV. So any option-selling
  rule must have defined risk. FINNIFTY has only 18 option days.
- RK asked for "whatever it takes" to reach clear enter/exit decisions. Next: a backtest of
  protected monthly option selling on NIFTY (skipping VJ-1.0 warning days), development years
  only, then one final test. Selling changes the strategy spec (TX-POS-1.0 buys debit spreads),
  so it needs RK's approval before any live use.
- PS-1.0: NSE participant-wise OI (FII / DII / Client / Pro long and short contracts) loaded into
  `participant_oi` (`tradex.sh participant-history`, collector adds each day after the F&O
  file). Six market-wide readings (long shares of index futures, options call-vs-put bias),
  tested on NIFTY one day per month with FS-1.1's rules. Bar |t| ≥ 3.3, set on 150 random worlds
  (3.0 let noise through in 8% of worlds, 3.3 in 4%). File column names are NOT_VERIFIED until
  the first server load; a changed header fails the day loudly.
- OS-1.0 survivor: `call_wall_pct` (biggest call-OI strike vs forward) against rv_vs_iv (IC −0.137,
  t −7.5) and vol_surprise (IC −0.114, t −5.6), same sign every year. Possible confound: high-IV
  names have walls further out. VS-1.0 re-scores it after removing ATM IV, IV rank and the last
  20 days' move.
- VS-1.0 (`tradex.sh option-selling`): per underlying and monthly expiry, enter the day after the
  previous monthly expiry, sell a fly (ATM short, 1 SD wings) and a condor (0.5 SD short, 1.5 SD
  wings), all four legs must have traded, hold to expiry, settle on the underlying close.
  Variants A all / B skip VJ-1.0 warning (day before entry) / C B + call wall in top half.
  Costs are estimates (1% index / 3% stock slippage per leg, 0.15% charges, ₹20 per leg).
  Development expiries only; a chosen rule then gets one final test with its bar fixed first.


## 18. Results, and the change of direction: data only (2026-10-19 to 2026-10-28)

- PS-1.0 on the server (1,680 days loaded): no survivors. Best links t 2.2 (Pro futures long
  share → vol_surprise) and 2.0 (Client option bias → vol_surprise), bar 3.3. FII/DII
  positioning is not an entry signal.
- VS-1.0 on the server: no edge worth a final test. Average R per trade after costs: A fly −0.09,
  condor −0.05; B −0.05 / −0.02; C (B + call wall top half) −0.00 / +0.01 (profit factor 1.06).
  Years alternate; FINNIFTY had 79 months skipped (illiquid wings). The held-back period was not
  spent on a break-even rule.
- Summary of all studies: no daily or hourly rule (direction, positioning, option selling) beat
  costs on 2020–2025. Only VJ-1.0 (VIX-jump warning) passed its final test.
- **2026-10-28, RK: rules are out.** No buy/exit rules, rule studies, paper journal or risk/sizing
  rules are built from now on. TradeX focuses on **option data points** (live option chain: OI and
  OI change by strike, PCR, max pain, ATM IV, call/put walls) and **live chart reading** (charts
  that update during the day). Existing study code and the VJ-1.0 banner/alert stay as they are
  (RK chose "keep, stop building"); nothing new is added to them.
- The 14 rule rows were removed from the metric catalog (Risk & Position Sizing, Option Trade
  Management, Portfolio Risk Controls): 67 metrics remain. `docs/06_STRATEGY_SPEC.md` stays as a
  record but is not being built.

## 19. Change of focus: intraday, NIFTY 50 + NIFTY Next 50 (2026-10-29)

- **RK, 2026-10-29:** move to the intraday market, covering every NIFTY 50 and NIFTY Next 50
  stock (100 names), using past data, live chart reading and fundamentals. The tracking list
  gets every intraday data point.
- The catalog now has 36 intraday rows (103 in total) in eight new groups: universe, price levels
  (previous-day levels, gap, opening range, pivots/CPR), trend and momentum (VWAP, 5-min EMA/RSI,
  Supertrend), volume and liquidity (RVOL, delivery %, depth), F&O-stock derivatives (intraday
  OI, PCR, basis), breadth (advance/decline, sectors, VIX), fundamentals (valuation, results,
  corporate actions, pledges) and intraday data quality.
- Constituents are read from NSE's index files, never typed in (they change twice a year).
- Not yet verified: Groww 5-min / 15-min candles (only 1h and 1d are wired), how far back
  intraday history goes, quote depth and circuit fields, and every NSE file named in the new rows.
  These are checked from the server before anything is built on them.
- ~~Still in force from §18 unless RK says otherwise: data only, no buy/exit rules.~~
- **RK, 2026-10-29 (later):** wants morning buy/sell signals for intraday, with a sell notification,
  decided from the data points ("test data one two days ... give me signal to buy or sell in
  morning"). This reopens signals for intraday only. Agreed order: (1) collect the data points;
  (2) test each setup on as much past intraday data as Groww gives, after costs (one or two days
  can't tell an edge from luck); (3) setups that pass go to Telegram marked PAPER for 2-3 weeks;
  (4) real alerts only after RK approves the paper results. Alerts only, never orders (V1 rule).
- First check: `deploy/tradex.sh intraday-probe` (reports/intraday_probe.md): 1/5/15-min candle
  depth and request size, a full day of 5-min bars, quote fields, the two NSE member lists, the
  delivery file, and which members Groww lists and which have futures.
- Server note: 100 stocks polled every 5 minutes is about 200 Groww calls per cycle (quote + 5-min
  candle). That fits Groww's documented 10 calls/second; the 1 GB server's database growth
  (~7,500 5-min candles a day) is small.

## 20. 9/21 EMA crossover on NIFTY options: backtest, then paper (2026-11-01)

- **RK, 2026-11-01:** shared a Google Doc of build prompts ("9/21 EMA Cross Over - Algo Trading"):
  Groww setup, a 9/21 EMA NIFTY options backtester with a Flask trade viewer, and a live/paper
  engine. RK asked for it to be set up inside TradeX.
- Rules and every settled ambiguity: [rules doc](https://claude.ai/artifact/PiDc6FGqdqS6xnc1z6sZq4)
  (fill at the next 1-minute option open, tie is not a cross, roll on expiry day, skip on missing
  data, flat 65 lot, ₹1L capital for drawdown %). Code: `backend/app/ema921/`.
- One clarification made while building: a cross needs the sign of EMA9 − EMA21 to really flip
  from the last non-zero side. "Above, tie, above again" is not a new cross.
- **RK chose (decision card):** backtester + paper trading only. No real orders can be placed;
  any Groww order code needs a separate approval after paper results and a check of SEBI's
  retail-algo rules and Groww's requirements.
- **RK:** test on 2-3 years. Default 2 (`--years 3` if Groww has the history).
- Order of work: (1) `tradex.sh ema-probe` checks Groww's 1-minute depth for spot and expired
  options; (2) `ema-load` fetches only the option contracts a trade could need; (3)
  `ema-backtest` writes the report; then the Flask trade viewer; then the paper engine.
- Trade viewer: Flask (as RK's doc asks), served by waitress as the `ema` service at `http://<server>/ema/`.
  GET only, computes a filter combination on first view and caches it. Chart library: TradingView
  Lightweight Charts 4.2.3 (Apache 2.0), copied into the repo so the page needs no CDN.
- Server probe (2026-11-01): Groww returns 1-minute candles for NIFTY and for expired NIFTY options
  back 3 years, stamped with the start minute (09:15 first), plus an extra 15:30 candle the engine
  ignores. One option day came back twice (fixed: one row per minute is kept). Two probe days could
  not find the ATM strike in Groww's contract list (being checked).
- Paper engine: `ema-paper` service, every minute in market hours. It re-runs the backtest engine
  on today with `as_of` = now, so paper trades follow exactly the backtest rules (a test checks a
  simulated day matches the backtest trade for trade). One Telegram message per signal (all modes),
  marked PAPER, plus an end-of-day trade report (every trade, then totals per mode) as text and as a picture; stale NIFTY data (> 3 minutes) means NO TRADE. Default 5m bars,
  09:30-14:30, all three modes; change with EMA921_PAPER_* in .env, switch off with EMA921_PAPER_OFF=1.
- First backtest (2026-11-01, 2024-11-01 to 2026-10-31, 5,001 trades): all 9 timeframe x mode
  combinations lost after costs (profit factor 0.73-0.93). With zero slippage (charges only), 5m was
  positive (PF 1.06-1.13), 15m about break-even, 30m still negative. 5m breaks even at roughly
  0.35-0.8 point of slippage a side. The third year (Nov 2023 - Oct 2024) is held back, untouched.
- **RK, 2026-11-01:** add a standard trailing stop to the rules. Added: a chandelier stop on NIFTY
  spot, 2 x ATR(14) of the signal bars from the highest high (long) / lowest low (short) since
  entry, never loosened, checked on each closed signal bar. A close beyond it exits at the next
  1-minute option open (TRAIL_STOP); no re-entry until the next cross. Same rule for all three
  modes, on by default in the backtest, viewer and paper engine; `--stop-atr 0` turns it off.
  The multiplier was chosen before seeing results (2 is the middle of the 1.5-3 range commonly used),
  not tuned.
- Not verified (before the probe): Groww's "1minute" interval, 1m candles for expired options, candle stamps being
  start times (the probe checks all three), and every cost rate in `ema921/costs.py`.

## 21. ST-1.0: 09:20 hedged short straddle on NIFTY (2026-11-01)

- **RK, 2026-11-01:** wants strategies that take small profits ("less than 5% is also ok").
  Options offered: 09:20 hedged short straddle, opening-range breakout, cash-and-carry.
  **RK chose (decision card):** the 09:20 hedged short straddle. Backtest only, no orders.
- Why this one: OS-1.0 found NIFTY options usually overpriced (realised below implied on 59-74%
  of days). Caution recorded: VS-1.0 (monthly protected selling, held to expiry) was about
  break-even, so the odds are not high.
- Rules fixed before any result (full text in `backend/app/straddle/__init__.py`): skip VIX-jump
  days (VJ-1.0) and days without the previous VIX close; nearest weekly expiry, roll on expiry
  day; ATM from NIFTY's 09:19 close; sell ATM CE + PE, buy CE +500 and PE -500 at the 09:20
  one-minute open; 30% stop on each sold leg, on the 1-minute high, filled at the stop or the
  gap open; everything else closed at the 15:15 open; 65 a leg; slippage 0.5% + 0.5 point a
  side plus the full cost stack.
- Pass bar (default slippage, 2 development years): net > 0, profit factor >= 1.10, each year
  net > 0. Only then one check on the held-back year (Nov 2023 - Oct 2024): net > 0 and
  profit factor >= 1.05. Nothing re-tuned on the same data.
- Commands: `tradex.sh straddle-load` (four legs a day, reuses the EMA spot and expiry data),
  then `tradex.sh straddle-backtest`.
- **Result (RK's server run, 2026-11-01, 2024-11-01 to 2026-10-31, default slippage): FAIL.**
  379 days traded, 48% winning days, gross +₹83k, friction ₹2.70L (about ₹710 a day: 8 orders,
  slippage on 4 legs), net −₹1.86L, profit factor 0.65; year 1 −₹1.15L, year 2 −₹72k. 47% of sold
  legs hit their stop; both legs stopped on 54 days. Skipped: 89 VIX-jump days, 19 without the
  previous VIX close, 18 without NIFTY data. Charges alone (about ₹230 a day) would roughly cancel
  the gross edge, so even perfect fills would be about break-even. Per the rules: no held-back
  test, no re-tuning. NIFTY option selling joins the families with no edge after costs.


## 22. ORB-1.0 and ET-1.0 on NIFTY and BANKNIFTY options (2026-11-02)

- **RK, 2026-11-02:** asked for strategies with a better profit factor than 9/21 EMA. Ranked
  comparison: https://claude.ai/artifact/JsR8tZYtiodBDb4umWbzGd (the lever is fewer trades and
  catching trend days, since friction of ₹220-350 a trade ate the EMA edge). **RK chose (decision
  card): backtest both** the opening-range breakout and the 9/21 EMA with a trend-day filter.
  **RK, same day:** do the same testing on BANKNIFTY.
- Rules fixed before any result (full text in `backend/app/orb/__init__.py` and
  `backend/app/ema921/trend.py`):
  - ORB-1.0: range = 1m high/low 09:15-09:29; first 5m close beyond it, 09:35-13:00; one trade a
    day; stop = a 5m close back beyond the other side (RANGE_STOP); square-off 15:00.
  - ET-1.0: 5m 9/21 cross, entries 09:30-14:00 only if the last closed 15m bar's EMA9/21 agrees
    and the close is on the same side of the day's 09:15 open (stands in for VWAP: an index has no
    volume). Opposite crosses always exit. No trailing stop.
  - Both: same three modes, fills, slippage (0.5% + 0.5 pt) and cost stack as 9/21 EMA.
- BANKNIFTY: lot 30, strikes every 100 (NOT_VERIFIED for all past dates), monthly expiries only;
  spot symbol NSE-BANKNIFTY. Groww's 1-minute depth for expired BANKNIFTY options is
  NOT_VERIFIED: the load reports empty contract-days.
- Pass bar (per underlying, strategy and mode, 2 development years, default slippage): net > 0,
  profit factor >= 1.10, each year net > 0, max drawdown < 50% of ₹1L. 12 rows are scored, so only
  the single best passing row gets one run on the held-back year (Nov 2023 - Oct 2024): net > 0,
  profit factor >= 1.05. Nothing is re-tuned.
- Commands: `ema-load --underlying BANKNIFTY` (EMA legs), `orb-load` and
  `orb-load --underlying BANKNIFTY` (ORB legs), then `orb-et-backtest`
  (reports/orb_et_backtest.md, orb_et_trades.csv). Backtest only; nothing here is wired into the
  paper engine or places orders.
- Result (RK's server run, 2026-11-03; Nov 2024 - Oct 2026, default slippage, 4,110 trades):
  **all 12 rows FAIL**, so no held-back-year run and no re-tune.
  - NIFTY ORB: net -₹1.69L to -₹3.13L, PF 0.75-0.78, max DD 174-309%.
  - NIFTY ET: gross positive in all modes (+₹30k to +₹66k) but net: ATM sell +₹8.6k (PF 1.05;
    year 1 +₹23.8k, year 2 -₹15.2k), ATM buy -₹19.6k (0.91), Deep ITM buy -₹11.1k (0.96).
  - BANKNIFTY ORB: net -₹2.17L to -₹4.33L, PF 0.64-0.75. BANKNIFTY ET: net -₹0.89L to -₹1.47L,
    PF 0.52-0.61. Both lose even before costs.
  - 2026-11-03 RK: auto algo trading plan put ON HOLD (no strategy has passed).

## 23. Three strategies live as numbered PAPER signals (2026-11-03)

- **RK, 2026-11-03:** run several strategies live on the server, not one, with Telegram alerts
  giving a trade number, the strategy name and everything needed to execute, and later an exit
  message by the same trade number.
- Only four strategies exist and none has passed a backtest (9/21 EMA and ST-1.0 failed; ORB-1.0
  and ET-1.0 are waiting for RK's server run), so the three are EMA-921, ORB-1.0 and ET-1.0.
- **RK chose (decision card): PAPER now, real after pass.** Messages stay marked PAPER. A strategy
  switches to real alerts only after it passes its backtest and RK approves. Never orders.
- Built: `backend/app/live/` + `signals` compose service (`scripts/signals_paper.py`). Each
  strategy re-runs its own backtest engine every minute (`as_of`), NIFTY weekly options, one mode
  for all (ATM buy, 1 lot of 65; `SIGNALS_MODE` in .env). Table `signal_trades`; column `trade_no` is the
  trade number (see the 2026-11-05 note below). Entry message: trade #, strategy, contract,
  quantity, 1-minute open price and price after slippage, premium, exit plan (ORB: the range
  level; EMA-921: starting trailing-stop level). Exit message: same #, reason, prices, P&L.
  15:05 day report by trade number. Stale NIFTY data (> 3 min) = NO TRADE.
- The older `ema-paper` service (all three modes of 9/21 EMA) is OFF by default since 2026-11-03
  (RK: "I don't need 3 or 4 alerts"): one alert per signal, from the signals service only.
  EMA921_PAPER_OFF=0 in .env turns it back on.

- 2026-11-03 RK: ONE day report for every trade of the day, whatever the strategy, and the
  picture shows the strategy next to each trade number ("Trade #20261105-01 · ORB-1.0"). The signals
  service sends it at 15:05 as text + picture (`app/live/report_card.py`); it also lists the 9/21
  EMA paper engine's 3-mode legs. Later the same day RK: the headline total must add up EVERY
  alerted trade (numbered trades + those legs), so it does.
  The ema-paper service no longer sends its own report (`--own-report` turns it back on).
- 2026-11-05 RK: trade numbers are date-based, `YYYYMMDD-NN` ("Trade #20261105-01"): the IST
  trading day, then that day's count from 01 across ALL strategies. Used in entry/exit alerts and
  the day report (text + picture). Migration 0009 numbered past trades the same way (per day, in
  the order they were recorded).
- 2026-11-06 RK: alerts arrived late. Cause: the fill is the 1-minute OPEN of the signal minute,
  but the engine waited for that option candle to CLOSE (+1 min), looked only once a minute at
  :05 (a candle Groww published a few seconds late cost another minute). Fix: the open is used
  as soon as the candle has started (same price, so live = backtest still holds); a missing
  just-closed NIFTY candle is looked for again up to 4 times, 4 s apart; on 5-minute closes the
  service looks at :05, :20 and :35; the log says how many seconds each alert took.

## 24. Intraday stocks: NIFTY 50 + NIFTY Next 50 (2026-11-03)

- After every NIFTY/BANKNIFTY option strategy failed (§20-§22), RK chose intraday **stocks**:
  all NIFTY 50 + NIFTY Next 50 members. Backtest setups first, then a live server scan every
  5 minutes with numbered PAPER Telegram alerts (entry, quantity, stop-loss, target, exit).
  PAPER until a setup passes and RK approves. Never orders. Claude does not watch charts
  live: the server's fixed rules do.
- Data: `tradex.sh stock-load` downloads NSE's two member lists (table `stock_members`), then
  5-minute candles per stock and NIFTY from Groww (`stock_candles`, fetch log `stock_fetches`)
  in 30-day windows, newest first, up to 3 years. Groww's depth for 5-minute stock candles is
  NOT_VERIFIED until it runs. Today's members only, so older history has survivorship bias.
- Setups, sizing, costs and pass bar: IS-1.0, `backend/app/stocks/rules.py` (fixed before any
  result).
  Three setups x LONG/SHORT = 6 rows: ORB (09:15-09:29 range breakout + VWAP side + RVOL >= 1.5),
  VWP (VWAP trend pullback, day change >= 1%, RS vs NIFTY >= 0.5%), GAP (1-4% gap, RVOL >= 2,
  break of the 09:15 bar). Market filter (NIFTY vs its open) and relative strength on all.
  Stop 0.25-1.5% of price, target 2R, square-off 15:15, risk ₹1,000/trade, at most 2 open.
  Slippage 0.05% a side + full equity intraday charges.
- Pass bar: >= 100 trades, net > 0, PF >= 1.10, both halves of the development period > 0,
  max DD < 25% of ₹1L. The oldest third of loaded days is held back; only the best passing row
  gets one run on it (`stock-backtest --holdout ROW`, refused a second time): net > 0, PF >= 1.05.
- Commands: `stock-load`, then `stock-backtest` (reports/stock_backtest.md, stock_trades.csv).
- Result (RK's server run 2026-11-03; 100 stocks, 5-minute data from 2023-11-03, development
  = newest two thirds): **all 6 rows FAIL**, so no held-back run and no re-tune.
  ORB-LONG 429 trades, gross +₹31.5k, costs ₹74.3k, net -₹42.7k (PF 0.76); ORB-SHORT net -₹67.7k
  (0.64); VWP-LONG 1,023 trades gross +₹1.9k, net -₹3.13L (0.58); VWP-SHORT net -₹3.08L (0.60);
  GAP-LONG 67 trades net -₹3.9k (0.87); GAP-SHORT 44 trades net +₹191 (PF 1.01).
  Same pattern as the option strategies: any edge before costs (best ORB-LONG ≈ ₹73/trade) is
  smaller than costs (≈ ₹175/trade). The live stock scanner was not built.

## 25. VF-1.0: NIFTY futures volume, live and as a tested filter (2026-11-03)

- RK: "can we add volume in our analysis live", then chose **both**: show volume in the live
  alerts as information, and backtest a volume entry filter before anything changes live.
- The NIFTY index has no volume, so NIFTY **near-month futures** 1-minute volume is used (one
  continuous series, `NSE-NIFTY-FUT-NEAR` in minute_candles; near month = earliest monthly
  futures expiry on or after the day). Rules in `backend/app/volume/__init__.py`, fixed before
  any result: RVOL = 5-minute bar volume / the same time-of-day bar's average over the previous
  20 days (intraday volume is U-shaped, so same-slot comparison); missing volume = no RVOL.
- Live (PAPER, `signals` service): every entry alert adds a line such as "Volume (NIFTY fut,
  10:25 bar): 1.42x its 20-day average for that time". Information only: no trade is filtered.
- Test: EMA-921, ORB-1.0, ET-1.0 x 3 modes, entries only when the signal bar's RVOL >= 1.0 or
  >= 1.5 (18 filtered rows, plus the 9 unfiltered for comparison). Same pass bar as §22 on the
  2 development years; filtered rows are not judged if under 80% of bars have volume. Best
  passing row only: one held-back-year run (`volume-backtest --holdout ROW`, refused twice).
- Commands: `fut-load` (Groww 1-minute futures, last 3 years; whether expired futures are
  served at 1 minute is NOT_VERIFIED), then `volume-backtest` (reports/volume_backtest.md).
- The live filter is switched on only if a row passes and RK approves. Result: pending.

## 26. SP-1.0 option spreads and TP-1.0 trend-pullback buying (2026-11-05)

- **RK, 2026-11-05:** gave a list of option strategies (long call/put, bull/bear debit spreads,
  iron condor, bull put / bear call credit spreads, short strangle) and asked which 2-3 to apply
  next. Coordinator recommended (from our own results: buying lost most, ATM selling came closest,
  ~₹300/trade costs killed every edge): (1) credit spreads in the ET-1.0 direction, (2) an intraday
  iron condor on range days only, (3) debit spreads on strong breakouts. Skip naked long options
  (worst in our tests) and the short strangle (unlimited risk, margin far above ₹1L).
  **RK: "go ahead"** (backtest + PAPER only, no real orders).
- Same day RK shared a ChatGPT plan for a ₹1L account and said "go for it": add its NIFTY
  trend-pullback option buy (9/21 EMA + VWAP + 15-minute opening range, ATM or 1-ITM, 1.5R target,
  30-minute stall exit, no 12:00-13:30 or after 14:45, no expiry days) with its risk limits:
  ₹500 a trade, ₹1,000 a day, ₹2,500 a week, at most 2 trades a day.
- Rules fixed before any result: `backend/app/spreads/__init__.py` (SP-1.0: CS-100/150 credit
  spreads on ET-1.0 signals, IC range-day condor ±150 with 200-point wings and 1.5x stops per side,
  DS-100/150 debit spreads on ORB-1.0 + RVOL >= 1.5) and `backend/app/pullback/__init__.py`
  (TP-1.0; VWAP from NIFTY near-month futures because the index has no volume; the ₹500 risk check
  uses an assumed delta of 0.5 / 0.6, NOT_VERIFIED).
- Pass bar on the 2 development years at default slippage (every leg pays slippage and costs):
  >= 50 trades, net > 0, PF >= 1.10, each year net > 0, max DD < 50% of ₹1L. 7 judged rows
  (CS-100, CS-150, IC range days, DS-100 VF, DS-150 VF, TP ATM buy limits, TP 1-ITM buy limits);
  the other rows are comparisons. Every row is also shown without trades taken on weekly expiry
  days (information only). Only the single best passing row gets ONE held-back-year run
  (Nov 2023 - Oct 2024, `spread-backtest --holdout ROW`, refused a second time): net > 0, PF >= 1.05.
- Commands: `fut-load` (if not done), `spread-load`, then `spread-backtest`
  (reports/spread_backtest.md, spread_trades.csv). Backtest only; nothing is wired into the
  live PAPER engine until a row passes and RK approves.
- Result (RK's server run 2026-11-05; Nov 2024 - Oct 2026, default slippage): **all 7 judged rows
  FAIL**, so no held-back-year run and no re-tune.
  - CS-150: 223 trades, gross +₹26.9k, costs ₹90.5k, net -₹63.6k (PF 0.46); CS-100 net -₹75.5k (0.30).
    Same signals single-leg (ET ATM sell): gross +₹63.7k, net +₹13.1k (PF 1.07); without expiry-day
    trades +₹24.0k (PF 1.20), seen after the fact, not tested.
  - IC range days: 164 trades, gross +₹5.0k, costs ₹1.03L, net -₹97.6k (PF 0.10). Every day:
    net -₹3.16L. Range filter skipped 237 wide-open days, 68 VIX days.
  - DS-100 VF / DS-150 VF: gross -₹20k / -₹26k, net -₹88k / -₹93k (PF 0.24 / 0.36).
  - TP-1.0 with limits: ATM 263 trades, gross -₹533, net -₹54.0k (PF 0.50); 1-ITM 194 trades,
    net -₹47.6k (0.43). 2,573 signals skipped as RISK_TOO_BIG (₹500 on 65 units ≈ 15-point stop).
    Without limits: 667 trades, gross -₹44.8k, net -₹1.88L (0.59).
  - Lesson: hedge legs double the friction (≈ ₹400 a spread, ≈ ₹625 a condor) while the gross
    edge stays small; trend-pullback buying loses even before costs.
- **RK, 2026-11-05 (later):** the ₹500 / ₹2,500 limits were ChatGPT's, not his; research which
  limits fit ₹1L, then "limit of loss as well as profit too as per standard market". RL-1.0 study
  (`backend/app/spreads/risk.py`, `tradex.sh risk-sweep`), levels fixed before the run:
  none; the plan (₹500 stop, 1.5R, ₹1k day, ₹2.5k week); 1% (₹1k stop, target 1.5R or 2R, ₹2k day
  loss, ₹4k day profit lock, ₹5k week loss); 2% (₹2k stop, 1.5R or 2R, ₹3k day, ₹6k lock, ₹6k week).
  Then RK: "make it trailing, if it's good": two trailing levels added before any run (1% / 2%:
  stop 1R behind the best premium so far, breakeven at +1R, no target; same day/week limits).
  ET ATM sell gets a premium stop/target; TP-1.0 its R target and risk cap. Study only: no PASS
  verdicts, held-back year unused.
- RL-1.0 result (RK's run 2026-11-05, 2 development years):
  - TP-1.0: every level loses (PF 0.43-0.69, -₹47k to -₹2.0L); trailing a little better than fixed
    targets. Most exits are STOP or INVALID: the entry is the problem, not the exits.
  - ET ATM sell, all days: none ₹13.1k (1.07); 2% trail ₹198 (1.00); 2% 1:1.5 / 1:2 -₹10.3k (0.94);
    1% trail -₹33.3k (0.69). Without expiry-day trades: none +₹24.0k (1.20, years +₹29.4k / -₹5.4k);
    **2% trail +₹11.9k (PF 1.12, years +₹8.7k / +₹3.2k, max DD 12.7%, worst week -₹5.7k)**;
    2% 1:2 +₹10.0k (1.09); 2% 1:1.5 +₹6.8k (1.06); 1% trail -₹7.6k (0.90); 1% 1:2 -₹21.3k (0.79);
    plan ₹500 -₹30.1k (0.52). Stops of ₹500-1,000 (8-15 premium points) are inside normal noise.
  - The best combination was picked from 24 on the same data, so it is fixed as ONE held-back-year
    test (`tradex.sh et-holdout`, rule in `backend/app/spreads/risk.py`: ET ATM sell, no expiry
    days, 2% trail, ₹3k day loss / ₹6k day lock / ₹6k week loss; bar net > 0 and PF >= 1.05).
    Selling an ATM option unhedged likely needs more than ₹1L margin (NOT_VERIFIED).
- **RL-1.0 held-back-year result (RK's run 2026-11-05, Nov 2023 - Oct 2024, run once): PASS.**
  79 trades, net +₹11,311, PF 1.28, max DD 11.3%, worst trade -₹2,210, worst day -₹2,296, worst
  week -₹2,854; day/week limits skipped 0 entries. Exits: opposite cross 38, square-off 16, stop
  15, trail stop 10. Same trades with no stop and no limits: net -₹1,553 (PF 0.97), so the 2%
  trailing stop, not the expiry-day filter, made the difference on unseen data.
  - Across 3 years (2 development + held-back) the rule is positive in each year:
    +₹8.7k, +₹3.2k, +₹11.3k. Still a small sample (about 80 trades a year, a few hundred ₹ a
    trade), so it is evidence, not proof.
  - Not yet checked: margin for an unhedged ATM sell on ₹1L (NOT_VERIFIED, likely more than ₹1L);
    live fills vs the assumed 0.5% + 0.5 pt slippage. Next step (needs RK's approval): run it as a
    PAPER signal next to EMA-921 / ORB-1.0 / ET-1.0. No real orders.

## 27. MR-4 mean reversion on NIFTY + BANKNIFTY options (2026-11-20)

- **RK, 2026-11-20:** after the coordinator posted the MR-4 rule list (R1-R26: day filter, daily
  RSI(2) + SMA(200) bias, Setup A gap fill on 5-minute bars, Setup B VWAP-band + Bollinger
  confluence fade with a hammer/star reversal on 15-minute bars, ITM ~0.7-delta option buy,
  2 trades a day, ₹3k day / ₹6k week loss limits) and its NIFTY + BANKNIFTY version (wider
  BANKNIFTY thresholds, R27-R31 for running both): **"ok then lets backtest MR-4 strategy on 3 yr data"**.
  Backtest only, no orders.
- Rules fixed before any result: `backend/app/meanrev/__init__.py`. Choices the posted words left
  open, settled there: VWAP = spot typical price weighted by near-month FUTURES volume (the index
  has no volume); half size and the 50/50 exits are fractions of 1 lot; Setup A enters only at
  09:20 and its stop (09:15-09:29 extreme) is checked from 09:30; the 90-minute exit is Setup B
  only; the stretch may be on the hammer or the bar before it (any bar of a star); delta from the
  ATM option's implied volatility (India VIX if no ATM price); R29 for BANKNIFTY Setup B only;
  "election result" = the Lok Sabha result day. Event days in `app/data/mr4_event_days.csv`
  (dates before 2026 NOT_VERIFIED).
- Three years Nov 2023 - Oct 2026, scored per year. The Nov 2023 - Oct 2024 held-back year is
  already used (RL-1.0), so the out-of-sample check is an anchored walk-forward: a 3 x 3 grid of
  0.75 / 1 / 1.25 x the gap band (R10) and trend-day block (R6); pick on year 1, test year 2;
  pick on years 1-2, test year 3; holds = years 2+3 out of sample net > 0 and PF >= 1.10.
  The verdict row uses the posted values. Pass (R26, per index): PF >= 1.10, max DD < 20% of ₹1L,
  >= 60 trades, every year net > 0, walk-forward holds.
- Rows: per index full / Setup A only / Setup B only / BANKNIFTY + R29 / no-bias days at full size;
  combined account with and without R29, split by index (R31).
- Commands: `tradex.sh mr4-load` (NIFTY + BANKNIFTY spot, India VIX 1m, BANKNIFTY near-month
  futures stored as NSE-BANKNIFTY-FUT-NEAR, option legs; resumable), then `tradex.sh mr4-backtest`
  (reports/mr4_backtest.md, mr4_trades.csv). Needs the daily candles from `backfill` for SMA(200).
- 2026-11-20 first `mr4-load` stopped at once: "Groww login failed (GrowwAPIRateLimitException)",
  right after `tradex.sh update` restarted the collector, `signals` and `ema-paper`, which all log in
  to Groww too. `mr4-load` now waits and retries the login (1, 2, 5, 10, 15 min), and
  `tradex.sh pause-live` stops those three services during a long load (`tradex.sh start` brings
  them back). Run it after 15:30 IST so no PAPER signals are missed.
- Same day, even after `pause-live`, every `mr4-load` login try for 30 minutes got "rate limit
  exceeded": the services had been retrying their own logins every minute (the 2026-11-18
  cooldown patch was never merged). Fix in `providers/groww.py`: every TradeX process now shares
  one login (token kept in `reports/.groww_session.json`, mode 600, until the 06:00 IST reset)
  and one cooldown after a refused login (2, 5, 10, 15, 30 min), so the server makes about one
  login a day instead of one per process per minute.
- 2026-11-27 first full run: NIFTY data complete, but BANKNIFTY had no option candles for 12 of
  100 entries (Groww has no candles for some old BANKNIFTY strikes), so the 5% check failed and,
  through a bug, also hid the NIFTY verdict. Fixes: each index is judged on its own data; and a
  leg with no stored candles is priced at the nearest strike (up to 2 steps, deeper ITM first)
  that has real ones (`engine.strike_shifts`, counted in the report, `strike_shift` in the CSV).
  `mr4-load` fetches those neighbours only after the ~0.7 delta legs are done.
- Result 2026-11-27, NIFTY (data complete): **FAIL**. Full A+B: 91 trades, win 39.6%, gross
  +₹8,391, costs + slippage ₹16,009, net -₹7,618, PF 0.89, max DD 20.04%; years -₹16,004 (42),
  +₹773 (27), +₹7,613 (22). Fails PF >= 1.10, max DD < 20%, every year > 0. Setup A (gap fill)
  is 86 of the 91 trades (PF 0.90); Setup B fired 5 times in 3 years (PF 0.33). No-bias days at
  full size: PF 1.02, DD 33%. As with earlier strategies, a small gross edge (~₹92/trade) is
  less than the costs (~₹176/trade).
- Result 2026-11-27, BANKNIFTY (re-run after the strike fix, data check passed): **FAIL**. 99 trades,
  win 40.4%, gross -₹6,484 (negative even before costs), costs + slippage ₹24,977, net -₹31,461,
  PF 0.67, max DD 38.03%; years -₹1,289 (37), -₹9,871 (33), -₹20,301 (29), getting worse each year.
  MR-4 as posted fails on both indices; BANKNIFTY is dropped. Only the NIFTY follow-up (MR-4N) goes on.
- 2026-11-27 RK: "I need you test for nifty only". MR-4N (`meanrev/nifty.py`, rules N1-N4,
  fixed before any result): NIFTY Setup A only; gap variants 0.3-0.8% (posted), 0.5-2%, 0.75-2%,
  >= 0.5 x ATR(14) (max 2%); each on the 0.7-delta option AND on NIFTY near-month futures (1 pt
  slippage a side, futures cost stack, both NOT_VERIFIED; one lot needs more margin than ₹1L).
  Out of sample: each year tested with the variant picked (best PF, >= 20 trades) on the other
  two years; the joined test years face the R26 bar. Commands: `tradex.sh mr4-load` (fetches the
  new option legs), then `tradex.sh mr4-nifty` (reports/mr4_nifty.md). Result pending.

## 28. RT-1.0: re-test of the ET-1.0 option sell (RL-1.0) (2026-11-28)

- **RK, 2026-11-28:** "test ET-1.0 again". Read as: re-run the RL-1.0 rule (ET-1.0 ATM sell, no
  expiry days, ₹2,000 1R trailing stop, ₹3k day loss / ₹6k day lock / ₹6k week loss) on every
  stored day from Nov 2023 to yesterday, on current code and data, by calendar year and by
  financial year, with robustness checks instead of tuning.
- **A re-check, not a new out-of-sample test.** Nov 2023 - Oct 2024 was the held-back year (used
  2026-11-05) and Nov 2024 - Oct 2026 chose the rule. Only days from 2026-11-05 are new (a few weeks).
- Fixed before the run (`backend/app/spreads/retest.py`): bar PF >= 1.10, max DD < 20% of ₹1L,
  every complete Nov - Oct year net > 0 (calendar / financial part-years shown, not judged).
  Stress grid, robustness only, no row replaces the rule: trailing stop ₹1,500 / ₹2,000 / ₹2,500
  x slippage 1x (0.5% + 0.5 pt a side, the engine default) / 2x / 3x; the rule's trades without
  their best 3 / 5 / 10. Reference: same signals with no stop and no limits.
- Margin (never checked before): `tradex.sh et-margin` asks Groww's margin calculator
  (`get_order_margin_details`, places no order) for selling 1 lot of the ATM call / put, MIS and
  NRML, and a 150-point hedged version for comparison.
- Commands: `tradex.sh fut-load --years 1`, `spread-load --from 2026-10-01` (new days' option
  legs), `et-retest` (reports/et_retest.md + et_retest_trades.csv), `et-margin`
  (reports/et_margin.md). (`fut-load` is not needed: ET uses NIFTY spot + options only.)
- **Result (RK's server run 2026-11-28, 2023-11-01 to 2026-11-27, 749 days, no missing option
  prices): FAIL.** 243 trades, net +₹25,183, PF 1.18, max DD 11.7%, but Nov 2025 - Oct 2026 net
  -₹1,298. Years: Nov23-Oct24 +₹11,311, Nov24-Oct25 +₹8,712, Nov25-Oct26 -₹1,298, Nov 2026 (part)
  +₹6,457. FY2024-25 +₹11,356, FY2025-26 -₹2,373, FY2026-27 (part) +₹17,520.
  - The 5 Nov sweep showed +₹3.2k for the third year because its window ran to 2026-11-04; the
    2026-11-04 trade (+₹4,461) now falls in the Nov 2026 part-year. Same trades, different split.
  - Stress: ₹1,500 / ₹2,500 stops at 1x slippage net +₹15.3k (PF 1.12) / +₹37.3k (1.25), both with
    the third year negative. At 2x slippage (1% + 1 pt) every stop is at or below break-even (PF
    0.87-1.01); at 3x all lose (PF 0.68-0.84, DD 50-61%).
  - Without the best 3 / 5 / 10 trades: +₹5.0k (PF 1.04) / -₹5.5k (0.96) / -₹26.3k (0.82).
  - Same signals with no stop and no limits: +₹30,153, PF 1.17, DD 13.6%: over the full period
    the trailing stop and limits add nothing.
  - Margin (Groww calculator, NIFTY ~25,600, 1 Dec 2026 expiry, 65 qty): naked ATM sell MIS
    ₹1.89L (CE) / ₹1.90L (PE), NRML ₹1.91L / ₹1.92L (SPAN ~₹1.56L + exposure ₹33-35k): does not
    fit ₹1L. Sell 25600 CE + buy 25750 CE (MIS): ₹49,781 (SPAN ₹9.2k, exposure ₹35k, hedge ₹5.5k).
  - Reading: a thin edge (~₹100/trade) that rests on a few big days, disappears at double the
    assumed slippage, and needs about twice the account in margin as a naked sell. Stays PAPER only.

## 29. Theta Harvest (TH-1.0, code PR-1.0): hedged NIFTY premium selling held overnight (2026-11-28)

- Name chosen 2026-11-28: TH-A = candidate A (WT-1.0, weekend), TH-B = candidate B (WV-1.0, weekly).

- **RK, 2026-11-28:** "Consider yourself a top trader and lets create a strategy ... from your
  knowledge from internet ... which is profitable in past data." Constraints from the project:
  ₹1L, 1 lot, options only, hedged (naked ATM sell needs ~₹1.9L margin), backtest + PAPER only.
- **Research behind the design** (sources in `backend/app/premium/__init__.py`):
  - Bhat, Pandey & Rao (2024, Journal of Futures Markets 44(8)), on NIFTY options 2017-2020:
    short option positions earn positive, highly significant returns **overnight** and negative
    returns **intraday**. Muravyev & Ni (2020, JFE) found the same split on S&P 500 options. This
    explains why every intraday selling test here failed (ST-1.0, IC-1.0, CS-1.0, ET-1.0 retest):
    sellers are paid for carrying risk while the market is shut.
  - Jones & Shemesh (2018, Journal of Finance): option returns are significantly lower over
    non-trading periods (mostly weekends), because prices under-count closed days.
  - Variance risk is priced in India (Sankar et al. 2020, IREF); our OS-1.0 found NIFTY options
    usually overpriced; VJ-1.0 says no option selling after a VIX jump.
  - Costs at 1 lot swamped every small edge, so: at most one trade a week.
- **Two candidates, fixed in code before any result** (`backend/app/premium/__init__.py`), both a
  NIFTY weekly iron fly (sell ATM call + put, buy wings one ATM-straddle-price away, rounded to
  50, min 100), 1 lot of 65, NSE daily closes from `fo_daily` 2020-01 to now (~7 years), engine
  slippage (0.5% + 0.5 pt a leg) + full charges, VJ-1.0 filter:
  - **A, WT-1.0 weekend theta:** sell at the close before a weekend / long weekend, buy back at
    the next trading day's close.
  - **B, WV-1.0 weekly volatility premium:** sell at the close the day after each weekly expiry,
    hold to expiry (NSE settles on NIFTY's close), only when India VIX > NIFTY's HV20.
- **Pass bar, each candidate, all six required:** >= 100 trades; PF >= 1.10; max DD < 20% of
  ₹1L; every calendar year 2020-2026 net > 0; net > 0 at 2x slippage; net > 0 without the best 5
  trades. Nothing is fitted, so every year is out-of-sample for these rules (caveat: VS-1.0 and
  OS-1.0 already looked at 2020-2025 option prices). A0 / B0 (no filters) are reference rows only.
- Commands: `tradex.sh fo-history --from 2026-10-01` (tops up missing days, skips loaded ones),
  then `tradex.sh premium-backtest` (reports/premium_backtest.md + premium_trades.csv).
- **Result (RK's server run 2026-11-28, fo_daily 2020-01 to 2026-11-27): BOTH FAIL every check
  except the trade count.**

  | Row | Trades | Win % | Gross | Costs | Net | PF | Max DD | Net 2x slip | Net w/o best 5 |
  |---|---|---|---|---|---|---|---|---|---|
  | TH-A weekend (judged) | 283 | 28 | -₹37,066 | ₹205,667 | -₹242,734 | 0.18 | ₹248,527 | -₹379,724 | -₹260,903 |
  | TH-B weekly (judged) | 224 | 43 | +₹32,224 | ₹87,846 | -₹55,623 | 0.90 | ₹85,261 | -₹108,285 | -₹125,074 |
  | A0 (no filter) | 346 | 28 | -₹43,517 | ₹254,994 | -₹298,511 | 0.19 | ₹304,305 | | -₹316,768 |
  | B0 (no filter) | 346 | 43 | +₹79,072 | ₹141,276 | -₹62,203 | 0.94 | ₹157,087 | | -₹147,807 |

  TH-B net by year 2020-2026: -₹1,556, -₹11,190, -₹18,338, -₹12,547, +₹14,671, -₹1,200,
  -₹25,462. A0 lost every year (-₹31k to -₹57k). B0: +₹14.2k, -₹79.9k, -₹28.9k, -₹10.0k,
  +₹53.6k, +₹19.6k, -₹30.8k.
- Reading:
  - The weekend effect is not there for a NIFTY iron fly on day closes: TH-A is negative even
    before costs, and 8 legs cost about ₹730 a trade.
  - A weekly volatility premium does exist before costs (B0 +₹79k, about ₹230 a trade), but
    4-leg costs of about ₹410 a trade are bigger. The VIX > HV20 filter cut gross per trade, it
    did not help.
  - With VS-1.0 (monthly), ST-1.0, IC-1.0, CS-1.0 and ET-1.0, this is about 7 years of evidence
    that hedged NIFTY premium selling at 1 lot does not beat costs, at any holding period tested.
    Recorded as failed, not tuned.
- If a candidate passes: check Groww's iron-fly margin, then PAPER signals only after RK approves.
  If both fail: recorded as failed, not tuned.

## 30. AD-1.0 adaptive agent: picks and re-tunes strategies by itself (2026-11-28)

- **RK, 2026-11-28:** "Can we make an agent who will see the data and then decide which strategy
  would work according to the scene"; "strategy will also be modified accordingly by an agent";
  "Let's do it on paper trade"; not only the 4 existing strategies, "it can use own strategy";
  "intraday or weekly or weekend ... try all"; "add more strategy which is in market"; "take
  liberty in changing rules in strategy according to market in live hours". "Build it."
- **What was built** (`backend/app/agent/`, rules in `__init__.py`, fixed before any result):
  - The "agent" is a fixed, repeatable search (project rule: no LLM decides trades). Each month it
    scores every candidate on the previous 6 months of trades **after costs**, keeps those that
    pass its own checks (>= 10 trades, PF >= 1.20, net > 0, still > 0 without its best 2 trades),
    picks up to 3 intraday (different entry types) and 2 swing (different holdings), and trades
    them only in the next, unseen month.
  - Building blocks: 12 intraday entries (ORB, EMA 9/21, gap fade, gap-and-go, RSI, Bollinger,
    trend pullback, Supertrend, MACD, previous-day high/low, CPR, 30-min initial balance) x 2 stops
    x 3 exit styles (2R target, none, trailing) x 2 time exits x 4 option structures (ATM buy, ITM
    buy, debit spread, hedged credit spread); swing: overnight / weekend / weekly x 12
    condition-structure pairs (iron fly, condor, credit, debit, long) on NSE's daily option file.
  - Market condition ("scene"): trend / range days by ADX, high / low VIX days, and two **live**
    intraday checks at each signal minute (NIFTY 0.4%+ from the open = trending, under 0.2% =
    flat), so the strategy in use can change during market hours, but only between pre-tested
    rule sets. Adaptive exit = trailing stop (breakeven at 1R, then trails 1R behind the best).
  - Cap: 4,212 candidates. More candidates = more chance that some look good by luck; the monthly
    out-of-sample test and the PAPER month are the guard.
  - Account: ₹1L, 1 lot of 65, one intraday + one swing position at a time, max 2 intraday trades
    a day, ₹3k day / ₹6k week loss limits, kill switch at ₹15k drawdown (no new trades for the
    rest of the month). VJ-1.0 blocks selling on VIX-jump days. Missing data = NO TRADE.
- **Pass bar (FULL row = intraday + swing, all seven):** >= 60 trades; PF >= 1.10; max DD < 20%
  of ₹1L; every calendar year net > 0; net > 0 at 2x slippage (whole walk-forward re-run at 2x);
  net > 0 without the best 5 trades; more than half the traded months net > 0. Intraday-only and
  swing-only (since 2020) rows are information.
- Commands: `tradex.sh pause-live`, `tradex.sh agent-load` (Groww 1m options the intraday signals
  could trade, resumable), `tradex.sh fo-history --from 2026-10-01`, `tradex.sh start`, then
  `tradex.sh agent-backtest` (reports/agent_backtest.md, agent_trades.csv, agent_picks.csv).
- **First run, 2026-12-01 (RK's server): not valid.** FULL 11 trades (all in 2024), net -₹5,457,
  kill switch 483 refusals. Cause: a backtest bug. After the first ₹15k drawdown no more trades
  could happen, so equity never recovered and the kill switch re-fired every later month (30 of
  them) instead of lasting the rest of one month. Fixed: each new month after a kill starts a
  fresh drawdown count (test `test_kill_switch_lasts_only_the_rest_of_its_month`). Nothing
  else changed. Also seen: 300 intraday option legs had no Groww price (skipped, not guessed).
- **Result 2026-12-01 (re-run after the fix): FAIL, 6 of 7 checks failed** (only ">= 60 trades" passed).
  | Row | Trades | Win % | Gross | Costs | Net |
  |---|---|---|---|---|---|
  | FULL | 257 | 36 | -₹50,209 | ₹74,964 | -₹1,25,173 |
  | FULL + self-fix (AD-1.1, 2 swaps) | 233 | 35 | -₹61,451 | ₹67,526 | -₹1,28,977 |
  | INTRADAY only | 262 | 35 | -₹48,607 | ₹72,739 | -₹1,21,346 |
  | SWING only (since 2020) | 121 | 45 | -₹38,460 | ₹38,698 | -₹77,158 |
  FULL by year: 2024 -₹22,250, 2025 -₹41,822, 2026 -₹61,101 (worse each year). Kill switch fired
  in 13 months. Gross is negative before costs, so picking last 6 months' winners did not carry
  into the next month: no regime persistence the agent could use. Self-fix made it slightly worse.
  Recorded as failed; not tuned. AD-1.1 live plans must not be approved (no PAPER trades without
  approval).
- If FULL passes: PAPER signals from the agent's latest picks in the daily report, after RK
  approves. If it fails: recorded as failed, not tuned. Never real orders.

### 30a. AD-1.1 self-fixing PAPER agent (2026-11-30)

- **RK, 2026-11-30:** "make it like agentic AI where it asks and takes decisions and then
  executes; if a strategy is failing, change it as per requirement"; "I want it for paper for now".
- **Built** (`backend/app/agent/live.py`, runs inside the `signals` service; `AGENT_OFF=1` in .env
  switches it off): monthly PLAN (AD-1.0 scoring on the last 6 months, 3 active picks + 5
  reserves), a QUESTION asking RK to approve it (`tradex.sh agent-approve N` / `agent-reject N`;
  no answer = NO TRADE), live PAPER trades on closed 1-minute candles with trade IDs in
  `signal_trades` (strategy `AD-1.1`), and SELF-FIX: a pick with >= 8 trades since it was picked,
  net < 0 and PF < 0.90, or a ₹6,000 drawdown of its own, is paused and the best reserve of an
  entry type not yet used this month replaces it. Kill switch at ₹15k drawdown asks RK to resume.
  Every decision goes to `agent_events` and the 15:05 day report; `tradex.sh agent-status` shows
  plan, picks, questions and the last decisions.
- The self-fix rule is also in the walk-forward backtest as the row "FULL + self-fix (AD-1.1)",
  judged on the same bar, so we can see whether swapping helps or hurts.
- Not live yet: swing picks (they are priced on day closes). Never real orders.

## 31. CL-1.0: RK's classic option strategy list (2026-12-01)

- **RK, 2026-12-01:** "Bull Call Spread, Bear Put Spread, Long Call / Long Put; Long Straddle,
  Long Strangle; Short Straddle / Short Strangle, Covered Call & Protective Put. Can we test these
  strategies." Backtest only, no PAPER or real orders.
- **Already covered by earlier tests (not re-run):** debit spreads intraday (DS-1.0, §26 FAIL),
  credit spreads (CS-1.0 FAIL), hedged short straddle = iron fly intraday (ST-1.0 §21 FAIL) and
  overnight / to expiry (TH-A, TH-B §29 FAIL), iron condor intraday (IC-1.0 FAIL), the AD-1.0
  agent's mix (§30 FAIL).
- **Not tested, and why:** covered call and protective put need 1 lot of NIFTY futures (about
  ₹16L of exposure, margin well above ₹1L, NOT_VERIFIED) or ~₹16L of NIFTY ETF units. They do
  not fit ₹1L. By put-call parity they pay the same as a naked short put (~₹1.9L margin) and a
  long call (tested as LC). Naked short straddle / strangle need about ₹1.9L margin a side
  (Groww, §28), so they are shown as reference rows only; the hedged versions are judged.
- **Tested (rules fixed in `backend/app/classic/__init__.py` before any result):** NSE daily
  option closes (`fo_daily`) 2020 to now, NIFTY weekly options, 1 lot of 65, signal on day d-1's
  close, entry at day d's close, exit 3 trading days later at the close, expiry after the exit day,
  one position per strategy, PR-1.0 fills and charges.
  - LC long call / BCS bull call spread on a 20-day closing breakout up; LP long put / BPS bear put
    spread on a 20-day breakdown. Spread short leg half an ATM straddle away (rounded to 50).
  - LSD long straddle / LSG long strangle (half a straddle out) when India VIX < NIFTY HV20.
  - HSD hedged short straddle (iron fly) / HSG hedged short strangle (iron condor) when India
    VIX > HV20 and VJ-1.0 is clear. Wings one ATM-straddle price beyond the short strikes.
  - References, never judged: NSD / NSG naked short straddle / strangle.
- **Pass bar, each strategy, all seven:** >= 60 trades; PF >= 1.10; max DD < 20% of ₹1L; every
  calendar year net > 0; net > 0 at 2x slippage; net > 0 without the best 5 trades; more than half
  of traded months net > 0. Eight strategies are judged, so a PASS could be luck: PAPER first,
  after RK approves. A FAIL is recorded, not tuned.
- Commands: `tradex.sh fo-history --from 2026-11-01` (top-up), then `tradex.sh classic-backtest`
  (reports/classic_backtest.md + classic_trades.csv).
- **Result (RK's server run 2026-12-01): ALL 8 FAIL.** Not tuned.

  | Row | Trades | Net | PF | Max DD | Net 2x slip | Net w/o best 5 | Months up |
  |---|---|---|---|---|---|---|---|
  | LC long call (breakout up) | 137 | +₹115,496 | 1.23 | ₹105,697 | +₹90,825 | -₹99,869 | 42% of 60 |
  | LP long put (breakdown) | 74 | -₹144,934 | 0.63 | ₹184,814 | -₹157,988 | -₹281,544 | 28% of 43 |
  | BCS bull call spread | 137 | -₹26,939 | 0.86 | ₹54,481 | -₹69,457 | -₹66,500 | 38% of 60 |
  | BPS bear put spread | 74 | -₹59,236 | 0.58 | ₹62,590 | -₹81,987 | -₹94,088 | 33% of 43 |
  | LSD long straddle (VIX < HV20) | 86 | -₹59,038 | 0.84 | ₹152,281 | -₹92,147 | -₹218,209 | 39% of 36 |
  | LSG long strangle (VIX < HV20) | 86 | -₹61,718 | 0.82 | ₹135,393 | -₹85,593 | -₹211,411 | 33% of 36 |
  | HSD hedged short straddle (iron fly) | 304 | -₹239,738 | 0.47 | ₹245,875 | -₹399,055 | -₹269,025 | 28% of 76 |
  | HSG hedged short strangle (iron condor) | 306 | -₹213,301 | 0.62 | ₹230,257 | -₹338,758 | -₹250,885 | 39% of 77 |

  No row had every calendar year above zero.
- Reading:
  - LC is the only row that made money. It passes PF (1.23) and 2x slippage, but the whole
    profit comes from about 5 big trades (-₹99.9k without them). Its drawdown was ₹1.06L,
    more than the ₹1L account, it lost in at least one year, and only 42% of months were up.
    That is a lottery-ticket profile, not a tradable edge at ₹1L.
  - LP and BPS lost heavily: buying puts on breakdowns did not pay over 2020-2026.
  - BCS lost even though LC won: the short call capped the few big wins that LC depended on.
  - Long straddles and strangles lost when VIX was below HV20. Cheap-looking volatility
    still lost to 3 days of time decay and costs.
  - Hedged short straddles and strangles held 3 days lost the most (PF 0.47 and 0.62). This
    matches every earlier premium-selling test at 1 lot (ST-1.0, IC-1.0, CS-1.0, TH-A, TH-B).
  - Covered call and protective put were not tested (see above).

## 32. DX-1.0: why every strategy has failed (2026-12-01)

- **RK, 2026-12-01:** "Why all strategies are failing. Do the deep dive and come with proper
  reasoning and solution." Analysis only: nothing tuned, nothing live changed.
- Full write-up: `docs/08_WHY_STRATEGIES_FAIL.md`. Read-only check on the server:
  `tradex.sh diagnose` (`scripts/diagnose_failures.py`, reports/diagnose_failures.md) splits every
  backtest's trades into gross, slippage and charges and shows net at 0x / 0.25x / 0.5x slippage.
- Findings: about half the strategies lose before costs, the rest make ₹0-300 a trade; costs are
  ₹200-730 a trade (25-135% of capital a year); ~70% of costs is the 0.5% + 0.5 pt slippage
  assumption, never measured and probably 3-5x too high for NIFTY ATM strikes; charges match Groww
  except STT on option sells is now 0.15% (effective date NOT_VERIFIED, not yet in `costs.py`).
  At realistic slippage only ET-1.0 (naked, ~₹1.9L margin) turns clearly positive. The pass bar's
  ₹20k drawdown check is near-impossible at 1 lot (simulated true PF 1.3: ~12% pass over 3 years),
  but loosening it rescues nothing. AD-1.0's picks were gross negative out of sample: no regime
  persistence. No code bug found that hurts results.
- Ranked next steps (RK to choose): measure real slippage from live quotes; stop new intraday NIFTY
  option rules at 1 lot; if testing continues, one daily-bar mean-reversion test on cash stocks /
  NIFTYBEES; size/capital reality check; or accept no edge and use TradeX as a data tool.

## 33. SL-1.0 real slippage and DM-1.0 daily dip-buy (2026-12-01)

- **RK, 2026-12-01**, after DX-1.0 (§32): "ok", then "both": (1) measure real slippage from live
  Groww quotes, with a small change to the PAPER `signals` service; (3) test a daily dip-buy on
  NIFTY 50 stocks / NIFTYBEES at ₹1L, same pass bar, no tuning. PAPER / backtest only.
- **SL-1.0** (`backend/app/slippage/`, rules in `__init__.py`, table `quote_samples`, migration 0011):
  inside the `signals` service, after each minute's signals (it can never delay an alert; any error
  is logged and skipped), it reads Groww quotes only:
  - every 15 minutes 09:20-15:15, nearest-expiry NIFTY CE + PE at ATM, ±100, ±200, ±400 (14 quotes);
  - each PAPER entry / exit (EMA-921, ORB-1.0, ET-1.0, AD-1.1) once, within 3 minutes of its fill
    minute, next to the 1-minute open the backtest uses.
  - A market order buys at the ask and sells at the bid: measured slippage = ask - 1m open (buy) or
    1m open - bid (sell); compared with the model 0.5% + 0.5 pt. Verdict needs >= 20 trade quotes
    (else the ATM half-spread from >= 300 samples is shown as a lower bound).
  - `tradex.sh slippage-report` (reports/slippage_report.md); `tradex.sh diagnose --slip-mult X`
    then re-prices every past backtest at the measured multiplier. `SLIPPAGE_LOG_OFF=1` in .env
    switches the readings off. Quote size fields NOT_VERIFIED. Never orders.
- **DM-1.0** (`backend/app/dipbuy/`, rules D1-D10 in `__init__.py`, fixed before any result; table
  `daily_bars`): daily RSI(2) < 10 while close > SMA(200), buy next open, sell next open after a close
  above SMA(5) or 5 days held, no stop. DM-S: today's NIFTY 50 members, 5 slots x ₹20k; DM-E:
  NIFTYBEES, one ₹1L position. Groww delivery costs (NOT_VERIFIED) + 0.05% slippage a side. Split
  guard: close / previous close outside 0.70-1.43 restarts the symbol and drops a trade held across it.
  Same 7-check bar as CL-1.0; two judged rows. Reference: NIFTYBEES buy and hold.
  Commands: `tradex.sh dm-load` (Groww 1-day candles from 2015, resumable), `tradex.sh dm-backtest`
  (reports/dm_backtest.md + dm_trades.csv).
- **DM-1.0 result (RK's server run 2026-12-04): both rows FAIL.** Not tuned.
  - Data: Groww 1-day candles only go back to 2020-01-01 (not 2015) for stocks, and NIFTYBEES only
    from about Oct 2024. Groww's daily stock candles are NOT adjusted for splits / bonuses (RELIANCE
    2024-10-28 0.50x, BAJFINANCE 2025-06-16 0.10x, HDFCBANK 2025-08-26 0.50x, ...); the D8 guard
    caught them and no trade was dropped.
  - DM-S (NIFTY 50 stocks): 1,134 trades, 54% win, gross +₹82,185, costs ₹137,217 (slippage ₹21,346,
    charges ₹115,870), net -₹55,031, PF 0.79, max DD ₹80,098, 2x slip -₹76,377, w/o best 5 -₹66,401,
    43% of months up. Years: 2020 +₹11,010, 2021 -₹10,433, 2022 -₹26,133, 2023 -₹11,512,
    2024 -₹10,815, 2025 -₹12,701, 2026 +₹5,553. Only "trades >= 60" passed.
  - DM-E (NIFTYBEES): 6 trades, net +₹2,210 (too few to judge). Buy and hold over the same 1.1 years:
    +₹386.
  - Reading: the first gross edge in the project that is clearly not noise (t-stat 4.16, ₹72 a trade
    = 0.36% on ₹20k), but delivery charges are ₹102 a trade (0.51%: STT 0.1% each side ₹40, two ₹20
    orders, DP ~₹16, GST, stamp). Even with zero brokerage the net would be about break-even. The
    edge is real but smaller than India's delivery STT + fixed charges at ₹20k positions.


## 34. T5-1.0: 09:21 top-5 NIFTY 50 morning picks, PAPER (2026-12-04)

- **RK, 2026-12-04**: wants a morning alert ranking the NIFTY 50 stocks with the top 5 that might go
  up today ("lets start with top 5"). Agreed framing: a ranked watchlist to support RK's own
  judgment, not a reliable prediction (IS-1.0 stock setups and DM-1.0 all failed after costs).
  PAPER only, never orders.
- Rules T1-T11 in `backend/app/top5/__init__.py`, fixed before any result, hand-picked, not fitted:
  gates (above the 50-day average, |gap| <= 3%, every reading present, split guard), points out of
  7 (above the 20-day +1, RSI(2) < 10 dip +2 or RSI(14) < 35 / 3-day fall >= 3% +1, beat NIFTY over
  20 days +1, opening 5-minute volume >= 1.5x +1, stronger than NIFTY at 09:20 +1, first 5-minute
  bar green +1), at least 4 points, top 5. Market filter: VJ-1.0 VIX jump (missing VIX also blocks),
  NIFTY down 1.5%+ yesterday, NIFTY down 1%+ at 09:20.
- Each pick is a PAPER long: entry the 09:20 5-minute open, stop 0.5 x daily ATR (0.5-2%), target
  1.5R, out at 15:00; ₹1,000 risk, ₹1L max a position; IS-1.0 intraday costs + 0.05% slippage.
- Data: the 5-minute candles `stock-load` saved (stock_candles, from Nov 2023); daily bars built
  from them. Live, the `signals` service tops them up 08:45-09:20.
- Pass bar, two parts: W the picks' 09:20 -> 15:00 move beats a random NIFTY 50 stock by >= 0.10%
  a pick (t >= 2, every year); T trading them: >= 100 trades, PF >= 1.10, every year > 0,
  DD < ₹25k, net > 0 at 2x slippage and without the best 5. Whatever the verdict, it stays PAPER.
- Live: inside `signals` at 09:21 (after the option alerts, so it never delays them), ONE plain-text
  message with all 5 picks (reason, entry zone, stop, target, size); trade numbers share the day's
  YYYYMMDD-NN sequence (table `stock_picks`, migration 0012); EXIT message per pick; listed in the
  15:05 day report (text + picture) and its total. `TOP5_OFF=1` in .env switches it off.
- Commands: `tradex.sh top5-backtest` (reports/top5_backtest.md + top5_picks.csv), `tradex.sh top5`
  (today's picks; Telegram is down).
- **Result (RK's server run 2026-12-04): BOTH PARTS FAIL.** W: the picks' 09:20 -> 15:00 move was
  0.031% a pick WORSE than a random NIFTY 50 stock (t -1.05, i.e. no different from random), below
  random in 2024, 2025 and 2026; 7-point stocks rose 0 of 4 times. T: 2,447 trades, win 38.9%, gross
  -₹52,807 (losing before costs), costs ₹3,70,510, net -₹4,23,317, PF 0.62, max DD ₹4,37,100, every
  year down (2024 -₹1.38L, 2025 -₹1.77L, 2026 -₹1.08L), 2 of 35 months up. Exits: 1,369 square-off,
  712 stop, 358 target. Recorded, not tuned. Same lesson as IS-1.0 / DM-1.0: these textbook signals
  carry no intraday edge in NIFTY 50 stocks. The live alert's fate is RK's call (on, or `TOP5_OFF=1`).

## 35. DM-2.0: swing dip-buy in NIFTY 50 stocks, fewer and bigger trades (2026-12-04)

- **RK, 2026-12-04**: "Swing, not intraday. Rebuild the dip-buy with fewer, bigger trades: ₹50k
  positions, a hold of 5 to 10 days, and only the strongest signals." Backtest only, no orders.
- Why it might help: DM-1.0 had a real gross edge (₹72 a trade, 0.36%) but charges of ~₹102 a trade
  (0.51%) at ₹20k. At ₹50k the fixed parts (₹20 brokerage cap per order, DP ~₹16) shrink as a share,
  so charges should fall to roughly 0.34% of the position (estimate from the cost formula, not
  a result). STT (0.1% each side) and stamp do not shrink with size, so charges alone fall by about
  a third, not by half; the rest has to come from a bigger move per trade (longer hold, deeper dips).
- Rules W1-W5 in `backend/app/dipbuy/__init__.py`, fixed before the run: NIFTY 50 stocks only;
  close > SMA(200) and RSI(2) < 5 (DM-1.0 used 10); 2 x ₹50k; the close > SMA(5) exit only counts
  after 5 trading days held, always out by day 10; next-open fills, no stop; same costs, slippage
  (0.05% a side), split guard and the same seven-check pass bar as DM-1.0. One judged row (DM-W).
- Command: `tradex.sh dm-swing` (uses the bars `dm-load` already stored) -> reports/dm_swing.md and
  dm_swing_trades.csv. Result pending. A FAIL is recorded, not tuned; a PASS is PAPER first.
- **Result (RK's server run 2026-12-04): FAIL, 5 of 7 checks.** ~286 trades (Oct 2020 to Dec 2026),
  net about +₹63.5k (sum of years), average net ₹222 a trade, gross t-stat 3.71, average hold 6.5
  days; slippage ₹14.0k, charges ₹49.2k (~₹172 a trade = 0.34% of ₹50k, as estimated), so gross
  ~₹127k (~₹443 a trade, 0.89%). Passes: trades, PF >= 1.10, 2x slippage, without best 5, months up.
  Fails: max DD >= ₹20k (value not in the screenshot) and every year > 0 (2022 -₹11.6k, 2025 -₹26.2k;
  2020 +₹9.7k, 2021 +₹21.2k, 2023 +₹10.8k, 2024 +₹44.1k, 2026 +₹15.6k). Worst trade -₹6.9k, best
  +₹8.8k. 1,409 signals skipped (both slots full), 230 not filled (no open), 0 dropped across splits.
- Reading: the first rule in the project that is clearly profitable after full costs; the bigger
  size did what it was meant to (charges 0.51% -> 0.34%) and the longer hold roughly doubled the
  gross move per trade. It still fails the bar on drawdown and losing years. Caveats: survivorship
  (today's NIFTY 50 only) flatters a long-only dip buy; long-only in a rising market, so part of the
  profit may be market beta rather than dip timing (not yet compared with holding NIFTYBEES for the
  same days); the rules were chosen after seeing DM-1.0. Recorded, not tuned. Next step is RK's call.
- **2026-12-04 RK: "lets start paper for this"** (DM-2.0 unchanged). `backend/app/dipbuy/live.py`
  inside the `signals` service, table `dip_trades` (migration 0013): from 15:50 IST it tops up the
  NIFTY 50 daily bars, decides exits and new buys exactly as the backtest (same indicators, W1-W5,
  2 x ₹50k, lowest RSI(2) first) and sends ONE plain-text plan; from 09:22 it fills sells then buys
  at the open (= the 09:15 5-minute bar's open; the backtest used the daily open, which should be
  the same auction price, NOT_VERIFIED) and sends ONE fills message. Buys get trade numbers in the
  day's YYYYMMDD-NN sequence; the 15:05 day report (text + picture) lists DM-2.0 trades bought or
  sold that day and those held. A test walks the live steps day by day and gets exactly the
  backtest's trades. `tradex.sh dm-paper` shows every PAPER trade and the running total;
  `DIPBUY_OFF=1` in .env switches it off. Missing daily bar -> no decision for that stock; fewer
  than 80% of today's bars by 21:00 -> no plan that day. Never orders.
- **2026-12-04 RK: refine DM-2.0 to pass the two failed checks.** DM-2.1 rules R1-R5 in
  `backend/app/dipbuy/__init__.py`, written before any run: A = DM-2.0 + market filter (new buys
  only when NIFTY 50 closes above its 200-day average); B = A with 3 x ₹33k. No stop. Overfitting
  guard: the fixes were chosen after seeing 2022/2025 lose, so each variant is also run unchanged
  on the NIFTY Next 50 (never used by a dip-buy test) and passes only if all seven checks pass on
  BOTH universes. `tradex.sh dm-load` now also loads NIFTY and the Next 50 (resumable), then
  `tradex.sh dm-refine` (reports/dm_refine.md). Live PAPER stays DM-2.0 until a variant passes and
  RK approves.
- **DM-2.1 result (RK's server run 2026-12-04): A FAIL, B FAIL** (data 2020-01 to 2026-12; NIFTY above
  its 200-day average on 1,160 of 1,521 days). Every row is profitable after costs; every row fails
  max DD < ₹20k:

  | Row | Trades | Win | Gross | Costs | Net | PF | Max DD | Net 2x slip | Net w/o best 5 |
  |---|---|---|---|---|---|---|---|---|---|
  | A NIFTY 50 | 254 | 57% | ₹114,285 | ₹56,204 | ₹58,081 | 1.39 | ₹33,413 | ₹45,632 | ₹27,211 |
  | A Next 50 | 240 | 53% | ₹156,598 | ₹53,185 | ₹103,412 | 1.64 | ₹25,819 | ₹91,625 | ₹54,646 |
  | B NIFTY 50 | 355 | 54% | ₹97,281 | ₹59,144 | ₹38,137 | 1.27 | ₹32,938 | ₹26,752 | ₹16,851 |
  | B Next 50 | 328 | 55% | ₹143,681 | ₹55,125 | ₹88,557 | 1.58 | ₹24,723 | ₹77,882 | ₹56,556 |
  | DM-2.0 NIFTY 50 (ref) | 286 | 57% | ₹126,708 | ₹63,219 | ₹63,488 | 1.36 | ₹27,732 | ₹49,491 | ₹28,519 |
  | DM-2.0 Next 50 (ref) | 272 | 54% | ₹181,212 | ₹60,187 | ₹121,025 | 1.62 | ₹27,054 | ₹107,692 | ₹72,258 |

  DM-2.0 on the Next 50 (never used before): gross t 4.04, every year 2020-2026 positive (2022
  +₹13.9k, 2025 +₹9.1k), fails only max DD. Reading: the unchanged DM-2.0 edge repeats on a fresh
  universe (the strongest evidence in the project so far, survivorship bias aside). The market filter
  cut profit on both universes and did not cut drawdown on the NIFTY 50 (₹33.4k vs ₹27.7k); 3 smaller
  slots did not fix it either. Drawdown of ~₹25-33k on ₹1L (25-33%) is a property of holding 2-3
  stocks with no stop, not something a filter fixed. Recorded, not tuned; no more variants. PAPER
  stays DM-2.0 unchanged. Whether ~₹30k drawdown is acceptable, or to trade smaller, is RK's call
  (the ₹20k bar is not changed without RK).
