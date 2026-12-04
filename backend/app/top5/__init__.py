"""T5-1.0: the 09:20 "top 5 NIFTY 50 stocks that might go up today" morning watchlist (RK 2026-12-04).

RK asked for a morning alert that ranks the NIFTY 50 stocks and lists the 5 most likely to rise
today ("lets start with top 5"). It is a RANKED WATCHLIST to support RK's own judgment, not a
reliable prediction: every earlier intraday stock setup failed after costs (IS-1.0, docs/01 §24),
and DM-1.0's dip signal had a real gross edge but lost to costs over multi-day holds (§33).
PAPER only. Nothing here places, modifies or cancels an order.

Rules, fixed in this file 2026-12-04 BEFORE any result. The points are hand-picked from the
design RK accepted (trend, dip, relative strength, volume, opening strength, market filter);
nothing is fitted on our data. A FAIL is recorded, not tuned.

- T1 Universe: today's NIFTY 50 members (stock_members, from `stock-load`). Survivorship bias:
  stocks that left the index are missing, which flatters the backtest.
- T2 Data: 5-minute candles (stock_candles) for every stock and NIFTY. Daily bars are built from
  them: open = 09:15 bar open, high/low = the day's extremes, close = the last bar's close,
  volume = the day's sum. Only data known at 09:20 on day d is used: daily bars up to d-1 and
  day d's 09:15 bar. Missing values stay missing: a missing reading makes the stock ineligible.
- T3 Daily readings (up to d-1): SMA(20), SMA(50), RSI(2) and RSI(14) (Wilder), ATR(14)
  (Wilder), 3-day change = C(d-1)/C(d-4) - 1, 20-day change vs NIFTY's (relative strength).
  At least WARMUP_DAYS daily closes are needed.
- T4 Opening readings (day d's 09:15 bar): gap = open / C(d-1) - 1; opening move = 09:15 bar
  close / C(d-1) - 1, and the same for NIFTY; opening RS = stock move - NIFTY move; opening RVOL =
  09:15 bar volume / mean 09:15 bar volume of the previous 20 days (at least 10 days).
- T5 Split guard (Groww candles are not adjusted for splits / bonuses, see DM-1.0): a daily close
  / previous close outside SPLIT_GUARD in the last WARMUP_DAYS days, or a gap outside it today,
  makes the stock ineligible.
- T6 Gates (all needed): every reading present; C(d-1) > SMA(50) (uptrend); |gap| <= MAX_GAP_PCT.
- T7 Points (max 7):
    +1 C(d-1) > SMA(20)                                   (trend)
    +2 RSI(2) < 10 (the DM-1.0 dip signal), else
    +1 RSI(14) < 35 or the 3-day change <= -3%            (dip / pullback in an uptrend)
    +1 20-day change beats NIFTY's                        (relative strength)
    +1 opening RVOL >= 1.5                                (volume)
    +1 opening RS > 0 (stronger than NIFTY since yesterday's close)
    +1 09:15 bar green (close > open)
  A stock needs MIN_POINTS. Rank: points, then opening RS (higher first), then symbol.
  The top TOP_N are the picks (fewer if fewer qualify).
- T8 Market filter (no picks that day): VJ-1.0 VIX-jump warning on the day before (missing or
  stale VIX also blocks, project rule); NIFTY's previous day fell NIFTY_DAY_FALL_PCT or more;
  NIFTY's opening move <= NIFTY_OPEN_FALL_PCT; NIFTY's 09:15 bar missing.
- T9 Each pick is a PAPER long: entry = the 09:20 bar's open + slippage. Stop distance =
  0.5 x ATR(14), clamped to 0.5%-2.0% of the entry; target = 1.5 x the stop distance.
  From the 09:20 bar on, the first bar touching the stop or target closes it (both in one bar:
  the stop; a bar opening beyond a level fills at its open). Otherwise the 15:00 bar's open
  (square-off, so the result is in the 15:05 day report).
- T10 Size: quantity = min(RISK / stop distance, MAX_POSITION / entry): risk ₹1,000 a pick,
  at most ₹1L a position (5 picks = up to 5x intraday leverage on ₹1L; Groww's MIS leverage per
  stock NOT_VERIFIED). Costs: IS-1.0's Groww intraday charges (NOT_VERIFIED) + 0.05% slippage a
  side.
- T11 Pass bar (two parts, both judged on all loaded days; nothing is tuned):
  W Watchlist value: the picks' average 09:20 -> 15:00 return beats the average of ALL NIFTY 50
    stocks with both prices that day (what a random pick would have done) by >= MIN_EXCESS_PCT
    per pick, with day-level t >= MIN_T, and the excess is > 0 in every calendar year with >= 20
    pick days. (The report also shows the excess over the stocks that passed the T6 gates.)
  T Trading: >= 100 trades; net > 0; PF >= 1.10; every calendar year net > 0; max drawdown
    < ₹25,000; net > 0 at 2x slippage; net > 0 without the best 5 trades.
  Whatever the result, the live alert stays PAPER; real alerts need a pass and RK's approval.
"""

from datetime import time

VERSION = "T5-1.0"
NAME = "Top-5 morning picks"
STOCK_INDEX = "NIFTY 50"

TOP_N = 5
MIN_POINTS = 4
MAX_POINTS = 7
WARMUP_DAYS = 60
SMA_FAST, SMA_SLOW = 20, 50
RSI_SHORT, RSI_LONG, ATR_N = 2, 14, 14
RSI2_DIP, RSI14_DIP = 10.0, 35.0
FALL3_PCT = -3.0
RS_DAYS = 20
RVOL_DAYS, RVOL_MIN_DAYS, RVOL_MIN = 20, 10, 1.5
MAX_GAP_PCT = 3.0
SPLIT_GUARD = (0.70, 1.43)

NIFTY_DAY_FALL_PCT = -1.5
NIFTY_OPEN_FALL_PCT = -1.0

OPEN_BAR = time(9, 15)
ENTRY_BAR = time(9, 20)
SQUARE_OFF = time(15, 0)  # bar START time whose open closes every pick
STOP_ATR_MULT = 0.5
MIN_STOP_PCT, MAX_STOP_PCT = 0.5, 2.0
TARGET_R = 1.5
RISK = 1_000.0
MAX_POSITION = 100_000.0
CAPITAL = 100_000.0
ENTRY_ZONE_PCT = 0.3  # alert text: don't chase more than this above the reference price

# Pass bar
MIN_EXCESS_PCT = 0.10
MIN_T = 2.0
MIN_YEAR_DAYS = 20
MIN_TRADES = 100
MIN_PF = 1.10
MAX_DD = 25_000.0
DROP_BEST = 5
