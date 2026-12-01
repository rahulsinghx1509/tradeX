"""CL-1.0 engine: triggers, legs, fills and scoring for the classic strategies.

Pure functions on pandas frames (no database). Reuses PR-1.0's option book (fo_daily closes),
fills and VIX helpers so costs are identical to the Theta Harvest test.

frame: fo_daily NIFTY rows (trade_date, instrument, expiry_date, strike, close, settle, volume).
spot:  NIFTY daily close, indexed by trading date (Timestamp).
vix:   India VIX daily close, indexed by trading date (Timestamp), may be None.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from datetime import date

import numpy as np
import pandas as pd

from app import classic as K
from app.ema921 import costs as C
from app.premium import engine as PE

Book = PE.Book


@dataclass
class Leg:
    kind: str
    strike: float
    side: int     # +1 bought, -1 sold
    entry: float  # close at entry
    exit: float = math.nan


@dataclass
class Trade:
    code: str
    entry_day: date
    exit_day: date
    expiry: date
    spot_entry: float
    spot_exit: float
    atm: float
    straddle: float            # ATM call + put close at entry (points)
    debit_pts: float           # paid at entry per unit (negative = credit received)
    gross: float               # ₹, closes only
    net: float                 # ₹, 1x slippage + charges
    net_2x: float
    costs: float               # ₹ at 1x
    premium_at_risk: float     # ₹ worst loss at entry for capped structures, NaN for naked shorts
    settle_fallback: int = 0
    legs: list[Leg] = field(default_factory=list, repr=False)


# ----------------------------------------------------------------------------- triggers
def _before(series: pd.Series | None, day: date) -> pd.Series | None:
    if series is None or series.empty:
        return None
    s = series.sort_index()
    s = s[s.index < pd.Timestamp(day)].dropna()
    if s.empty or (pd.Timestamp(day) - s.index[-1]).days > 5:  # stale: more than a long weekend
        return None
    return s


def breakout(spot: pd.Series, day: date) -> str | None:
    """'BULL' / 'BEAR' from NIFTY's close on the trading day before `day`, else None."""
    s = _before(spot, day)
    if s is None or len(s) < K.BREAKOUT_DAYS + 1:
        return None
    last, prior = float(s.iloc[-1]), s.iloc[-(K.BREAKOUT_DAYS + 1):-1]
    if last > float(prior.max()):
        return "BULL"
    if last < float(prior.min()):
        return "BEAR"
    return None


def vol_state(spot: pd.Series, vix: pd.Series | None, day: date) -> str | None:
    """'CHEAP_VOL' (VIX < HV20) / 'RICH_VOL' (VIX > HV20, VJ-1.0 clear), both on day-1 data.
    Missing or stale VIX / spot = None (NO TRADE)."""
    v = _before(vix, day)
    hv = PE.hv20(spot, day)
    if v is None or hv is None or _before(spot, day) is None:
        return None
    x = float(v.iloc[-1])
    if x < hv:
        return "CHEAP_VOL"
    if x > hv and not PE.vj_blocked(vix, day):
        return "RICH_VOL"
    return None


def signals(days: list[date], spot: pd.Series, vix: pd.Series | None) -> dict[date, set[str]]:
    out = {}
    for d in days:
        tags = set()
        b = breakout(spot, d)
        if b:
            tags.add(b)
        v = vol_state(spot, vix, d)
        if v:
            tags.add(v)
        out[d] = tags
    return out


# ----------------------------------------------------------------------------- legs
def _round_step(x: float) -> float:
    return float(round(x / K.STRIKE_STEP) * K.STRIKE_STEP)


def strike_for(place: str, atm: float, off: float, wing: float) -> float:
    return {"ATM": atm, "+OFF": atm + off, "-OFF": atm - off, "+WING": atm + wing,
            "-WING": atm - wing, "+OFF+WING": atm + off + wing, "-OFF-WING": atm - off - wing}[place]


def open_legs(book: Book, day: date, expiry: date, spot_close: float,
              spec: tuple[tuple[str, str, int], ...]) -> tuple[list[Leg], float, float] | None:
    """Legs at the day's close: (legs, atm, straddle) or None if any leg did not trade."""
    strikes = book.strikes.get((day, expiry))
    if strikes is None or len(strikes) == 0:
        return None
    atm = float(strikes[np.argmin(np.abs(strikes - spot_close))])
    ce, pe = book.traded(day, expiry, "CE", atm), book.traded(day, expiry, "PE", atm)
    if ce is None or pe is None:
        return None
    sp = ce + pe
    off = max(K.MIN_OFF, _round_step(sp / 2))
    wing = max(K.MIN_WING, _round_step(sp))
    legs = []
    for kind, place, side in spec:
        k = strike_for(place, atm, off, wing)
        px = book.traded(day, expiry, kind, k)
        if px is None:
            return None
        legs.append(Leg(kind, k, side, px))
    return legs, atm, sp


def _worst_loss(legs: list[Leg], debit: float) -> float:
    """₹ worst loss per lot at expiry, before costs; NaN if unlimited (net short calls or puts)."""
    for kind in ("CE", "PE"):
        if sum(lg.side for lg in legs if lg.kind == kind) < 0:
            return math.nan
    strikes = sorted({lg.strike for lg in legs})
    probes = [0.0, *strikes, strikes[-1] * 3]
    pay = []
    for s in probes:
        v = sum(lg.side * (max(s - lg.strike, 0.0) if lg.kind == "CE" else max(lg.strike - s, 0.0))
                for lg in legs)
        pay.append(v)
    return max(0.0, (debit - min(pay)) * K.LOT)


