"""DM-1.0: daily dip-buy (mean reversion) in NIFTY 50 cash stocks and NIFTYBEES (RK 2026-12-01).

Why this one: docs/08 found no edge in intraday NIFTY option rules at 1 lot, and recommended,
for a mean-reversion trader, ONE test of a daily-bar dip buy in cash stocks / an index ETF,
where costs are ~10x smaller relative to the move and size can fit ₹1L. RK chose it ("both").
Backtest only. No orders, no PAPER signals until it passes and RK approves.

Rules, fixed in this file before any result (textbook values from the short-term mean-reversion
literature, e.g. Connors & Alvarez's RSI(2) rules; nothing is fitted on our data):
- D1 Universe: DM-S = today's NIFTY 50 members (stock_members, from `stock-load`; survivorship
  bias: stocks that left the index are missing, which flatters results). DM-E = NIFTYBEES.
- D2 Data: Groww 1-day candles from DATA_START. Missing values stay missing; a day without an
  open or close is no signal and no fill.
- D3 Indicators on daily closes: SMA(200), SMA(5), RSI(2) (Wilder smoothing).
- D4 Signal after day d's close: close > SMA(200) and RSI(2) < RSI_BELOW, and the symbol is not
  already held.
- D5 Entry at day d+1's open, plus slippage. More signals than free slots: lowest RSI(2) first,
  then symbol name.
- D6 Exit signal after day e's close: close > SMA(5), or the position has been held HOLD_MAX
  trading days (entry day = day 1). The exit fills at the next day's open, minus slippage.
  No stop loss (the size caps the risk; stops are known to hurt this family).
- D7 Size: DM-S has SLOTS positions of SLOT_RUPEES each (5 x ₹20k = ₹1L, no leverage, not
  compounded); DM-E one position of ETF_RUPEES. Quantity = floor(slot / raw open price).
- D8 Corporate-action guard: Groww's daily candles may not be adjusted for splits / bonuses
  (NOT_VERIFIED). A day whose close / previous close is outside SPLIT_GUARD is marked SUSPECT:
  the symbol's indicators restart after it (a new 200-day warm-up) and a trade held across it is
  dropped and counted, never priced.
- D9 Costs (Groww delivery, rates NOT_VERIFIED, read from the Groww pricing page 2026-12-01 and
  NSE circulars as remembered): brokerage min(₹20, max(₹5, 0.1%)) per order; STT 0.1% on buy and
  sell for stocks, 0.001% on sell only for an equity ETF; NSE transaction charge 0.00322% until
  2024-09-30, then 0.00297%; SEBI ₹10 per crore; stamp duty 0.015% on buy; GST 18% on brokerage +
  exchange + SEBI; DP charge ₹13.50 + GST per sell. Slippage SLIP_PCT a side (1x); 2x doubles it.
- D10 Pass bar, each judged row (DM-S and DM-E), all seven (same as CL-1.0): >= 60 trades;
  PF >= 1.10; max drawdown of closed-trade equity < ₹20,000 (20% of ₹1L); every calendar year
  with trades net > 0; net > 0 at 2x slippage; net > 0 without the best 5 trades; more than half
  of the months with trades net > 0. Two rows are judged, so a PASS could still be luck: PAPER
  first, after RK approves. A FAIL is recorded, not tuned.
- Reference only (never judged): NIFTYBEES bought on the first eligible day and held to the end.

DM-2.0 swing (RK 2026-12-04, after DM-1.0 failed with a real gross edge smaller than charges):
"fewer, bigger trades: ₹50k positions, a hold of 5 to 10 days, and only the strongest signals".
Fixed here before any run; everything not listed is the same as DM-1.0 (D1-D3, D5, D8, D9, D10).
- W1 One judged row, DM-W: NIFTY 50 stocks only (NIFTYBEES has ~2 years of data: too few trades).
- W2 Strongest signals only: close > SMA(200) and RSI(2) < W_RSI_BELOW (5, half of DM-1.0's 10).
  More signals than free slots: lowest RSI(2) first (unchanged).
- W3 Size: W_SLOTS positions of W_SLOT_RUPEES (2 x ₹50k = ₹1L, no leverage, not compounded).
- W4 Hold 5 to 10 days: the close > SMA(5) exit only counts once the position has been held
  W_HOLD_MIN trading days (entry day = day 1); always out after W_HOLD_MAX days. Exits still fill
  at the next open. No stop loss.
- W5 Same seven-check pass bar (D10). The thresholds above are RK's / the textbook's round numbers,
  not fitted; this is one more test on the same data, so a PASS is still PAPER first. A FAIL is
  recorded, not tuned.

DM-2.1 refinement (RK 2026-12-04, after DM-2.0 failed only on max DD and two losing years, 2022
and 2025). Written down BEFORE any run; exactly two variants, no grid, no further changes:
- R1 Market filter (both variants): a new buy only if NIFTY 50's own close on the signal day is
  above its 200-day average (the standard regime filter in the dip-buy literature, aimed at the
  falling-market years). No NIFTY bar that day -> no buy (missing stays missing). Exits unchanged.
- R2 Variant A = DM-2.0 + R1 (2 x ₹50k). Variant B = DM-2.0 + R1 with 3 x ₹33,333 (smaller
  positions so one bad stock hurts less; charges a trade rise a little).
- R3 No stop loss (stops are known to hurt this family: they sell the low before the bounce).
- R4 Overfitting guard: the fixes were chosen after seeing which years lost, so a NIFTY 50 pass
  alone proves little. Each variant is ALSO run, unchanged, on the NIFTY Next 50 stocks, never
  used by any dip-buy test before. A variant passes only if all seven D10 checks pass on BOTH.
  DM-2.0 on the Next 50 is shown as a reference (not judged).
- R5 Live: the PAPER engine keeps running the original DM-2.0. A DM-2.1 variant replaces it only
  if it passes R4 and RK approves.
"""

from datetime import date

DATA_START = date(2015, 1, 1)
SMA_LONG, SMA_EXIT, RSI_LEN = 200, 5, 2
RSI_BELOW = 10.0
HOLD_MAX = 5
SLOTS, SLOT_RUPEES = 5, 20_000.0
ETF_RUPEES = 100_000.0
ACCOUNT = 100_000.0
SPLIT_GUARD = (0.70, 1.43)
SLIP_PCT = 0.0005  # 0.05% a side
ETF_SYMBOL = "NIFTYBEES"
STOCK_INDEX = "NIFTY 50"

# DM-2.0 swing
W_RSI_BELOW = 5.0
W_HOLD_MIN, W_HOLD_MAX = 5, 10
W_SLOTS, W_SLOT_RUPEES = 2, 50_000.0

# DM-2.1 refinement
NIFTY_SYMBOL = "NIFTY"           # daily_bars symbol for the NIFTY 50 index (dm-load)
NIFTY_GROWW = "NSE-NIFTY"
R_SLOTS_B, R_SLOT_RUPEES_B = 3, 100_000.0 / 3

# Pass bar
MIN_TRADES = 60
MIN_PF = 1.10
MAX_DD = 20_000.0
DROP_BEST = 5
