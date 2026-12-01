"""SL-1.0 live sampler (rules in __init__): reads Groww quotes, stores quote_samples rows.

Runs inside the `signals` service after each minute's step. Anything that goes wrong here is
logged and skipped; it must never stop or delay the PAPER signals. Quotes only, never orders.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import slippage as R
from app.core.market_time import IST, is_trading_day
from app.db.models import MinuteCandle, QuoteSample, SignalTrade
from app.ema921 import loader as L
from app.ema921 import store as S

log = logging.getLogger(__name__)


def _num(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None  # NaN -> None


def _qty(v: Any) -> int | None:
    x = _num(v)
    return int(x) if x is not None else None


def parse_quote(q: dict) -> dict:
    """ltp / bid / ask and their sizes from a get_quote payload. Missing values stay None.
    Size fields are NOT_VERIFIED: bid_quantity / offer_quantity, else the top row of depth."""
    q = q or {}
    depth = q.get("depth") or {}
    top_buy = (depth.get("buy") or [{}])[0] if isinstance(depth, dict) else {}
    top_sell = (depth.get("sell") or [{}])[0] if isinstance(depth, dict) else {}
    bid = _num(q.get("bid_price")) or _num((top_buy or {}).get("price"))
    ask = _num(q.get("offer_price")) or _num((top_sell or {}).get("price"))
    return {
        "ltp": _num(q.get("last_price")),
        "bid": bid if bid and bid > 0 else None,
        "ask": ask if ask and ask > 0 else None,
        "bid_qty": _qty(q.get("bid_quantity")) or _qty((top_buy or {}).get("quantity")),
        "ask_qty": _qty(q.get("offer_quantity")) or _qty((top_sell or {}).get("quantity")),
    }


def option_map(instruments: pd.DataFrame, today: date) -> pd.DataFrame:
    """NIFTY options listed today: groww_symbol, trading_symbol, expiry, strike, option_type."""
    df = instruments
    df = df[(df["exchange"] == "NSE") & (df["segment"] == "FNO")
            & (df["underlying_symbol"] == R.UNDERLYING)
            & (df["instrument_type"].isin(["CE", "PE"]))].copy()
    df["expiry"] = pd.to_datetime(df["expiry_date"], errors="coerce").dt.date
    parsed = df["groww_symbol"].map(lambda g: (L.parse_contract(g) or (None, None))[0])
    listed = pd.to_numeric(df["strike_price"], errors="coerce") if "strike_price" in df else parsed
    df["strike"] = listed.fillna(parsed).astype(float)
    df = df[df["expiry"] >= today]
    return df[["groww_symbol", "trading_symbol", "expiry", "strike", "instrument_type"]] \
        .rename(columns={"instrument_type": "option_type"}).reset_index(drop=True)


def sample_strikes(spot: float) -> list[float]:
    atm = round(spot / R.STRIKE_STEP) * R.STRIKE_STEP
    out = {float(atm)}
    for off in R.OFFSETS:
        out |= {float(atm + off), float(atm - off)}
    return sorted(out)


def is_sample_minute(ist: datetime) -> bool:
    t = ist.time()
    return R.SAMPLE_FROM <= t <= R.SAMPLE_TO and ist.minute % R.SAMPLE_EVERY_MIN == 0


@dataclass
class SamplerState:
    day: date | None = None
    options: pd.DataFrame | None = None
    sampled: set = field(default_factory=set)  # IST minutes already sampled


def _last_spot(session: Session, day: date) -> float | None:
    row = session.execute(select(MinuteCandle.close).where(
        MinuteCandle.groww_symbol == S.SPOT_SYMBOL, MinuteCandle.trade_date == day)
        .order_by(MinuteCandle.candle_time.desc()).limit(1)).first()
    return float(row[0]) if row and row[0] is not None else None


def _quote(client: Any, trading_symbol: str) -> dict:
    return parse_quote(client.get_quote(exchange="NSE", segment="FNO", trading_symbol=trading_symbol))


def _utc(t) -> pd.Timestamp:
    ts = pd.Timestamp(t)
    return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")


def record_events(session: Session, client: Any, state: SamplerState, now: datetime) -> int:
    """Quote every PAPER entry / exit of today not yet read, if it is still fresh."""
    day = now.astimezone(IST).date()
    done = {(n, k) for n, k in session.execute(select(QuoteSample.trade_no, QuoteSample.kind).where(
        QuoteSample.at >= now - timedelta(days=1), QuoteSample.kind.in_(("ENTRY", "EXIT"))))}
    trades = session.scalars(select(SignalTrade).where(SignalTrade.trade_date == day))
    fresh = pd.Timestamp(now) - pd.Timedelta(minutes=R.EVENT_MAX_AGE_MIN)
    n = 0
    for t in trades:
        events = [("ENTRY", t.entry_time, t.entry_price, t.side)]
        if t.exit_time is not None:
            events.append(("EXIT", t.exit_time, t.exit_price, "SELL" if t.side == "BUY" else "BUY"))
        for kind, when, ref, side in events:
            if (t.trade_no, kind) in done or when is None or _utc(when) < fresh:
                continue
            ts = _trading_symbol(state, t.groww_symbol)
            if ts is None:
                log.warning("SL-1.0: no trading symbol for %s, not quoted", t.groww_symbol)
                continue
            q = _quote(client, ts)
            session.add(QuoteSample(at=now, kind=kind, trade_no=t.trade_no, strategy=t.strategy,
                                    side=side, groww_symbol=t.groww_symbol, trading_symbol=ts,
                                    option_type=t.option_type, strike=t.strike, expiry_date=t.expiry_date,
                                    spot=_last_spot(session, day), ref_price=ref,
                                    lot_size=t.lot_size, **q))
            n += 1
    session.commit()
    return n


def _trading_symbol(state: SamplerState, groww_symbol: str) -> str | None:
    if state.options is None or state.options.empty:
        return None
    hit = state.options[state.options["groww_symbol"] == groww_symbol]
    return str(hit["trading_symbol"].iloc[0]) if len(hit) else None


def record_samples(session: Session, client: Any, state: SamplerState, now: datetime) -> int:
    ist = now.astimezone(IST)
    key = ist.replace(second=0, microsecond=0)
    if not is_sample_minute(ist) or key in state.sampled or state.options is None:
        return 0
    state.sampled.add(key)
    spot = _last_spot(session, ist.date())
    if spot is None or state.options.empty:
        return 0
    opts = state.options
    expiry = opts["expiry"].min()
    near = opts[opts["expiry"] == expiry]
    lot = S.UNDERLYINGS[S.UNDERLYING][0]
    n = 0
    for k in sample_strikes(spot):
        for ot in ("CE", "PE"):
            hit = near[(near["strike"] == k) & (near["option_type"] == ot)]
            if hit.empty:
                continue
            r = hit.iloc[0]
            q = _quote(client, str(r["trading_symbol"]))
            session.add(QuoteSample(at=now, kind="SAMPLE", groww_symbol=str(r["groww_symbol"]),
                                    trading_symbol=str(r["trading_symbol"]), option_type=ot,
                                    strike=k, expiry_date=expiry, spot=spot, lot_size=lot, **q))
            n += 1
    session.commit()
    return n


def step(session: Session, client: Any, state: SamplerState, now: datetime) -> str:
    """One look: fresh PAPER entries/exits first (time matters), then the 15-minute sample."""
    ist = now.astimezone(IST)
    if not is_trading_day(ist.date()):
        return "SL-1.0: closed"
    if state.day != ist.date():
        state.__init__(day=ist.date())
    if state.options is None:
        state.options = option_map(client.get_all_instruments(), ist.date())
    e = record_events(session, client, state, now)
    s = record_samples(session, client, state, now)
    return f"SL-1.0: {e} trade quotes, {s} sample quotes"
