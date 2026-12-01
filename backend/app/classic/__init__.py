"""CL-1.0 classic NIFTY option strategies, backtested on NSE's daily option file (2020 to now).

Asked by RK 2026-12-01: "Bull call spread, bear put spread, long call / long put, long straddle,
long strangle, short straddle / short strangle, covered call & protective put. Can we test these
strategies". docs/01 §31. Every rule and the pass bar below were written and committed BEFORE any
result was seen. They are not tuned afterwards: a strategy that fails is recorded as failed.

What earlier work already covered (reused, not re-run blindly, docs/01 §21, §26, §29, §30):
- Debit spreads (DS-1.0, intraday on ORB + volume): FAIL. Credit spreads (CS-1.0): FAIL.
- Hedged short straddle = iron fly: intraday ST-1.0 FAIL; held overnight / to expiry TH-A, TH-B
  FAIL. Hedged short strangle = iron condor: intraday IC-1.0 FAIL; monthly VS-1.0 about 0R.
- The AD-1.0 agent mixed many of these structures and failed as a whole.
None of them tested long straddles / strangles, naked long calls / puts, or the textbook
"breakout -> buy the call or the bull call spread" swing version, so those are tested here, plus a
3-day hedged short straddle / strangle (a holding period not tested before).

Covered call and protective put are NOT tested: both need 1 lot of NIFTY futures (about ₹16L of
NIFTY exposure, margin well over ₹1L, NOT_VERIFIED) or ~₹16L of NIFTY ETF units. They do not fit a
₹1L account. Put-call parity makes them the same payoff as a naked short put (covered call, needs
~₹1.9L margin) and a long call (protective put, tested below as LC).

Common rules (fixed):
- NIFTY weekly options, 1 lot of LOT = 65 every year (same as PR-1.0). Prices = NSE daily closes
  (fo_daily). A leg must have traded on the entry day; an exit leg with no trade is valued at NSE's
  settle price (counted), never zero-filled; no price at all = trade skipped (counted).
- Signal on the close of day d-1 (data up to and including d-1 only), entry at day d's close, exit
  at the close HOLD_DAYS trading days later. Expiry = the nearest expiry strictly after the exit
  day, so nothing expires while held. One position per strategy at a time: the next entry must be
  after the previous exit day.
- Fills and charges exactly as PR-1.0: sell at close - 0.5% - 0.5 pt, buy at close + 0.5% + 0.5
  pt, to the tick (2x slippage = 1% + 1 pt), plus the full charge stack (ema921.costs).
- ATM = strike nearest NIFTY's close on the entry day. SP = ATM call + ATM put close (the
  market's own expected move to expiry). OFF = SP / 2 rounded to 50, at least 50 (strangle and
  spread distance). WING = SP rounded to 50, at least 100 (hedge distance).

Triggers (classic, from data to day d-1):
- BULL: NIFTY's close on d-1 is above the highest close of the BREAKOUT_DAYS days before it
  (20-day breakout). BEAR: below the lowest close of those days.
- CHEAP_VOL: India VIX on d-1 is BELOW NIFTY's 20-day realised volatility (to d-1): options are
  priced under what the market has been doing, the textbook moment to buy volatility.
- RICH_VOL: India VIX on d-1 is ABOVE that HV20, and VJ-1.0 does not block (no option selling
  after a VIX jump; missing VIX = NO TRADE). The textbook moment to sell volatility.
- Missing VIX or too little history = no signal (NO TRADE), never guessed.

Strategies (judged):
- LC   long call: buy ATM CE on BULL.
- LP   long put: buy ATM PE on BEAR.
- BCS  bull call spread: buy ATM CE, sell CE at ATM + OFF, on BULL.
- BPS  bear put spread: buy ATM PE, sell PE at ATM - OFF, on BEAR.
- LSD  long straddle: buy ATM CE + ATM PE on CHEAP_VOL.
- LSG  long strangle: buy CE at ATM + OFF and PE at ATM - OFF on CHEAP_VOL.
- HSD  hedged short straddle (iron fly): sell ATM CE + PE, buy CE at ATM + WING and PE at
       ATM - WING, on RICH_VOL.
- HSG  hedged short strangle (iron condor): sell CE at ATM + OFF and PE at ATM - OFF, buy CE at
       ATM + OFF + WING and PE at ATM - OFF - WING, on RICH_VOL.
References (shown, never judged): NSD naked short straddle, NSG naked short strangle, same trigger
and strikes without wings. Naked selling needs about ₹1.9L margin a side (Groww, 2026-11-28), so
they cannot be traded on ₹1L whatever they show.

Pass bar, each strategy separately (project bar, all seven required):
1. at least MIN_TRADES trades;  2. profit factor (net) >= PF_MIN;
3. max drawdown of closed-trade equity < DD_MAX of the ₹1L account;
4. every calendar year net > 0 (2026 judged too);  5. net > 0 at 2x slippage;
6. net > 0 with the best DROP_BEST trades removed;  7. more than half of traded months net > 0.

Out-of-sample: nothing is fitted (20-day breakout, VIX vs HV20, straddle-priced strikes and the
3-day hold are textbook defaults chosen before the run), so every year is out-of-sample. Eight
strategies are judged, so one could pass by luck: a PASS means PAPER first, after RK approves.
"""

