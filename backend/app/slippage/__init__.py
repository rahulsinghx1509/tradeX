"""SL-1.0: measure real slippage on NIFTY options from live Groww quotes (RK 2026-12-01).

Why: docs/08 found that ~70% of every backtest's costs is the assumed slippage of
0.5% + 0.5 point a side (ema921.costs / engine defaults), which was never measured. This reads
quotes only. It never places, changes or cancels an order.

Rules, fixed before any reading:
- SAMPLE: every SAMPLE_EVERY_MIN minutes from SAMPLE_FROM to SAMPLE_TO IST, the nearest NIFTY
  weekly expiry's CE and PE at ATM and ATM +/- each of OFFSETS points (14 quotes). ATM = NIFTY's
  last 1-minute close rounded to the 50-point strike.
- ENTRY / EXIT: each PAPER trade in signal_trades (EMA-921, ORB-1.0, ET-1.0, AD-1.1) has its
  contract read once, at most EVENT_MAX_AGE_MIN minutes after its fill minute started (older =
  not read, a late quote would mislead). `ref_price` = the 1-minute open the backtest fills at.
- A trader's market order BUYS at the ask and SELLS at the bid. So:
  - half-spread (SAMPLE rows) = (ask - bid) / 2: the cost of crossing the spread from the middle;
  - event slippage (ENTRY / EXIT rows) = ask - ref (a BUY) or ref - bid (a SELL), in points:
    what a market order sent a few seconds after the decision would really have paid against
    the price the backtest used. It includes the spread AND the drift during those seconds.
- Model per side (what the backtests charge) = MODEL_PCT x price + MODEL_POINTS.
- The measured multiplier (median measured / median model) is only used when there are at least
  MIN_EVENTS event readings; with fewer, the half-spread from samples is shown as a lower bound.
- A quote with no bid or no ask, or ask < bid, is stored but not used (missing stays missing).

NOT_VERIFIED until the first readings: Groww's get_quote field names for bid/ask sizes
(`bid_quantity` / `offer_quantity`, or the top of `depth`), and how fresh its quotes are.
"""

from datetime import time

SAMPLE_EVERY_MIN = 15
SAMPLE_FROM = time(9, 20)
SAMPLE_TO = time(15, 15)
OFFSETS = (0, 100, 200, 400)  # points from ATM; 0 once, others both sides -> 7 strikes x CE/PE
STRIKE_STEP = 50
EVENT_MAX_AGE_MIN = 3
MODEL_PCT, MODEL_POINTS = 0.005, 0.5  # the engine default per side (ema921.engine.Config)
MIN_EVENTS = 20
MIN_SAMPLES = 300
UNDERLYING = "NIFTY"
