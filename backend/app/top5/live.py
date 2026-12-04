"""T5-1.0 live PAPER morning picks, run inside the `signals` service after the other strategies.

- 08:45-09:20: top up the NIFTY 50 stocks' and NIFTY's 5-minute candles (stock_candles) to
  yesterday, so the daily readings are current (resumable; skipped windows are already stored).
- First look from 09:21 (one minute after the 09:15 bar closes, so it never delays the 5-minute
  decisions at 09:20 / 09:25): fetch today's candles, rank exactly as the backtest does
  (engine.score_row / rank / market_block), save the picks (stock_picks, trade numbers in the
  day's YYYYMMDD-NN sequence) and send ONE plain-text message with all 5.
- One minute after every 5-minute close: re-run engine.simulate with `as_of` on each open pick
  and send an EXIT message when it closes (stop, target or the 15:00 square-off).
- The 15:05 day report lists the picks with every other strategy's trades (app/live/engine.py).

Never orders. Any error here is logged and skipped; it can't stop the other strategies.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import top5 as T
from app.core.market_time import IST, is_trading_day
from app.db.models import StockPick
from app.stocks import loader as SL
from app.stocks import store as SS
from app.top5 import engine as E

log = logging.getLogger(__name__)

PAPER = "🧪 PAPER"
TOPUP_FROM = time(8, 45)
PICK_FROM = time(9, 21)
LAST_PICK = time(14, 30)  # a service started later than this sends no picks that day
MAX_ATTEMPTS = 3          # a crashing pick is retried on the next 2 looks, then skipped for the day
HISTORY_DAYS = 150        # calendar days of 5-minute candles read for the daily readings
EXIT_LABELS = {"TARGET": "target hit", "STOP": "stop hit", "SQUARE_OFF": "15:00 square-off",
               "DATA_END": "last price before 15:00 (no 15:00 bar)"}


# ----------------------------------------------------------------------------- inputs
def vix_closes(session: Session) -> pd.Series | None:
    """India VIX daily closes (market_candles), or None."""
    try:
        from app.meanrev.data import stored_daily
        from app.services.data_quality import VIX_SYMBOL
        v = stored_daily(session, VIX_SYMBOL)
        return v if len(v) else None
    except Exception:
        log.exception("India VIX closes not read")
        return None


def vix_blocked(vix: pd.Series | None, day: date) -> bool:
    """VJ-1.0 on the trading day before `day`; missing or stale VIX blocks (project rule)."""
    from app.premium.engine import vj_blocked
    return vj_blocked(vix, day)


def universe(session: Session) -> list[tuple[str, str]]:
    return [(s, g) for s, idx, g in SS.members(session) if idx == T.STOCK_INDEX]


# ----------------------------------------------------------------------------- state
@dataclass
class Top5State:
    day: date | None = None
    topped_up: bool = False
    picked: bool = False
    attempts: int = 0
    last_check: str | None = None


def _utc(t) -> datetime | None:
    if t is None:
        return None
    ts = pd.Timestamp(t)
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts
    return ts.tz_convert("UTC").to_pydatetime()


def _hm(t) -> str:
    return pd.Timestamp(_utc(t)).tz_convert(IST).strftime("%H:%M")


def _rs(x) -> str:
    return "–" if x is None else (f"-₹{abs(float(x)):,.0f}" if float(x) < 0 else f"₹{float(x):,.0f}")


def _px(x) -> str:
    return "–" if x is None else f"₹{float(x):,.2f}"


# ----------------------------------------------------------------------------- Groww
def top_up(session: Session, client: Any, today: date, log_fn=log.info) -> int:
    """5-minute candles for NIFTY + the NIFTY 50 stocks up to yesterday (resumable)."""
    rep = SL.LoadReport()
    todo = [(SS.INDEX_SYMBOL, SL.NIFTY_GROWW)] + universe(session)
    for sym, groww in todo:
        SL.load_symbol(session, client, sym, groww, today - timedelta(days=HISTORY_DAYS),
                       today - timedelta(days=1), rep, log_fn)
    if rep.errors:
        log.warning("T5 top-up: %d errors, first: %s", len(rep.errors), rep.errors[0])
    return rep.candles


def fetch_today(session: Session, client: Any, symbol: str, groww: str, today: date) -> int:
    n = SS.save_candles(session, symbol, SL.fetch_window(client, groww, today, today))
    session.commit()
    return n


# ----------------------------------------------------------------------------- picking
@dataclass
class Morning:
    blocked: str | None
    eligible: int
    nifty_open_pct: float | None
    picks: list[E.Pick]


def choose(session: Session, today: date, vix: pd.Series | None) -> Morning:
    """Rank today's NIFTY 50 stocks from the stored candles (same functions as the backtest)."""
    start = today - timedelta(days=HISTORY_DAYS)
    nifty_d = E.daily_bars(SS.load_candles(session, SS.INDEX_SYMBOL, start, today))
    nifty_r = E.nifty_readings(nifty_d)
    cands = []
    for sym, _ in universe(session):
        df = SS.load_candles(session, sym, start, today)
        if df.empty:
            continue
        r = E.readings(E.daily_bars(df), nifty_d)
        if today in r.index:
            p = E.score_row(sym, today, r.loc[today])
            if p is not None:
                cands.append(p)
    n_open = None
    if today in nifty_r.index and pd.notna(nifty_r.loc[today, "open_move_pct"]):
        n_open = float(nifty_r.loc[today, "open_move_pct"])
    blocked = E.market_block(nifty_r, today, vix_blocked(vix, today))
    return Morning(blocked, len(cands), n_open, [] if blocked else E.rank(cands))


