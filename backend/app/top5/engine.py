"""T5-1.0 engine: daily bars from 5-minute candles, the 09:20 readings, points and ranking,
the market filter, and each pick's intraday exit (rules in __init__).

The same functions serve the backtest (every day) and the live PAPER pick (one day, `as_of`:
only bars that have closed by then are used for exits). Missing values stay NaN; a stock with a
missing reading is not eligible (never treated as zero).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

from app import top5 as T
from app.dipbuy.engine import rsi_wilder
from app.stocks import engine as SE
from app.stocks import rules as SR

BAR = timedelta(minutes=5)


# ----------------------------------------------------------------------------- daily bars
def daily_bars(df: pd.DataFrame) -> pd.DataFrame:
    """5-minute candles (IST index, `day` column) -> one row per day with data:
    open/high/low/close/volume and the 09:15 bar's open/close/volume (NaN if that bar is missing)."""
    if df is None or df.empty:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume",
                                     "b1_open", "b1_close", "b1_vol"])
    t = np.array([x.time() for x in df.index])
    g = df.groupby("day", sort=True)
    out = pd.DataFrame(index=pd.Index(sorted(df["day"].unique()), name="day"))
    out["high"] = g["high"].max()
    out["low"] = g["low"].min()
    out["close"] = g["close"].last()
    out["volume"] = g["volume"].sum(min_count=1)
    first = df[t == T.OPEN_BAR].groupby("day")
    out["b1_open"] = first["open"].first()
    out["b1_close"] = first["close"].first()
    out["b1_vol"] = first["volume"].first()
    out["open"] = out["b1_open"]
    return out


def _atr(d: pd.DataFrame, n: int) -> pd.Series:
    pc = d["close"].shift(1)
    tr = pd.concat([d["high"] - d["low"], (d["high"] - pc).abs(), (d["low"] - pc).abs()],
                   axis=1).max(axis=1, skipna=False)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def readings(daily: pd.DataFrame, nifty: pd.DataFrame) -> pd.DataFrame:
    """Row d = everything known at 09:20 on day d (daily readings up to d-1, day d's 09:15 bar).
    `nifty` is NIFTY's daily_bars()."""
    d = daily.copy()
    c = d["close"]
    r = pd.DataFrame(index=d.index)
    r["prev_close"] = c.shift(1)
    r["n_closes"] = c.notna().cumsum().shift(1)
    r["sma20"] = c.rolling(T.SMA_FAST, min_periods=T.SMA_FAST).mean().shift(1)
    r["sma50"] = c.rolling(T.SMA_SLOW, min_periods=T.SMA_SLOW).mean().shift(1)
    r["rsi2"] = rsi_wilder(c, T.RSI_SHORT).shift(1)
    r["rsi14"] = rsi_wilder(c, T.RSI_LONG).shift(1)
    r["atr"] = _atr(d, T.ATR_N).shift(1)
    r["chg3_pct"] = (c.shift(1) / c.shift(4) - 1) * 100
    r["ret20_pct"] = (c.shift(1) / c.shift(1 + T.RS_DAYS) - 1) * 100
    r["gap_pct"] = (d["b1_open"] / r["prev_close"] - 1) * 100
    r["open_move_pct"] = (d["b1_close"] / r["prev_close"] - 1) * 100
    base = d["b1_vol"].shift(1).rolling(T.RVOL_DAYS, min_periods=T.RVOL_MIN_DAYS).mean()
    r["rvol"] = d["b1_vol"] / base.where(base > 0)
    r["green"] = (d["b1_close"] > d["b1_open"]).where(d["b1_close"].notna() & d["b1_open"].notna())
    lo, hi = T.SPLIT_GUARD
    ratio = c / c.shift(1)
    bad = ((ratio < lo) | (ratio > hi)).astype(float)
    r["split_recent"] = bad.rolling(T.WARMUP_DAYS, min_periods=1).max().shift(1).fillna(0) > 0
    gap_ratio = d["b1_open"] / r["prev_close"]
    r["split_today"] = (gap_ratio < lo) | (gap_ratio > hi)

    if nifty is not None and len(nifty):
        nr = nifty_readings(nifty).reindex(d.index)
        r["n_ret20_pct"] = nr["ret20_pct"]
        r["n_open_move_pct"] = nr["open_move_pct"]
    else:
        r["n_ret20_pct"] = r["n_open_move_pct"] = np.nan
    r["rs20_pct"] = r["ret20_pct"] - r["n_ret20_pct"]
    r["rs_open_pct"] = r["open_move_pct"] - r["n_open_move_pct"]
    return r


