# Why every strategy has failed, and what to do next (DX-1.0, 2026-12-01)

**Asked by RK, 2026-12-01:** "Why all strategies are failing. Do the deep dive and come with proper
reasoning and solution." This is analysis only. No strategy was tuned and nothing live was changed.

Sources: the results recorded in `docs/01` §20-§31 (PRs #41-#79), the engine and cost code, a pass-bar
simulation, and SEBI's F&O studies. Numbers marked *est.* are worked out from the recorded totals
(how they were worked out is shown). `tradex.sh diagnose` gives the exact figures from the trade files on the server
(see "How to check this on the server").

---

## 1. Summary

**Facts**
- About 50 strategy rows have been judged since 2026-11-01, plus 4,212 agent candidates. None passed. The
  only held-back-year pass, RL-1.0 (ET-1.0 ATM sell), failed its re-test.
- **In most of them the problem is the entry, not the costs.** Before any cost, about half the
  strategies lose money and most of the rest make ₹0-300 a trade. Nearly all the money went to friction:
  slippage plus charges.
- **About 70% of that friction is the slippage assumption** (0.5% + 0.5 point a side). The broker and
  tax charges are modelled correctly. If anything they are slightly too low for 2026, because Groww now
  shows 0.15% STT on option sells.
- At 1 NIFTY lot on ₹1L, one ATM option moves about **₹8,300 (8% of the account) for a 1% NIFTY
  move**. A ₹20k drawdown limit is about 2.5 normal days of loss.

**Conclusions**
1. **There is no edge before costs** in simple intraday price rules on NIFTY/BANKNIFTY options or on
   large-cap stocks. Most of the evidence says this, and the strategies with a negative gross prove it.
2. **Costs at this size are a hurdle of 25-135% of capital a year.** Even the few real but small edges
   cannot clear that.
3. **The pass bar is very strict at 1 lot.** In simulation, a strategy that truly makes PF 1.3 after
   costs passes all checks only about 12% of the time over 3 years. But loosening the bar would not
   rescue any tested strategy, because they fail on gross edge, not on the bar.
4. **The few "near misses" are what you would expect from luck after 100+ tries.** The ET-1.0 holdout
   pass, then its failed re-test, fits that. So does the agent's picks with PF above 1.2 failing the
   next month.
5. **No code bug was found that makes results systematically worse.** The bugs found earlier (kill
   switch #76, MR-4 strike gaps, duplicate candles) were fixed, and they did not flip any verdict.

**Recommendation, in one line:** stop searching for intraday NIFTY option rules at 1 lot. First
measure real slippage, which is cheap and decides the 4 "slippage-only" cases. If RK wants to keep
testing, move to daily-bar mean reversion in **cash stocks / ETFs**. Costs there are roughly 10x lower
relative to the move, and position size can match ₹1L. (Section 7.)

---

## 2. Where the money went, per strategy

Gross = P&L at the recorded prices before slippage and charges. Costs = slippage + charges.

| Strategy (section) | Trades | Gross | Costs | Net | Gross / trade | Costs / trade | Group |
|---|---|---|---|---|---|---|---|
| TH-A weekend iron fly (§29) | 283 | -₹37.1k | ₹205.7k | -₹242.7k | -₹131 | ₹727 | A: no edge |
| AD-1.0 agent FULL (§30) | 257 | -₹50.2k | ₹75.0k | -₹125.2k | -₹195 | ₹292 | A |
| TP-1.0 no limits (§26) | 667 | -₹44.8k | ₹143k | -₹188k | -₹67 | ₹215 | A |
| DS-100 / DS-150 debit spreads (§26) | - | -₹20k / -₹26k | ~₹68k | -₹88k / -₹93k | <0 | - | A |
| MR-4 BANKNIFTY (§27) | 99 | -₹6.5k | ₹25.0k | -₹31.5k | -₹65 | ₹252 | A |
| BANKNIFTY ORB / ET (§22) | - | <0 | - | -₹0.9L to -₹4.3L | <0 | - | A |
| Stocks VWP-LONG (§24) | 1,023 | +₹1.9k | ₹315k | -₹313k | ₹2 | ₹308 | A |
| IC range-day condor (§26) | 164 | +₹5.0k | ₹103k | -₹97.6k | ₹30 | ₹628 | B: charges alone kill it |
| ST-1.0 09:20 straddle (§21) | 379 | +₹83k | ₹270k | -₹186k | ₹219 | ₹712 | B |
| TH-B weekly iron fly (§29) | 224 | +₹32.2k | ₹87.8k | -₹55.6k | ₹144 | ₹392 | B |
| CS-150 credit spread (§26) | 223 | +₹26.9k | ₹90.5k | -₹63.6k | ₹121 | ₹406 | B |
| Stocks ORB-LONG (§24) | 429 | +₹31.5k | ₹74.3k | -₹42.7k | ₹73 | ₹173 | B |
| MR-4 NIFTY (§27) | 91 | +₹8.4k | ₹16.0k | -₹7.6k | ₹92 | ₹176 | C: slippage decides |
| B0 weekly fly, no filter (§29) | 346 | +₹79.1k | ₹141.3k | -₹62.2k | ₹229 | ₹408 | C |
| ET-1.0 ATM sell, 2 yrs (§26) | 223 | +₹63.7k | ₹50.6k | +₹13.1k | ₹286 | ₹227 | C |
| ET-1.0 re-test, 3 yrs (§28) | 243 | ~+₹65k *est.* | ~₹40k | +₹25.2k | ~₹270 | ~₹165 | C |
| EMA-921 5m (§20) | - | >0 | - | <0 (PF 0.73-0.93) | small | ₹220-350 | C |
| CL-1.0 long call (§31) | - | - | - | +₹115k | - | - | D: profitable, fails risk checks |

What the groups mean:
- **A, no edge:** loses before any cost. Better fills cannot help.
- **B, charges alone kill it:** even with perfect fills (zero slippage), the broker, exchange and tax
  charges are about as big as the gross edge.
- **C, slippage decides:** positive at zero slippage, negative at the assumed slippage.
- **D:** made money but failed the drawdown and "without best 5" checks.

### What the slippage assumption does

`ema921/costs.py` charges are right (see §3). Slippage is the big, unmeasured piece. Per round trip
at 1 lot (65), at typical premiums:

| Structure | Charges | Slippage (model) | Total | Slippage share |
|---|---|---|---|---|
| ATM single leg, ₹120 | ₹62 | ₹143 | ₹205 | 70% |
| ~0.7-delta ITM, ₹250 | ₹77 | ₹228 | ₹305 | 75% |
| Deep ITM, ₹500 | ₹108 | ₹390 | ₹498 | 78% |
| 2-leg spread, ₹120 + ₹70 | ₹117 | ₹254 | ₹371 | 68% |
| Iron fly, 2 × ₹150 + 2 × ₹30 | ₹232 | ₹494 | ₹726 | 68% |

The model's slippage is **1.1-1.25 points a side on an ATM option and 0.5-0.65 points on a cheap wing**.
NIFTY weekly ATM options are among the most traded contracts in the world, and a 1-lot market order
normally crosses a spread of a few ticks (0.05-0.15 point). Realistic slippage, including a few seconds
of delay, is plausibly **0.2-0.4 point a side, i.e. 0.2-0.35x of the model**. That is NOT_VERIFIED: it
must be measured (Section 7, step 1).

Group C at lower slippage (*est.*: charges = trades × the per-trade charge above; slippage = costs - charges):

| Strategy | Net at 1x (model) | 0.5x | 0.25x | 0x (charges only) |
|---|---|---|---|---|
| ET-1.0 ATM sell, 2 yrs | +₹13.1k | +₹31.5k | +₹40.7k | +₹49.9k |
| ET-1.0 re-test, 3 yrs | +₹25.2k | ~+₹38k | ~+₹44k | ~+₹50k |
| B0 weekly fly | -₹62.2k | -₹18.7k | +₹3.0k | +₹24.8k |
| MR-4 NIFTY | -₹7.6k | -₹3.1k | -₹0.9k | +₹1.4k |
| ST-1.0 (group B, for contrast) | -₹186k | -₹96k | -₹50k | -₹4k |
| CS-150 (group B) | -₹63.6k | -₹31k | -₹15k | +₹0.8k |

So realistic fills would turn **ET-1.0 into a clear profit and B0 into break-even**. They would not rescue
groups A or B. Two catches stay:
- ET-1.0 is a **naked** ATM sell, and its margin is about ₹1.9L (Groww, §28), so it does not fit ₹1L.
  Its hedged form is CS-150, which is about break-even even at zero slippage.
- ET-1.0's edge rests on a few big days. Without its best 5 trades it was negative.

---

## 3. Is the cost model too harsh?

**Charges: no, they are right or slightly low.** Checked against Groww's F&O pricing page
(2026-12-01):

| Item | costs.py (from 2024-10-01) | Groww page now | Effect |
|---|---|---|---|
| Brokerage | ₹20 / order | ₹20 / executed order | same |
| STT, option sell | 0.10% of premium | **0.15%** of premium | model too low for 2026 trades: about ₹4 a trade on a ₹120 ATM sell |
| NSE transaction | 0.03503% | 0.03503% | same |
| SEBI fee | ₹10 / crore | 0.0001% (= ₹10 / crore) | same |
| Stamp, buy | 0.003% | 0.003% | same |
| GST | 18% on brokerage + exchange + SEBI | 18% (also on IPFT) | same |
| IPFT | missing | 0.0005% | negligible |
| STT on exercise | 0.125% (premium/classic engines) | not shown | NOT_VERIFIED |

The effective date of the 0.15% STT is NOT_VERIFIED (most likely 1 April 2026, after the Union Budget).
Fix: add a dated row to `RATES` in `ema921/costs.py` once the date is confirmed from the CBDT/NSE
circular. It makes results slightly **worse**, so it cannot explain the failures.

**Slippage: probably too harsh for liquid NIFTY strikes, by about 3-5x.** This is the one assumption that
matters, and it was never measured. It is an assumption, not a bug. Being conservative is the right
default when the number is unknown.

---

## 4. Why the gross edge is near zero

1. **The rules are public and old.** EMA crosses, ORB, VWAP pullbacks, RSI, Bollinger fades and gap
   fills have been in books for 20-40 years. On the most liquid index options in the world, any easy
   pattern gets traded away by firms with faster data and near-zero costs.
2. **Who wins.** SEBI's FY26 study (Aug 2026): about 88% of individual F&O traders lost money, a total net
   loss of about ₹91,685 crore, about ₹1.17 lakh per trader, and about ₹25,000 crore paid in transaction
   costs. FY22-24: 93% lost. Of traders who lost two years in a row and kept going, about 90% lost a
   third year. Prop firms and FPIs made the profits, and 99% of those profits came from algorithmic
   setups. Our backtests reproduce that picture: retail-style rules plus retail costs.
3. **Option selling's premium is real but sits overnight, with tail risk.** OS-1.0 found NIFTY options
   usually overpriced. Research (Bhat, Pandey & Rao 2024) finds short options earn overnight and lose
   intraday, which matches every intraday selling failure here (ST, IC, CS). Overnight, at 1 lot, the
   protective wings plus 4-8 orders cost more than the premium collected (TH-B: gross ₹144 vs costs ₹392
   a trade).
4. **Option buying fights time decay and the volatility premium.** Every buying strategy (TP, DS, ORB
   buy, long put, long straddle/strangle) was negative before costs or close to it.

---

## 5. Regime dependence, overfitting and luck

- **Long call made money because NIFTY rose, not because the timing was good.** NIFTY roughly doubled
  from 2020 to 2026. Long call on 20-day breakouts made +₹115k; the mirror rule, long put on breakdowns,
  lost ₹145k. Together they come to about -₹30k. A breakout signal with real skill would make money on
  both sides. One-sided profit like this is beta (riding the market), and it needs a ₹1.06L drawdown to
  hold.
- **What worked in the last 6 months does not carry into the next month.** The AD-1.0 agent only picked
  rules that had passed PF ≥ 1.2, net > 0, and "net > 0 without the best 2" over the last 6 months. In
  the unseen next month the picks were **gross -₹50k**. If regimes lasted, picks would at least stay
  gross-positive. That is direct evidence that the "pick the strategy that suits the market" idea has
  nothing to work with on this data.
- **Multiple testing.** Counting the 2026-10 studies, about 120 rule sets plus 4,212 agent candidates were
  tested. At a 5% false-pass rate, you would expect about 6 lucky "passes" among 120 sets of pure noise.
  We got one holdout pass (RL-1.0, the best of 24 risk combinations on the same data), and its later
  year was negative. That is what luck looks like.
- **Fat tails.** ET-1.0 without its best 5 of 243 trades was negative. Long call without its best 5
  went from +₹115k to -₹99.9k. When a handful of days make the whole result, the next 3 years may not
  contain those days.

---

## 6. Is the pass bar realistic for ₹1L?

The bar: PF ≥ 1.10, max DD < ₹20k, every year > 0, net > 0 at 2x slippage, net > 0 without the best 5,
and in recent versions more than half of months up.

Simulation: 20,000 random histories, 40% win rate, average loss ₹1,500 a trade (a typical 1-lot ATM option
with a ₹2k stop), the true after-cost PF set per row. The "% passing everything" column uses the 5
checks shown; the more-than-half-of-months check is not included, so the real pass rate is lower still.

| True PF after costs | Avg ₹ / trade | 3 yrs × 80 trades: % passing everything | 7 yrs × 40 trades | Median max DD |
|---|---|---|---|---|
| 1.0 (no edge) | ~₹0 | 3% | 0.4% | ₹40k |
| 1.1 | ~₹105 | 5% | 1% | ₹35k |
| 1.2 | ~₹196 | 9% | 2% | ₹32k |
| 1.3 | ~₹286 | 12% | 4% | ₹29k |
| 1.5 | ~₹467 | 21% | 10% | ₹26k |

By check, at PF 1.3 over 3 years: DD < ₹20k passes 13%, every year > 0 passes 51%, without best 5
passes 61%, 2x slippage passes 83%.

- **The DD < ₹20k check is the killer.** At 1 lot, even a strategy with a solid edge usually has a ₹25-35k
  drawdown, because one trade risks 1.5-2% of the account and losing streaks of 10+ happen.
- **"Every year > 0" over 7 years** fails most good strategies by chance alone.
- So the bar is **close to impossible at this size**. That is a fact about 1 NIFTY lot on ₹1L: the
  position is too big for the account, about 8x leverage on an ATM option. It is also why the bar
  protects RK: a real drawdown of ₹30-40k on ₹1L is what most retail traders quit on.
- **Do not loosen the bar to rescue past strategies.** They fail on gross edge (Section 2), not on the
  bar. For any future test, link the drawdown limit to the risk per trade (for example DD < 15 × average
  loss), or test something whose size can be cut (stocks, ETFs).

---

## 7. What to do next, ranked by evidence

### 1. Measure real slippage before deciding anything (strong evidence it matters; cheap)
- This is the only open question that could change a verdict: the 4 group-C cases.
- How: at each live PAPER entry, record Groww's best bid/ask (and their size) at the signal second
  next to the 1-minute open the backtest uses. `intraday-probe` already checks the quote fields. This
  needs a small change to the `signals` service, so RK's go-ahead first. Two to three weeks gives a few
  hundred readings.
- Then re-run `tradex.sh diagnose` with the measured figure. Even if ET-1.0 turns positive, it still
  needs about ₹1.9L margin as a naked sell, and its hedged form fails. So this is mainly about knowing
  the truth, not unlocking a trade.

### 2. Stop testing new intraday NIFTY/BANKNIFTY option rules at 1 lot (strong evidence)
- About 30 intraday rule sets on two indices and two years show gross ≈ 0 or negative. More variations
  of the same building blocks mostly add more chances of a lucky pass.
- Keep the live PAPER signals as a learning log if RK likes them, but don't expect them to become real
  alerts.

### 3. If RK wants to keep testing: daily-bar mean reversion in cash stocks / ETFs (medium evidence; fits a mean-reversion trader)
- Why it is different:
  - **Costs:** a delivery round trip costs about 0.25-0.3% of the trade value (₹20 or 0.1%
    brokerage, STT 0.1% each side), against a 3-5 day move of 2-4%. An option scalp pays about
    2-3% of the premium on a move of a few points.
  - **Size:** any number of shares, so risk per trade can be ₹500-1,000 and the ₹20k drawdown check
    becomes achievable.
  - **Holding period:** days, not minutes, so 1-minute noise and the intraday option-seller penalty do
    not apply.
- What to test: buy NIFTY 50 stocks or NIFTYBEES after a short-term oversold reading (e.g. RSI(2) < 10
  or 3 down days) while above their 200-day average; exit on a bounce or after 5 days. Rules and bar
  fixed in code before the run; daily data from 2015 (`backfill`). Evidence for this family is strong in
  US studies from before about 2010 and weaker since. **India evidence is NOT_VERIFIED: it may fail
  too.** One test, not a new search.
- Known bias: today's index members only, which flatters the result. Use NSE's historical constituent
  files if available.

### 4. Capital and size check (strong evidence, no test needed)
- With ₹1L, one NIFTY lot is about ₹16.6L of exposure: about 8x leverage through an ATM option, or
  16x as futures. Professional sizing (1-2% risk a trade) does not exist at this size in index F&O.
- A realistic, good systematic result is 10-20% a year: ₹10-20k on ₹1L. The tested strategies paid
  ₹25-135k a year in friction. The hurdle is the account size and trade count, not the cleverness of
  the rules.
- Index F&O becomes reasonable at roughly ₹3-5L per lot traded (NOT_VERIFIED rule of thumb, based on
  the ~₹1.9L naked margin and the DD maths above).

### 5. Accept that there is no retail edge here, and use TradeX differently (strong evidence)
- About 88-93% of individual F&O traders lose (SEBI). Our 50 judged rows agree. That is not a failure of
  effort or code; it is the market.
- A good use of what has been built: TradeX as a data and alert tool (VIX-jump warning VJ-1.0, option
  data points, day report), with long-term money in low-cost index funds/ETFs. Any trading stays small,
  discretionary, and inside fixed loss limits.

**What not to do:** loosen the bar, re-tune failed rules on the same data, add more agent building
blocks, or move to real orders. Each of those raises the odds of trading a lucky backtest.

---

## 8. Data gaps and checks

| Item | Effect on results | Direction |
|---|---|---|
| 300 agent intraday legs without a Groww price (skipped, §30) | Small next to 257 trades; gross was already -₹50k | unclear, small |
| BANKNIFTY old strikes missing (12 of 100, nearest-strike fix, §27) | BANKNIFTY gross was negative anyway | small |
| Stock universe = today's members (§24) | Survivorship bias | flatters results |
| `fo_daily` close = last trade, entry at NIFTY close | Cannot really trade at the close | flatters a little |
| Event days before 2026 NOT_VERIFIED (§27) | MR-4 day filter only | small |
| STT 0.15% not in `costs.py` for 2026 | ~₹4 a trade | flatters a little |
| Slippage 0.5% + 0.5 pt, not measured | ~70% of all friction | **hurts, probably 3-5x too much** |

Only the slippage assumption pushes results down. Everything else makes them look better than reality.

Code checked for systematic bias: fills (next 1-minute open plus slippage, rounded against us),
charges per order count, exercise STT on settlement, max drawdown from the ₹1L start, expiries read
from data (the 2025 Thursday-to-Tuesday weekly change is not hard-coded), and signals on day d-1 with
entry on day d in the daily engines. No look-ahead or double-counting found.

---

## 9. How to check this on the server

`tradex.sh diagnose` reads the trade CSVs the backtests already wrote in `reports/`. For each strategy
row it shows gross, slippage, charges, net, gross per trade with a t-statistic (how unlikely the gross
edge is to be noise), the best 5 trades' share, and net at 0x / 0.25x / 0.5x slippage. It makes no Groww
calls, places no orders and writes nothing but `reports/diagnose_failures.md`. Each backtest's CSV holds
its latest run only.

```
~/tradex/deploy/tradex.sh diagnose
```

A t(gross) under 2 means the gross edge is indistinguishable from zero. After 100+ tests, about 3 is
needed before believing it.

Sources: Groww F&O pricing (groww.in/pricing/futures-and-options, read 2026-12-01); SEBI FY26 F&O study
as reported by Open Magazine (2026-08-20); SEBI FY25 study as reported by Business Standard (2025-07-07);
Bhat, Pandey & Rao (2024), Journal of Futures Markets 44(8); results in docs/01 §20-§31.