def next_trade_no(session: Session, day: date) -> str:
    from app.live.engine import next_trade_no as nxt
    return nxt(session, day)


def save_picks(session: Session, picks: list[E.Pick], now: datetime) -> list[StockPick]:
    rows = []
    for p in picks:
        pl = E.plan(p.ref_price, p.atr)
        row = StockPick(strategy=T.VERSION, trade_date=p.day, rank=p.rank, symbol=p.symbol,
                        points=p.points, reasons="; ".join(p.reasons)[:400], ref_price=p.ref_price,
                        atr=p.atr, stop=pl.stop, target=pl.target, qty=pl.qty, status="OPEN",
                        created_at=now)
        row.trade_no = next_trade_no(session, p.day)
        session.add(row)
        session.flush()
        rows.append(row)
    session.commit()
    return rows


def picks_message(today: date, m: Morning, rows: list[StockPick], now: datetime) -> str:
    head = f"{PAPER} · {T.VERSION} {T.NAME} · {today:%a %d %b %Y} · {_hm(now)} IST"
    nifty = (f"NIFTY at 09:20: {m.nifty_open_pct:+.2f}% vs yesterday's close"
             if m.nifty_open_pct is not None else "NIFTY at 09:20: –")
    if m.blocked:
        return "\n".join([head, f"NO PICKS today. Market filter: {m.blocked}.", nifty,
                          "Paper only. No order was placed."])
    if not rows:
        return "\n".join([head, f"NO PICKS today: no NIFTY 50 stock scored {T.MIN_POINTS}+ of "
                                f"{T.MAX_POINTS} ({m.eligible} passed the trend/gap gates).", nifty,
                          "Paper only. No order was placed."])
    lines = [head,
             "A ranked watchlist to support your own judgment, not a prediction. Earlier intraday "
             "stock setups lost money after costs; check the backtest (top5-backtest).",
             f"{nifty} · VIX filter clear · {m.eligible} stocks passed the gates", ""]
    for r in sorted(rows, key=lambda x: x.rank):
        ref = float(r.ref_price)
        lines += [f"{r.rank}) Trade #{r.trade_no} · {r.symbol} · score {r.points}/{T.MAX_POINTS}",
                  f"   Why: {r.reasons}",
                  f"   Entry zone {_px(ref)} to {_px(ref * (1 + T.ENTRY_ZONE_PCT / 100))} (don't chase "
                  f"above) · Stop {_px(r.stop)} · Target {_px(r.target)}",
                  f"   Paper size {r.qty} shares (about ₹{T.RISK:,.0f} risk) · out by 15:00", ""]
    lines += ["Paper entry = the 09:20 5-minute open; stop and target move with it. "
              "Each close is sent as 'Trade #... EXIT'.",
              "Paper trades only. No order was placed."]
    return "\n".join(lines)


def exit_message(r: StockPick) -> str:
    costs = float(r.slippage or 0) + float(r.charges or 0)
    rose = "rose" if r.exit_price is not None and r.entry_price is not None and \
        float(r.exit_price) > float(r.entry_price) else "did not rise"
    return "\n".join([
        f"{PAPER} · Trade #{r.trade_no} · EXIT · {T.VERSION} · {r.symbol}",
        f"{_hm(r.exit_time)} IST · reason: {EXIT_LABELS.get(r.exit_reason, r.exit_reason)} · {rose}",
        f"SELL {r.qty} shares · {_px(r.entry_price)} → {_px(r.exit_price)} "
        f"(with slippage {_px(r.entry_fill)} → {_px(r.exit_fill)})",
        f"P&L: gross {_rs(r.gross_pnl)} · slippage + charges {_rs(costs)} · net {_rs(r.net_pnl)}",
        "Paper trade only. No order was placed."])


