"""DM-1.0 loader: Groww 1-day candles for NIFTY 50 members and NIFTYBEES. Read-only, resumable:
each symbol continues from its last stored day (the latest day is fetched again)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app import dipbuy as D
from app.core.market_time import session_bounds, to_ist
from app.dipbuy import store as ST
from app.providers.groww import parse_candles

WINDOW_DAYS = 180  # Groww's documented maximum range for 1-day candles


@dataclass
class LoadReport:
    symbols: int = 0
    candles: int = 0
    first_day: dict[str, date] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


def fetch(client: Any, groww_symbol: str, start: date, end: date) -> list:
    out = []
    ws = start
    while ws <= end:
        we = min(ws + timedelta(days=WINDOW_DAYS - 1), end)
        payload = client.get_historical_candles(
            exchange="NSE", segment="CASH", groww_symbol=groww_symbol,
            start_time=to_ist(session_bounds(ws)[0]).strftime("%Y-%m-%d %H:%M:%S"),
            end_time=to_ist(session_bounds(we)[1]).strftime("%Y-%m-%d %H:%M:%S"),
            candle_interval="1day")
        out += parse_candles(payload or {}, "1d")
        ws = we + timedelta(days=1)
    return out


def load_symbol(session: Session, client: Any, symbol: str, groww_symbol: str, end: date,
                rep: LoadReport) -> None:
    start = ST.last_day(session, symbol) or D.DATA_START
    try:
        candles = fetch(client, groww_symbol, start, end)
    except Exception as exc:  # recorded; the next run continues from the last stored day
        rep.errors.append(f"{symbol}: {str(exc)[:200]}")
        session.rollback()
        return
    rep.candles += ST.save(session, symbol, candles)
    session.commit()
    if candles:
        rep.first_day[symbol] = min(to_ist(c.time).date() for c in candles)


def load_all(session: Session, client: Any, todo: list[tuple[str, str]], end: date,
             log: Callable[[str], None] = print) -> LoadReport:
    rep = LoadReport()
    for i, (sym, groww) in enumerate(todo, 1):
        load_symbol(session, client, sym, groww, end, rep)
        rep.symbols += 1
        log(f"  {i}/{len(todo)} {sym} done ({rep.candles:,} daily candles so far)")
    return rep