def nifty_readings(nifty: pd.DataFrame) -> pd.DataFrame:
    c = nifty["close"]
    r = pd.DataFrame(index=nifty.index)
    r["prev_close"] = c.shift(1)
    r["prev_day_pct"] = (c.shift(1) / c.shift(2) - 1) * 100
    r["ret20_pct"] = (c.shift(1) / c.shift(1 + T.RS_DAYS) - 1) * 100
    r["open_move_pct"] = (nifty["b1_close"] / r["prev_close"] - 1) * 100
    return r


# ----------------------------------------------------------------------------- points
NEEDED = ("prev_close", "sma20", "sma50", "rsi2", "rsi14", "atr", "chg3_pct", "rs20_pct",
          "gap_pct", "rs_open_pct", "rvol", "green")


@dataclass
class Pick:
    symbol: str
    day: date
    points: int
    rs_open_pct: float
    reasons: list[str]
    prev_close: float
    ref_price: float  # 09:15 bar close: the price known at 09:20
    atr: float
    rank: int = 0


def score_row(symbol: str, day: date, row: pd.Series) -> Pick | None:
    """Points for one stock on one day, or None when a gate fails (T6) or a reading is missing."""
    for k in NEEDED:
        v = row.get(k)
        if v is None or (isinstance(v, float) and not math.isfinite(v)) or pd.isna(v):
            return None
    if row["n_closes"] < T.WARMUP_DAYS or bool(row["split_recent"]) or bool(row["split_today"]):
        return None
    pc = float(row["prev_close"])
    if not pc > float(row["sma50"]) or abs(float(row["gap_pct"])) > T.MAX_GAP_PCT:
        return None
    pts, why = 0, []
    if pc > row["sma20"]:
        pts += 1
        why.append("above its 20 and 50-day averages")
    else:
        why.append("above its 50-day average")
    if row["rsi2"] < T.RSI2_DIP:
        pts += 2
        why.append(f"dip: RSI(2) {row['rsi2']:.0f}")
    elif row["rsi14"] < T.RSI14_DIP or row["chg3_pct"] <= T.FALL3_PCT:
        pts += 1
        why.append(f"pullback: RSI(14) {row['rsi14']:.0f}, 3-day {row['chg3_pct']:+.1f}%")
    if row["rs20_pct"] > 0:
        pts += 1
        why.append(f"beat NIFTY by {row['rs20_pct']:.1f}% over 20 days")
    if row["rvol"] >= T.RVOL_MIN:
        pts += 1
        why.append(f"opening volume {row['rvol']:.1f}x usual")
    if row["rs_open_pct"] > 0:
        pts += 1
        why.append(f"stronger than NIFTY at the open by {row['rs_open_pct']:.2f}%")
    if bool(row["green"]):
        pts += 1
        why.append("first 5 minutes green")
    ref = pc * (1 + float(row["open_move_pct"]) / 100)
    return Pick(symbol, day, pts, float(row["rs_open_pct"]), why, pc, ref, float(row["atr"]))


def rank(cands: list[Pick]) -> list[Pick]:
    """Stocks with at least MIN_POINTS, best first; the top TOP_N get rank 1..N."""
    ok = sorted((p for p in cands if p.points >= T.MIN_POINTS),
                key=lambda p: (-p.points, -p.rs_open_pct, p.symbol))[:T.TOP_N]
    for i, p in enumerate(ok, 1):
        p.rank = i
    return ok


