"""DM-1.0 daily bars: save (upsert) and load. Missing values stay NULL / NaN."""

from __future__ import annotations

from datetime import date

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.core.market_time import to_ist
from app.db.models import DailyBar


def save(session: Session, symbol: str, candles: list) -> int:
    ins = pg_insert if session.get_bind().dialect.name == "postgresql" else sqlite_insert
    rows = {}
    for c in candles:
        d = to_ist(c.time).date()
        rows[d] = dict(symbol=symbol, trade_date=d, open=c.open, high=c.high, low=c.low,
                       close=c.close, volume=c.volume)
    for r in rows.values():
        stmt = ins(DailyBar).values(**r)
        session.execute(stmt.on_conflict_do_update(
            index_elements=["symbol", "trade_date"],
            set_={k: r[k] for k in ("open", "high", "low", "close", "volume")}))
    return len(rows)


def last_day(session: Session, symbol: str) -> date | None:
    return session.scalar(select(func.max(DailyBar.trade_date)).where(DailyBar.symbol == symbol))


def load(session: Session, symbols: list[str] | None = None) -> dict[str, pd.DataFrame]:
    q = select(DailyBar.symbol, DailyBar.trade_date, DailyBar.open, DailyBar.close)
    if symbols:
        q = q.where(DailyBar.symbol.in_(symbols))
    df = pd.DataFrame(session.execute(q).all(), columns=["symbol", "trade_date", "open", "close"])
    for c in ("open", "close"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return {s: g.drop(columns="symbol").sort_values("trade_date").reset_index(drop=True)
            for s, g in df.groupby("symbol")}
