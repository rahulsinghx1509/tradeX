"""DM-2.0 swing dip-buy, live PAPER, run inside the `signals` service (RK 2026-12-04, docs/01 §35).

Same fixed rules as the backtest (W1-W5 in app/dipbuy/__init__.py, indicators from engine.py):
- Evening, from EVENING_FROM on a trading day: top up today's 1-day candles for the NIFTY 50
  (daily_bars, same loader as `dm-load`). When today's bar is in for most stocks:
  1. every OPEN position: held W_HOLD_MIN+ days and close > SMA(5) -> sell at the next open (SMA5);
     held W_HOLD_MAX days -> sell at the next open (TIME); a suspected split -> out, never priced;
  2. new signals (close > SMA(200), RSI(2) < 5, not held), lowest RSI(2) first, as many as free
     slots (2 x ₹50k) -> PLANNED buys at the next open;
  3. ONE plain-text message: tomorrow's sells and buys, and what is held.
- Morning, from MORNING_FROM: the open = the 09:15 5-minute bar's open (stock_candles). Sells
  fill first (P&L with the backtest's delivery costs + 0.05% slippage), then buys while a slot
  is free; each buy gets a trade number in the day's YYYYMMDD-NN sequence. ONE message.
- The 15:05 day report lists DM-2.0 trades bought or sold today, and the positions held.

Missing data stays missing: no daily bar today -> no exit decision and no signal for that stock;
no 09:15 bar -> a buy is NO_FILL, a sell waits for the next open. Never orders.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import dipbuy as D
from app.core.market_time import IST, is_trading_day
from app.db.models import DipTrade
from app.dipbuy import engine as E
from app.dipbuy import loader as L
from app.dipbuy import store as ST

log = logging.getLogger(__name__)

VERSION = "DM-2.0"
NAME = "swing dip-buy"
PAPER = "🧪 PAPER"
MORNING_FROM, MORNING_UNTIL = time(9, 22), time(10, 30)
EVENING_FROM, EVENING_UNTIL = time(15, 50), time(21, 0)
EVENING_RETRY_MIN = 10
MIN_TODAY_SHARE = 0.8  # today's daily bar must be in for 80% of the stocks before deciding
HELD = ("OPEN", "EXITING")


# ----------------------------------------------------------------------------- helpers
def _rs(x) -> str:
    return "–" if x is None else (f"-₹{abs(float(x)):,.0f}" if float(x) < 0 else f"₹{float(x):,.0f}")


def _px(x) -> str:
    return "–" if x is None else f"₹{float(x):,.2f}"


def next_trading_day(d: date) -> date:
    n = d + timedelta(days=1)
    while not is_trading_day(n):
        n += timedelta(days=1)
    return n


def universe(session: Session) -> list[tuple[str, str]]:
    from app.stocks import store as SS
    return [(s, g) for s, idx, g in SS.members(session) if idx == D.STOCK_INDEX]


def rows(session: Session, *status: str) -> list[DipTrade]:
    q = select(DipTrade).where(DipTrade.strategy == VERSION)
    if status:
        q = q.where(DipTrade.status.in_(status))
    return list(session.scalars(q.order_by(DipTrade.signal_day, DipTrade.rsi2, DipTrade.symbol)))


def next_trade_no(session: Session, day: date) -> str:
    from app.live.engine import next_trade_no as nxt
    return nxt(session, day)


def price(r: DipTrade, exit_price: float, exit_day: date) -> E.Trade:
    """P&L exactly as the backtest prices a trade (engine._price_trade)."""
    return E._price_trade(r.symbol, r.signal_day, r.entry_day, exit_day, int(r.qty), float(r.entry_price),
                          exit_price, float(r.rsi2), int(r.days_held or 0), r.exit_reason or "", False)


# ----------------------------------------------------------------------------- evening decisions
@dataclass
class Plan:
    day: date
    sells: list[DipTrade]
    buys: list[DipTrade]
    held: list[DipTrade]
    skipped: int          # signals with no free slot
    missing: list[str]    # stocks with no daily bar today


def decide(session: Session, data: dict[str, pd.DataFrame], today: date, now: datetime) -> Plan:
    """The backtest's after-the-close step for one day, on the stored PAPER positions."""
    ind = {s: E.indicators(b, D.W_RSI_BELOW)[0].set_index("trade_date") for s, b in data.items()
           if b is not None and not b.empty}
    missing = sorted(s for s, b in ind.items() if today not in b.index or pd.isna(b.loc[today, "close"]))
    sells = []
    held = rows(session, *HELD)
    for r in held:
        b = ind.get(r.symbol)
        if b is None or today not in b.index or pd.isna(b.loc[today, "close"]):
            continue  # no bar today: no decision (missing stays missing)
        row = b.loc[today]
        n = int(b.loc[r.entry_day:today, "close"].notna().sum()) if r.entry_day in b.index else None
        r.days_held, r.last_close, r.last_close_day, r.updated_at = n, float(row["close"]), today, now
        if r.status != "OPEN" or n is None:
            continue
        if row["seg"] != b.loc[r.entry_day, "seg"]:
            r.status, r.exit_reason, r.exit_signal_day = "EXITING", "SPLIT", today
        elif bool(row["exit_ok"]) and n >= D.W_HOLD_MIN:
            r.status, r.exit_reason, r.exit_signal_day = "EXITING", "SMA5", today
        elif n >= D.W_HOLD_MAX:
            r.status, r.exit_reason, r.exit_signal_day = "EXITING", "TIME", today
        if r.status == "EXITING":
            sells.append(r)
    held_syms = {r.symbol for r in held}
    planned = rows(session, "PLANNED")
    held_syms |= {r.symbol for r in planned}
    free = D.W_SLOTS - sum(1 for r in held if r.status == "OPEN") - len(planned)
    cands = sorted((float(b.loc[today, "rsi2"]), s) for s, b in ind.items()
                   if s not in held_syms and today in b.index and bool(b.loc[today, "signal"]))
    buys = []
    for rsi, s in cands[:max(free, 0)]:
        r = DipTrade(strategy=VERSION, symbol=s, signal_day=today, rsi2=rsi,
                     signal_close=float(ind[s].loc[today, "close"]), status="PLANNED",
                     created_at=now, updated_at=now)
        session.add(r)
        buys.append(r)
    session.commit()
    return Plan(today, sells, buys, [r for r in held if r.status == "OPEN"],
                max(len(cands) - max(free, 0), 0), missing)