def market_block(nifty_r: pd.DataFrame, day: date, vix_blocked: bool) -> str | None:
    """T8: the reason there are no picks today, or None when the market filter is clear."""
    if vix_blocked:
        return "VIX filter (VJ-1.0 jump, or VIX data missing/stale)"
    if day not in nifty_r.index:
        return "NIFTY's 09:15 bar is missing"
    row = nifty_r.loc[day]
    if pd.isna(row["open_move_pct"]):
        return "NIFTY's 09:15 bar is missing"
    if pd.notna(row["prev_day_pct"]) and row["prev_day_pct"] <= T.NIFTY_DAY_FALL_PCT:
        return f"NIFTY fell {row['prev_day_pct']:.1f}% yesterday"
    if row["open_move_pct"] <= T.NIFTY_OPEN_FALL_PCT:
        return f"NIFTY is {row['open_move_pct']:.1f}% at 09:20"
    return None


# ----------------------------------------------------------------------------- the trade
@dataclass
class Plan:
    entry_ref: float
    stop: float
    target: float
    qty: int


def plan(entry: float, atr: float) -> Plan:
    """T9/T10 from an entry price and the daily ATR."""
    dist = T.STOP_ATR_MULT * atr
    dist = min(max(dist, entry * T.MIN_STOP_PCT / 100), entry * T.MAX_STOP_PCT / 100)
    qty = int(min(T.RISK / dist, T.MAX_POSITION / entry)) if dist > 0 and entry > 0 else 0
    return Plan(entry, entry - dist, entry + T.TARGET_R * dist, qty)


@dataclass
class Outcome:
    entry_time: datetime | None = None
    entry: float | None = None     # 09:20 bar open (raw)
    stop: float | None = None
    target: float | None = None
    qty: int = 0
    exit_time: datetime | None = None
    exit: float | None = None      # raw
    reason: str | None = None      # TARGET / STOP / SQUARE_OFF / DATA_END / NO_ENTRY
    close_1500: float | None = None  # 15:00 bar open: the "did it rise today" price
    gross: float | None = None
    slippage: float | None = None
    charges: float | None = None
    net: float | None = None
    net_2x: float | None = None


def _bar_start(idx) -> np.ndarray:
    return np.array([x.time() for x in idx])


def simulate(bars: pd.DataFrame, day: date, atr: float, as_of: datetime | None = None,
             slip_mult: float = 1.0) -> Outcome:
    """One pick's day from its 5-minute bars (IST index). With `as_of`, only bars that have
    closed by then count for the exit; the entry bar only needs to have started (its open)."""
    o = Outcome()
    day_bars = bars[bars["day"] == day] if "day" in bars else bars
    t = _bar_start(day_bars.index)
    if as_of is not None:
        as_of = pd.Timestamp(as_of)
    entry_rows = day_bars[t == T.ENTRY_BAR]
    if entry_rows.empty or pd.isna(entry_rows["open"].iloc[0]):
        o.reason = "NO_ENTRY"
        return o
    o.entry_time = entry_rows.index[0].to_pydatetime()
    o.entry = float(entry_rows["open"].iloc[0])
    p = plan(o.entry, atr)
    o.stop, o.target, o.qty = p.stop, p.target, p.qty
    after = day_bars[(t >= T.ENTRY_BAR)]
    ta = _bar_start(after.index)
    for i, (ts, b) in enumerate(after.iterrows()):
        bar_t = ta[i]
        if bar_t >= T.SQUARE_OFF:
            if as_of is not None and ts > as_of:
                break  # the 15:00 bar has not started yet
            if pd.notna(b["open"]):
                o.exit_time, o.exit, o.reason = ts.to_pydatetime(), float(b["open"]), "SQUARE_OFF"
                o.close_1500 = float(b["open"])
            break
        if as_of is not None and ts + BAR > as_of:
            break  # bar still open
        lo, hi, op = b["low"], b["high"], b["open"]
        if pd.isna(lo) or pd.isna(hi):
            continue
        if lo <= p.stop:
            px = float(op) if pd.notna(op) and op < p.stop else p.stop
            o.exit_time, o.exit, o.reason = (ts + BAR).to_pydatetime(), px, "STOP"
            break
        if hi >= p.target:
            px = float(op) if pd.notna(op) and op > p.target else p.target
            o.exit_time, o.exit, o.reason = (ts + BAR).to_pydatetime(), px, "TARGET"
            break
    sq = day_bars[t == T.SQUARE_OFF]
    if o.close_1500 is None and not sq.empty and pd.notna(sq["open"].iloc[0]) \
            and (as_of is None or sq.index[0] <= as_of):
        o.close_1500 = float(sq["open"].iloc[0])
    if o.exit is None and as_of is None:
        # whole day known but no 15:00 bar: last close before it (marked)
        before = day_bars[(t >= T.ENTRY_BAR) & (t < T.SQUARE_OFF)]["close"].dropna()
        if len(before):
            o.exit_time = (before.index[-1] + BAR).to_pydatetime()
            o.exit, o.reason = float(before.iloc[-1]), "DATA_END"
    if o.exit is not None:
        _price(o, slip_mult)
    return o