def _fill(price: float, buy: bool, mult: float) -> float:
    return PE._fill(price, buy, mult)


def round_trip(legs: list[Leg], d0: date, d1: date, mult: float) -> float:
    """₹ net of a round trip: open at entry closes, close at exit closes, slippage x mult."""
    n = len(legs)
    buy0 = sum(_fill(lg.entry, True, mult) for lg in legs if lg.side > 0)
    sell0 = sum(_fill(lg.entry, False, mult) for lg in legs if lg.side < 0)
    buy1 = sum(_fill(lg.exit, True, mult) for lg in legs if lg.side < 0)
    sell1 = sum(_fill(lg.exit, False, mult) for lg in legs if lg.side > 0)
    ch = (C.charges(buy0 * K.LOT, sell0 * K.LOT, d0, orders=n)["total"]
          + C.charges(buy1 * K.LOT, sell1 * K.LOT, d1, orders=n)["total"])
    return (sell0 - buy0 + sell1 - buy1) * K.LOT - ch


def build(code: str, book: Book, spot: pd.Series, sig: dict[date, set[str]],
          skipped: dict[str, int] | None = None) -> list[Trade]:
    _, trigger, spec = K.ALL[code]
    sk = skipped if skipped is not None else {}

    def skip(why: str):
        key = f"{code}: {why}"
        sk[key] = sk.get(key, 0) + 1

    out: list[Trade] = []
    busy_until: date | None = None
    days = book.days
    for i, d in enumerate(days):
        if d < K.FIRST_DAY or trigger not in sig.get(d, ()):
            continue
        if busy_until is not None and d <= busy_until:
            continue
        if i + K.HOLD_DAYS >= len(days):
            break  # exit day not in the data yet
        d1 = days[i + K.HOLD_DAYS]
        expiry = book.nearest_expiry_after(d, d1)
        s0, s1 = PE._spot_on(spot, d), PE._spot_on(spot, d1)
        if expiry is None or s0 is None or s1 is None:
            skip("no expiry or NIFTY close")
            continue
        got = open_legs(book, d, expiry, s0, spec)
        if got is None:
            skip("a leg did not trade at entry")
            continue
        legs, atm, sp = got
        fallback = 0
        for lg in legs:
            px, fb = book.exit_price(d1, expiry, lg.kind, lg.strike)
            if px is None:
                break
            lg.exit, fallback = px, fallback + int(fb)
        else:
            debit = sum(lg.side * lg.entry for lg in legs)
            gross = sum(lg.side * (lg.exit - lg.entry) for lg in legs) * K.LOT
            net1, net2 = round_trip(legs, d, d1, 1.0), round_trip(legs, d, d1, 2.0)
            out.append(Trade(code, d, d1, expiry, s0, s1, atm, sp, debit, gross, net1, net2,
                             gross - net1, _worst_loss(legs, debit), fallback, legs))
            busy_until = d1
            continue
        skip("no exit price")
    return out


def build_all(book: Book, spot: pd.Series, vix: pd.Series | None,
              skipped: dict[str, int] | None = None) -> list[Trade]:
    sig = signals(book.days, spot, vix)
    trades: list[Trade] = []
    for code in K.ALL:
        trades += build(code, book, spot, sig, skipped)
    return trades


def to_frame(trades: list[Trade]) -> pd.DataFrame:
    rows = []
    for t in trades:
        d = asdict(t)
        legs = d.pop("legs")
        d["legs"] = " ".join(f"{'B' if lg['side'] > 0 else 'S'} {lg['strike']:.0f}{lg['kind']} "
                             f"{lg['entry']:.2f}->{lg['exit']:.2f}" for lg in legs)
        rows.append(d)
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------- scoring
def summarize(trades: list[Trade]) -> dict:
    if not trades:
        return {"trades": 0, "verdict": "FAIL", "checks": {"trades": False}}
    df = to_frame(trades).sort_values("exit_day")
    net = df["net"].reset_index(drop=True)
    ex = pd.to_datetime(df["exit_day"])
    years = df.groupby(ex.dt.year)["net"].agg(["sum", "count"])
    months = df.groupby(ex.dt.to_period("M"))["net"].sum()
    drop = net.sort_values(ascending=False).iloc[K.DROP_BEST:]
    out = {
        "trades": len(df), "win": float((net > 0).mean()), "gross": float(df["gross"].sum()),
        "costs": float(df["costs"].sum()), "net": float(net.sum()), "avg": float(net.mean()),
        "pf": PE._pf(net), "max_dd": PE.max_dd(net), "worst": float(net.min()),
        "best": float(net.max()), "net_2x": float(df["net_2x"].sum()), "pf_2x": PE._pf(df["net_2x"]),
        "net_drop": float(drop.sum()), "months_up": float((months > 0).mean()),
        "n_months": int(len(months)),
        "years": {int(y): (float(r["sum"]), int(r["count"])) for y, r in years.iterrows()},
        "fallback": int(df["settle_fallback"].sum()),
        "avg_risk": float(df["premium_at_risk"].mean()),
    }
    out["checks"] = {
        "trades": out["trades"] >= K.MIN_TRADES,
        "pf": out["pf"] >= K.PF_MIN,
        "dd": out["max_dd"] < K.DD_MAX * K.ACCOUNT,
        "years": all(v > 0 for v, _ in out["years"].values()),
        "slip2x": out["net_2x"] > 0,
        "drop5": out["net_drop"] > 0,
        "months": out["months_up"] > 0.5,
    }
    out["verdict"] = "PASS" if all(out["checks"].values()) else "FAIL"
    return out