def plan_message(p: Plan) -> str:
    nxt = next_trading_day(p.day)
    lines = [f"{PAPER} · {VERSION} {NAME} · after the close {p.day:%a %d %b %Y}",
             f"Plan for the open on {nxt:%a %d %b} (PAPER, 2 x ₹{D.W_SLOT_RUPEES:,.0f}, no stop):"]
    for r in p.sells:
        why = {"SMA5": f"closed above its 5-day average after {r.days_held} days",
               "TIME": f"held {r.days_held} days (the {D.W_HOLD_MAX}-day limit)",
               "SPLIT": "suspected split/bonus in the data: out, not priced"}[r.exit_reason]
        unreal = (float(r.last_close) - float(r.entry_price)) * int(r.qty)
        lines.append(f"SELL Trade #{r.trade_no} · {r.symbol} · {r.qty} sh · {why} · "
                     f"bought {_px(r.entry_price)}, close {_px(r.last_close)} ({_rs(unreal)} before costs)")
    for r in p.buys:
        lines.append(f"BUY {r.symbol} · about ₹{D.W_SLOT_RUPEES:,.0f} at the open · RSI(2) "
                     f"{float(r.rsi2):.1f}, close {_px(r.signal_close)}, above its 200-day average")
    if not p.sells and not p.buys:
        lines.append("Nothing to buy or sell.")
    for r in p.held:
        unreal = (float(r.last_close) - float(r.entry_price)) * int(r.qty) if r.last_close else None
        lines.append(f"HOLD Trade #{r.trade_no} · {r.symbol} · day {r.days_held or '–'} · "
                     f"{_px(r.entry_price)} → {_px(r.last_close)} ({_rs(unreal)} before costs)")
    if p.skipped:
        lines.append(f"{p.skipped} more signal(s) skipped: both slots in use (lowest RSI(2) goes first).")
    if p.missing:
        lines.append(f"No daily bar today for {len(p.missing)} stock(s): "
                     f"{', '.join(p.missing[:8])}{' …' if len(p.missing) > 8 else ''} "
                     "(no decision for them).")
    lines.append("Rules fixed in the backtest (docs/01 §35). Paper trades only. No order was placed.")
    return "\n".join(lines)


# ----------------------------------------------------------------------------- morning fills
def opening_price(session: Session, symbol: str, day: date) -> float | None:
    """The 09:15 5-minute bar's open, or None (missing stays missing)."""
    from app.stocks import store as SS
    df = SS.load_candles(session, symbol, day, day)
    if df.empty:
        return None
    first = df.iloc[0]
    if first.name.time() != time(9, 15) or pd.isna(first["open"]) or first["open"] <= 0:
        return None
    return float(first["open"])