def _price(o: Outcome, slip_mult: float = 1.0) -> None:
    def pnl(mult: float) -> tuple[float, float, float, float]:
        s = SR.SLIPPAGE_PCT / 100 * mult
        ef, xf = o.entry * (1 + s), o.exit * (1 - s)
        gross = (o.exit - o.entry) * o.qty
        after = (xf - ef) * o.qty
        ch = SE.charges(ef * o.qty, xf * o.qty)
        return gross, gross - after, ch, after - ch
    o.gross, o.slippage, o.charges, o.net = pnl(slip_mult)
    o.net_2x = pnl(2 * slip_mult)[3]


def fills(o: Outcome) -> tuple[float | None, float | None]:
    s = SR.SLIPPAGE_PCT / 100
    ef = None if o.entry is None else o.entry * (1 + s)
    xf = None if o.exit is None else o.exit * (1 - s)
    return ef, xf


# ----------------------------------------------------------------------------- backtest
@dataclass
class DayResult:
    day: date
    blocked: str | None
    eligible: int
    picks: list[Pick] = field(default_factory=list)
    outcomes: list[Outcome] = field(default_factory=list)
    all_returns: list[float] = field(default_factory=list)       # every stock with prices, %
    eligible_returns: list[float] = field(default_factory=list)  # stocks past the T6 gates, %


def day_returns(df: pd.DataFrame) -> pd.Series:
    """Per day: 09:20 bar open -> 15:00 bar open, % (the 'did it rise today' measure)."""
    t = _bar_start(df.index)
    a = df[t == T.ENTRY_BAR].groupby("day")["open"].first()
    b = df[t == T.SQUARE_OFF].groupby("day")["open"].first()
    x = (b / a.where(a > 0) - 1) * 100
    return x.dropna()


def backtest(stocks: dict[str, pd.DataFrame], nifty_5m: pd.DataFrame,
             vix_blocked, log=print) -> list[DayResult]:
    """Every NIFTY trading day: rank, pick, simulate. `vix_blocked(day) -> bool`."""
    nifty_d = daily_bars(nifty_5m)
    nifty_r = nifty_readings(nifty_d)
    per_stock = {}
    for i, (sym, df) in enumerate(stocks.items(), 1):
        if df.empty:
            continue
        per_stock[sym] = (dict(tuple(df.groupby("day"))), readings(daily_bars(df), nifty_d),
                          day_returns(df).to_dict())
        if i % 10 == 0:
            log(f"  {i}/{len(stocks)} stocks read")
    out: list[DayResult] = []
    for day in nifty_d.index:
        cands = []
        for sym, (_, r, _) in per_stock.items():
            if day in r.index:
                p = score_row(sym, day, r.loc[day])
                if p is not None:
                    cands.append(p)
        if not cands:
            continue  # warm-up, or no stock data that day
        blocked = market_block(nifty_r, day, vix_blocked(day))
        res = DayResult(day, blocked, len(cands))
        res.all_returns = [rets[day] for _, _, rets in per_stock.values() if day in rets]
        res.eligible_returns = [per_stock[p.symbol][2][day] for p in cands
                                if day in per_stock[p.symbol][2]]
        if blocked is None:
            res.picks = rank(cands)
            for p in res.picks:
                res.outcomes.append(simulate(per_stock[p.symbol][0][day], day, p.atr))
        out.append(res)
    return out
