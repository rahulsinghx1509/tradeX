"""DM-1.0 engine: indicators, the daily portfolio walk, and scoring (rules in __init__)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd

from app import dipbuy as D
from app.dipbuy import costs as C


@dataclass
class Trade:
    symbol: str
    signal_day: date
    entry_day: date
    exit_day: date
    qty: int
    entry: float      # raw open
    exit: float       # raw open
    rsi2: float
    days_held: int
    reason: str       # SMA5 / TIME
    gross: float      # ₹, raw opens
    slip: float       # ₹ at 1x
    charges: float    # ₹
    net: float        # ₹ at 1x
    net_2x: float


@dataclass
class Result:
    trades: list[Trade] = field(default_factory=list)
    suspects: list[tuple[str, date, float]] = field(default_factory=list)
    dropped: int = 0          # trades held across a SUSPECT day (never priced)
    no_fill: int = 0          # signals whose next open was missing
    full_days: int = 0        # signals skipped: every slot in use
    days: int = 0


# ----------------------------------------------------------------------------- indicators
def rsi_wilder(close: pd.Series, n: int = D.RSI_LEN) -> pd.Series:
    d = close.diff()
    up, dn = d.clip(lower=0), -d.clip(upper=0)
    au = up.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    ad = dn.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = au / ad
    out = 100 - 100 / (1 + rs)
    out[(ad == 0) & au.notna()] = 100.0
    return out


def segments(bars: pd.DataFrame) -> tuple[pd.Series, list[tuple[date, float]]]:
    """Segment number per row: a SUSPECT day (close / previous close outside the guard) starts a
    new segment, so indicators never mix pre- and post-split prices."""
    ratio = bars["close"] / bars["close"].shift(1)
    lo, hi = D.SPLIT_GUARD
    sus = (ratio < lo) | (ratio > hi)
    seg = sus.cumsum()
    return seg, [(d, float(r)) for d, r, s in zip(bars["trade_date"], ratio, sus, strict=True) if s]


def indicators(bars: pd.DataFrame, rsi_below: float = D.RSI_BELOW
               ) -> tuple[pd.DataFrame, list[tuple[date, float]]]:
    """bars: trade_date, open, close (one symbol, sorted). Adds seg, sma200, sma5, rsi2."""
    b = bars.sort_values("trade_date").reset_index(drop=True).copy()
    b["seg"], sus = segments(b)
    g = b.groupby("seg")["close"]
    b["sma200"] = g.transform(lambda s: s.rolling(D.SMA_LONG, min_periods=D.SMA_LONG).mean())
    b["sma5"] = g.transform(lambda s: s.rolling(D.SMA_EXIT, min_periods=D.SMA_EXIT).mean())
    b["rsi2"] = g.transform(rsi_wilder)
    b["signal"] = (b["close"] > b["sma200"]) & (b["rsi2"] < rsi_below)
    b["exit_ok"] = b["close"] > b["sma5"]
    return b, sus


# ----------------------------------------------------------------------------- the walk
def _price_trade(sym: str, sig: date, ent: date, ex: date, qty: int, po: float, px: float,
                 rsi: float, held: int, reason: str, etf: bool) -> Trade:
    gross = (px - po) * qty
    buy_v, sell_v = po * qty, px * qty
    slip = (buy_v + sell_v) * D.SLIP_PCT
    ch = C.round_trip(buy_v * (1 + D.SLIP_PCT), sell_v * (1 - D.SLIP_PCT), ex, etf)
    return Trade(sym, sig, ent, ex, qty, po, px, rsi, held, reason, round(gross, 2), round(slip, 2),
                 ch, round(gross - slip - ch, 2), round(gross - 2 * slip - ch, 2))


def run(data: dict[str, pd.DataFrame], slots: int, slot_rupees: float, etf: bool = False,
        rsi_below: float = D.RSI_BELOW, hold_min: int = 0, hold_max: int = D.HOLD_MAX,
        entry_ok: dict[date, bool] | None = None) -> Result:
    """Walk every trading day. data: symbol -> daily bars (trade_date, open, close).
    DM-1.0 defaults; DM-2.0 passes rsi_below=5, hold_min=5, hold_max=10 (the SMA5 exit only counts
    once the position has been held hold_min days). entry_ok (DM-2.1 market filter): a signal on
    day d counts only if entry_ok.get(d) is True (a missing day blocks)."""
    res = Result()
    prepared: dict[str, pd.DataFrame] = {}
    for sym, bars in data.items():
        if bars is None or bars.empty:
            continue
        b, sus = indicators(bars, rsi_below)
        res.suspects += [(sym, d, r) for d, r in sus]
        prepared[sym] = b.set_index("trade_date")
    if not prepared:
        return res
    days = sorted(set().union(*[set(b.index) for b in prepared.values()]))
    res.days = len(days)
    held: dict[str, dict] = {}       # symbol -> open position
    pending_exit: set[str] = set()   # exit at today's open
    pending_entry: list[tuple[float, str, date]] = []  # (rsi2, symbol, signal day)
    for day in days:
        # 1. exits fill at today's open (frees slots first)
        for sym in sorted(pending_exit):
            pos = held[sym]
            b = prepared[sym]
            row = b.loc[day] if day in b.index else None
            if row is None or pd.isna(row["open"]):
                continue  # no open today: try the next day the symbol trades
            if row["seg"] != pos["seg"]:
                res.dropped += 1  # held across a suspected split: never priced
            else:
                res.trades.append(_price_trade(sym, pos["sig"], pos["day"], day, pos["qty"], pos["px"],
                                               float(row["open"]), pos["rsi"], pos["n"], pos["why"], etf))
            del held[sym]
        pending_exit = {s for s in pending_exit if s in held}
        # 2. entries at today's open, best (lowest RSI2) first
        for rsi, sym, sig in sorted(pending_entry):
            if len(held) >= slots:
                res.full_days += 1
                continue
            b = prepared[sym]
            row = b.loc[day] if day in b.index else None
            if row is None or pd.isna(row["open"]) or row["open"] <= 0:
                res.no_fill += 1
                continue
            qty = int(slot_rupees // float(row["open"]))
            if qty <= 0:
                continue
            held[sym] = {"day": day, "sig": sig, "px": float(row["open"]), "qty": qty, "rsi": rsi,
                         "n": 0, "seg": row["seg"], "why": ""}
        pending_entry = []
        # 3. after the close: exit checks for held positions, then new signals
        for sym, pos in held.items():
            b = prepared[sym]
            if day not in b.index or pd.isna(b.loc[day, "close"]):
                continue
            pos["n"] += 1
            row = b.loc[day]
            if row["seg"] != pos["seg"]:
                pending_exit.add(sym)  # suspected split: get out, trade is dropped
                pos["why"] = "SPLIT"
            elif bool(row["exit_ok"]) and pos["n"] >= hold_min:
                pending_exit.add(sym)
                pos["why"] = "SMA5"
            elif pos["n"] >= hold_max:
                pending_exit.add(sym)
                pos["why"] = "TIME"
        if entry_ok is not None and not entry_ok.get(day, False):
            continue  # market filter: no new buys after this close
        for sym, b in prepared.items():
            if sym in held or day not in b.index:
                continue
            row = b.loc[day]
            if bool(row["signal"]):
                pending_entry.append((float(row["rsi2"]), sym, day))
    return res


def market_ok(nifty: pd.DataFrame | None) -> dict[date, bool]:
    """DM-2.1 R1: {day: NIFTY close > its 200-day average}; days without 200 closes are False."""
    if nifty is None or nifty.empty:
        return {}
    b = nifty.dropna(subset=["close"]).sort_values("trade_date")
    sma = b["close"].rolling(D.SMA_LONG, min_periods=D.SMA_LONG).mean()
    return {d: bool(c > m) for d, c, m in zip(b["trade_date"], b["close"], sma, strict=True) if pd.notna(m)}


# ----------------------------------------------------------------------------- scoring
def to_frame(trades: list[Trade]) -> pd.DataFrame:
    return pd.DataFrame([t.__dict__ for t in trades])


def pf(x: pd.Series) -> float:
    loss = -x[x < 0].sum()
    return float(x[x > 0].sum() / loss) if loss > 0 else (math.inf if (x > 0).any() else 0.0)


def max_dd(x: pd.Series) -> float:
    eq = D.ACCOUNT + x.cumsum().to_numpy()
    peak = np.maximum.accumulate(np.concatenate([[D.ACCOUNT], eq]))[1:]
    return float((peak - eq).max()) if len(eq) else 0.0


def summarize(trades: list[Trade]) -> dict:
    if not trades:
        return {"trades": 0, "verdict": "FAIL", "checks": {"trades": False}}
    df = to_frame(trades).sort_values(["exit_day", "symbol"])
    net = df["net"].reset_index(drop=True)
    ex = pd.to_datetime(df["exit_day"])
    years = df.groupby(ex.dt.year)["net"].sum()
    months = df.groupby(ex.dt.to_period("M"))["net"].sum()
    without = net.sort_values(ascending=False).iloc[D.DROP_BEST:].sum()
    out = {
        "trades": len(df), "win": float((net > 0).mean()), "gross": float(df["gross"].sum()),
        "slip": float(df["slip"].sum()), "charges": float(df["charges"].sum()),
        "net": float(net.sum()), "avg": float(net.mean()), "pf": pf(net), "max_dd": max_dd(net),
        "worst": float(net.min()), "best": float(net.max()), "net_2x": float(df["net_2x"].sum()),
        "without_best": float(without), "years": {int(k): float(v) for k, v in years.items()},
        "months_up": float((months > 0).mean()), "months": len(months),
        "avg_days": float(df["days_held"].mean()),
        "first": df["entry_day"].min(), "last": df["exit_day"].max(),
        "gross_t": float(df["gross"].mean() / (df["gross"].std(ddof=1) / math.sqrt(len(df))))
        if len(df) > 1 and df["gross"].std(ddof=1) > 0 else math.nan,
    }
    checks = {
        "trades >= 60": out["trades"] >= D.MIN_TRADES,
        "PF >= 1.10": out["pf"] >= D.MIN_PF,
        "max DD < ₹20k": out["max_dd"] < D.MAX_DD,
        "every year > 0": all(v > 0 for v in out["years"].values()),
        "2x slippage > 0": out["net_2x"] > 0,
        "without best 5 > 0": out["without_best"] > 0,
        "> half of months up": out["months_up"] > 0.5,
    }
    out["checks"] = checks
    out["verdict"] = "PASS" if all(checks.values()) else "FAIL"
    return out


def buy_and_hold(bars: pd.DataFrame, start: date, rupees: float = D.ETF_RUPEES) -> dict | None:
    """Reference: NIFTYBEES bought at the open of the first day on/after `start`, sold at the last open."""
    b = bars.dropna(subset=["open"]).sort_values("trade_date")
    b = b[b["trade_date"] >= start]
    if len(b) < 2:
        return None
    t = _price_trade(D.ETF_SYMBOL, b["trade_date"].iloc[0], b["trade_date"].iloc[0], b["trade_date"].iloc[-1],
                     int(rupees // float(b["open"].iloc[0])), float(b["open"].iloc[0]),
                     float(b["open"].iloc[-1]), math.nan, len(b), "HOLD", True)
    years = (b["trade_date"].iloc[-1] - b["trade_date"].iloc[0]).days / 365.25
    return {"start": t.entry_day, "end": t.exit_day, "net": t.net, "years": years}