def update(session: Session, row: StockPick, as_of: datetime) -> bool:
    """Re-run the backtest's exit logic on today's stored bars; True if the pick just closed."""
    df = SS.load_candles(session, row.symbol, row.trade_date, row.trade_date)
    if df.empty:
        return False
    o = E.simulate(df, row.trade_date, float(row.atr), as_of=as_of)
    if o.entry is not None and row.entry_price is None:
        ef, _ = E.fills(o)
        row.entry_time, row.entry_price, row.entry_fill = _utc(o.entry_time), o.entry, ef
        row.stop, row.target, row.qty = o.stop, o.target, o.qty
    if o.exit is None or row.status != "OPEN":
        session.commit()
        return False
    _, xf = E.fills(o)
    row.exit_time, row.exit_price, row.exit_fill, row.exit_reason = _utc(o.exit_time), o.exit, xf, o.reason
    row.gross_pnl, row.slippage, row.charges, row.net_pnl = o.gross, o.slippage, o.charges, o.net
    row.status, row.closed_at = "CLOSED", datetime.now(IST)
    session.commit()
    return True


def today_rows(session: Session, day: date) -> list[StockPick]:
    return list(session.scalars(select(StockPick).where(StockPick.trade_date == day)
                                .order_by(StockPick.rank)))


# ----------------------------------------------------------------------------- the step
def step(session: Session, client: Any, notifier: Any, state: Top5State, now: datetime) -> str:
    ist = now.astimezone(IST)
    today, t = ist.date(), ist.time()
    if not is_trading_day(today):
        return "T5: not a trading day"
    if state.day != today:
        state.__init__(day=today)
    if TOPUP_FROM <= t < PICK_FROM and not state.topped_up:
        n = top_up(session, client, today)
        state.topped_up = True
        return f"T5: candles topped up ({n:,} saved)"
    if t < PICK_FROM:
        return "T5: waiting for 09:21"

    if not state.picked:
        if today_rows(session, today):  # a restart: the picks are already out
            state.picked = True
        elif t > LAST_PICK:
            state.picked = True
            return "T5: started too late for today's picks"
        elif state.attempts >= MAX_ATTEMPTS:
            state.picked = True
            notifier.send(f"{PAPER} · {T.VERSION}: today's picks could not be made "
                          f"({MAX_ATTEMPTS} tries failed, see the signals log). NO PICKS today.")
            return "T5: gave up for today"
        else:
            state.attempts += 1
            if not state.topped_up:
                top_up(session, client, today)
                state.topped_up = True
            for sym, groww in [(SS.INDEX_SYMBOL, SL.NIFTY_GROWW)] + universe(session):
                try:
                    fetch_today(session, client, sym, groww, today)
                except Exception as exc:  # that stock is missing today; missing stays missing
                    session.rollback()
                    log.warning("T5: %s today's candles failed: %s", sym, exc)
            m = choose(session, today, vix_closes(session))
            rows = save_picks(session, m.picks, now)
            notifier.send(picks_message(today, m, rows, now))
            state.picked = True
            for r in rows:  # the 09:20 open may already be there
                update(session, r, ist)
            return f"T5: {len(rows)} picks sent" + (f" (blocked: {m.blocked})" if m.blocked else "")

    open_rows = [r for r in today_rows(session, today) if r.status == "OPEN"]
    key = f"{ist:%H:%M}"
    if not open_rows or ist.minute % 5 != 1 or state.last_check == key:
        return f"T5: {len(open_rows)} picks open"
    state.last_check = key
    closed = 0
    groww_of = dict(universe(session))
    for r in open_rows:
        try:
            fetch_today(session, client, r.symbol, groww_of.get(r.symbol, f"NSE-{r.symbol}"), today)
            if update(session, r, ist):
                notifier.send(exit_message(r))
                closed += 1
        except Exception as exc:
            session.rollback()
            log.warning("T5: %s update failed: %s", r.symbol, exc)
    return f"T5: {closed} closed, {len(open_rows) - closed} open"


# ----------------------------------------------------------------------------- day report
def report_lines(rows: list[StockPick]) -> list[str]:
    """The picks' part of the ONE day report."""
    if not rows:
        return []
    out = ["", f"{T.VERSION} {T.NAME} (PAPER longs, 09:20 → stop / target / 15:00):"]
    for r in sorted(rows, key=lambda x: x.rank):
        if r.exit_price is not None:
            move = (float(r.exit_price) / float(r.entry_price) - 1) * 100
            out.append(f"#{r.trade_no} {T.VERSION} · {r.rank}) {r.symbol} · {_px(r.entry_price)} → "
                       f"{_px(r.exit_price)} ({move:+.2f}%, {EXIT_LABELS.get(r.exit_reason, r.exit_reason)})"
                       f" · net {_rs(r.net_pnl)}")
        else:
            out.append(f"#{r.trade_no} {T.VERSION} · {r.rank}) {r.symbol} · entry "
                       f"{_px(r.entry_price)} · still OPEN")
    nets = [float(r.net_pnl) for r in rows if r.net_pnl is not None]
    rose = sum(1 for r in rows if r.exit_price is not None and r.entry_price is not None
               and float(r.exit_price) > float(r.entry_price))
    out.append(f"{T.VERSION}: {len(rows)} picks, {rose} rose, net {_rs(sum(nets))}")
    return out