def fill(session: Session, today: date, opens: dict[str, float | None], now: datetime
         ) -> tuple[list[DipTrade], list[DipTrade], list[DipTrade]]:
    """Sells first (they free the slots), then buys while a slot is free. Returns
    (sold, bought, not_filled)."""
    sold, bought, nofill = [], [], []
    for r in rows(session, "EXITING"):
        if r.exit_signal_day >= today:
            continue
        px = opens.get(r.symbol)
        if px is None:
            continue  # sell at the next open the stock has
        r.exit_day, r.exit_price, r.updated_at = today, px, now
        if r.exit_reason == "SPLIT":
            r.status = "DROPPED"
        else:
            t = price(r, px, today)
            r.gross_pnl, r.slippage, r.charges, r.net_pnl = t.gross, t.slip, t.charges, t.net
            r.status = "CLOSED"
        sold.append(r)
    session.flush()
    n_held = len(rows(session, *HELD))
    for r in rows(session, "PLANNED"):
        if r.signal_day >= today:
            continue
        px = opens.get(r.symbol)
        late = next_trading_day(r.signal_day) != today
        if px is None or late or n_held >= D.W_SLOTS or int(D.W_SLOT_RUPEES // px) <= 0:
            r.status, r.updated_at = "NO_FILL", now
            r.exit_reason = ("LATE" if late else "NO_OPEN" if px is None else "NO_SLOT")
            nofill.append(r)
            continue
        r.entry_day, r.entry_price, r.qty = today, px, int(D.W_SLOT_RUPEES // px)
        r.status, r.days_held, r.updated_at = "OPEN", 0, now
        r.trade_no = next_trade_no(session, today)
        session.flush()
        n_held += 1
        bought.append(r)
    session.commit()
    return sold, bought, nofill


def fills_message(today: date, sold: list[DipTrade], bought: list[DipTrade], nofill: list[DipTrade]) -> str:
    lines = [f"{PAPER} · {VERSION} {NAME} · fills at the open {today:%a %d %b %Y}"]
    for r in sold:
        if r.status == "DROPPED":
            lines.append(f"Trade #{r.trade_no} · EXIT · {r.symbol} · suspected split: dropped, not priced")
            continue
        costs = float(r.slippage) + float(r.charges)
        lines.append(f"Trade #{r.trade_no} · EXIT · SELL {r.qty} {r.symbol} · {_px(r.entry_price)} → "
                     f"{_px(r.exit_price)} · {r.days_held} days · gross {_rs(r.gross_pnl)} · "
                     f"slippage + charges {_rs(costs)} · net {_rs(r.net_pnl)}")
    for r in bought:
        lines.append(f"Trade #{r.trade_no} · ENTRY · BUY {r.qty} {r.symbol} at {_px(r.entry_price)} "
                     f"(₹{r.qty * float(r.entry_price):,.0f}) · sell after a close above the 5-day "
                     f"average from day {D.W_HOLD_MIN}, by day {D.W_HOLD_MAX} at the latest")
    why = {"LATE": "the planned open was missed", "NO_OPEN": "no 09:15 price", "NO_SLOT": "no free slot"}
    for r in nofill:
        lines.append(f"Not bought: {r.symbol} ({why.get(r.exit_reason, r.exit_reason)})")
    lines.append("Price = the 09:15 5-minute open. Paper trades only. No order was placed.")
    return "\n".join(lines)


# ----------------------------------------------------------------------------- the step
@dataclass
class DipState:
    day: date | None = None
    filled: bool = False
    decided: bool = False
    next_evening_try: datetime | None = None


def step(session: Session, client: Any, notifier: Any, state: DipState, now: datetime) -> str:
    ist = now.astimezone(IST)
    today, t = ist.date(), ist.time()
    if not is_trading_day(today):
        return "DM: not a trading day"
    if state.day != today:
        state.__init__(day=today)

    if not state.filled and MORNING_FROM <= t < EVENING_FROM:
        todo = [r for r in rows(session, "PLANNED", "EXITING")
                if (r.exit_signal_day or r.signal_day) < today]
        if not todo:
            state.filled = True
            return "DM: nothing to fill today"
        from app.stocks import loader as SL
        from app.stocks import store as SS
        groww = dict(universe(session))
        opens = {}
        for r in todo:
            px = opening_price(session, r.symbol, today)
            if px is None:
                try:
                    SS.save_candles(session, r.symbol, SL.fetch_window(
                        client, groww.get(r.symbol, f"NSE-{r.symbol}"), today, today))
                    session.commit()
                except Exception as exc:  # that stock has no price yet; missing stays missing
                    session.rollback()
                    log.warning("DM: %s today's candles failed: %s", r.symbol, exc)
                px = opening_price(session, r.symbol, today)
            opens[r.symbol] = px
        if any(v is None for v in opens.values()) and t < MORNING_UNTIL:
            return "DM: waiting for every 09:15 price"
        sold, bought, nofill = fill(session, today, opens, now)
        state.filled = True
        if sold or bought or nofill:
            notifier.send(fills_message(today, sold, bought, nofill))
        return f"DM: {len(sold)} sold, {len(bought)} bought, {len(nofill)} not filled"

    if state.decided or t < EVENING_FROM:
        return "DM: waiting for the evening" if not state.decided else "DM: done for today"
    if t >= EVENING_UNTIL:
        state.decided = True
        notifier.send(f"{PAPER} · {VERSION}: today's daily prices did not arrive by "
                      f"{EVENING_UNTIL:%H:%M}. NO new trades planned for tomorrow.")
        return "DM: gave up for today (no daily bars)"
    if state.next_evening_try and now < state.next_evening_try:
        return "DM: waiting to retry the daily prices"
    if any(r.signal_day == today or r.exit_signal_day == today for r in rows(session)):
        state.decided = True  # a restart: today's plan is already made
        return "DM: today's plan already made"
    todo = universe(session)
    rep = L.LoadReport()
    for sym, groww in todo:
        L.load_symbol(session, client, sym, groww, today, rep)
    data = ST.load(session, [s for s, _ in todo])
    have = sum(1 for b in data.values() if len(b) and b["trade_date"].max() == today)
    if not todo or have < MIN_TODAY_SHARE * len(todo):
        state.next_evening_try = now + timedelta(minutes=EVENING_RETRY_MIN)
        return f"DM: today's daily bar for {have}/{len(todo)} stocks; retry in {EVENING_RETRY_MIN} min"
    p = decide(session, data, today, now)
    state.decided = True
    notifier.send(plan_message(p))
    return f"DM: plan made ({len(p.sells)} sells, {len(p.buys)} buys, {len(p.held)} held)"


# ----------------------------------------------------------------------------- reports
def day_rows(session: Session, day: date) -> list[DipTrade]:
    """For the day report: bought or sold today, plus everything still held."""
    out = []
    for r in rows(session):
        if r.entry_day == day or r.exit_day == day or r.status in HELD:
            out.append(r)
    return out


def report_lines(rs: list[DipTrade], day: date) -> list[str]:
    if not rs:
        return []
    out = ["", f"{VERSION} {NAME} (PAPER, 2 x ₹50k, held 5-10 days, fills at the open):"]
    for r in rs:
        if r.exit_day == day and r.status == "CLOSED":
            out.append(f"#{r.trade_no} {VERSION} · SOLD {r.symbol} · {_px(r.entry_price)} → "
                       f"{_px(r.exit_price)} · {r.days_held} days · net {_rs(r.net_pnl)}")
        elif r.exit_day == day:
            out.append(f"#{r.trade_no} {VERSION} · {r.symbol} · dropped (suspected split)")
        elif r.entry_day == day:
            out.append(f"#{r.trade_no} {VERSION} · BOUGHT {r.qty} {r.symbol} at {_px(r.entry_price)} · open")
        else:
            out.append(f"#{r.trade_no} {VERSION} · holding {r.symbol} since {r.entry_day:%d %b} · "
                       f"{_px(r.entry_price)} → last close {_px(r.last_close)}")
    nets = [float(r.net_pnl) for r in rs if r.exit_day == day and r.net_pnl is not None]
    if nets:
        out.append(f"{VERSION}: {len(nets)} sold today, net {_rs(sum(nets))}")
    return out


def status_text(session: Session) -> str:
    """`tradex.sh dm-paper`: every DM-2.0 PAPER trade so far and the running total."""
    allr = rows(session)
    if not allr:
        return (f"{VERSION} PAPER: no trades yet. The first plan is made after a trading day's "
                "close (from 15:50 IST).")
    lines = [f"{VERSION} {NAME} · PAPER trades so far", ""]
    for r in allr:
        if r.status == "PLANNED":
            lines.append(f"PLANNED   {r.symbol:<12} buy at the open after {r.signal_day} "
                         f"(RSI(2) {float(r.rsi2):.1f})")
        elif r.status == "NO_FILL":
            lines.append(f"NOT FILLED {r.symbol:<11} signal {r.signal_day} ({r.exit_reason})")
        elif r.status in HELD:
            lines.append(f"#{r.trade_no} HOLD {r.symbol:<12} since {r.entry_day} {r.qty} sh "
                         f"{_px(r.entry_price)} "
                         f"-> {_px(r.last_close)}" + (f"  SELL at next open ({r.exit_reason})"
                                                     if r.status == "EXITING" else ""))
        else:
            lines.append(f"#{r.trade_no} {r.status:<7} {r.symbol:<12} {r.entry_day} -> {r.exit_day} "
                         f"{_px(r.entry_price)} -> {_px(r.exit_price)} net {_rs(r.net_pnl)}")
    closed = [float(r.net_pnl) for r in allr if r.status == "CLOSED" and r.net_pnl is not None]
    wins = sum(1 for x in closed if x > 0)
    lines += ["", f"Closed: {len(closed)} trades, {wins} winners, net {_rs(sum(closed))}. "
                  "Paper only. No order was placed."]
    return "\n".join(lines)