from __future__ import annotations

from datetime import date

VERSION = "CL-1.0"
SYMBOL = "NIFTY"
LOT = 65
STRIKE_STEP = 50.0
MIN_OFF = 50.0
MIN_WING = 100.0

HOLD_DAYS = 3
BREAKOUT_DAYS = 20
HV_DAYS = 20

ACCOUNT = 100_000.0
MIN_TRADES = 60
PF_MIN = 1.10
DD_MAX = 0.20
DROP_BEST = 5

FIRST_DAY = date(2020, 1, 1)

# code: (meaning, trigger, legs). A leg = (kind, strike place, side); side +1 bought, -1 sold.
# strike place: "ATM", "+OFF", "-OFF", "+WING", "-WING", "+OFF+WING", "-OFF-WING".
STRATEGIES: dict[str, tuple[str, str, tuple[tuple[str, str, int], ...]]] = {
    "LC": ("Long call: buy ATM call on a 20-day breakout up", "BULL", (("CE", "ATM", 1),)),
    "LP": ("Long put: buy ATM put on a 20-day breakdown", "BEAR", (("PE", "ATM", 1),)),
    "BCS": ("Bull call spread: buy ATM call, sell call half a straddle higher, on breakout up",
            "BULL", (("CE", "ATM", 1), ("CE", "+OFF", -1))),
    "BPS": ("Bear put spread: buy ATM put, sell put half a straddle lower, on breakdown",
            "BEAR", (("PE", "ATM", 1), ("PE", "-OFF", -1))),
    "LSD": ("Long straddle: buy ATM call + put when VIX < HV20", "CHEAP_VOL",
            (("CE", "ATM", 1), ("PE", "ATM", 1))),
    "LSG": ("Long strangle: buy calls/puts half a straddle out when VIX < HV20", "CHEAP_VOL",
            (("CE", "+OFF", 1), ("PE", "-OFF", 1))),
    "HSD": ("Hedged short straddle (iron fly) when VIX > HV20, VJ-1.0", "RICH_VOL",
            (("CE", "ATM", -1), ("PE", "ATM", -1), ("CE", "+WING", 1), ("PE", "-WING", 1))),
    "HSG": ("Hedged short strangle (iron condor) when VIX > HV20, VJ-1.0", "RICH_VOL",
            (("CE", "+OFF", -1), ("PE", "-OFF", -1), ("CE", "+OFF+WING", 1), ("PE", "-OFF-WING", 1))),
}
REFERENCES: dict[str, tuple[str, str, tuple[tuple[str, str, int], ...]]] = {
    "NSD": ("Naked short straddle (reference: needs ~₹1.9L margin, not tradable on ₹1L)", "RICH_VOL",
            (("CE", "ATM", -1), ("PE", "ATM", -1))),
    "NSG": ("Naked short strangle (reference: needs ~₹1.9L margin, not tradable on ₹1L)", "RICH_VOL",
            (("CE", "+OFF", -1), ("PE", "-OFF", -1))),
}
ALL = {**STRATEGIES, **REFERENCES}
