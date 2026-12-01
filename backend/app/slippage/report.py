"""SL-1.0 report: what a market order really costs on NIFTY options vs the backtest model."""

from __future__ import annotations

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import slippage as R
from app.core.market_time import IST
from app.db.models import QuoteSample


def load(session: Session) -> pd.DataFrame:
    rows = session.execute(select(
        QuoteSample.at, QuoteSample.kind, QuoteSample.trade_no, QuoteSample.strategy, QuoteSample.side,
        QuoteSample.strike, QuoteSample.option_type, QuoteSample.spot, QuoteSample.ref_price,
        QuoteSample.ltp, QuoteSample.bid, QuoteSample.ask, QuoteSample.bid_qty, QuoteSample.ask_qty,
        QuoteSample.lot_size)).all()
    cols = ["at", "kind", "trade_no", "strategy", "side", "strike", "option_type", "spot", "ref",
            "ltp", "bid", "ask", "bid_qty", "ask_qty", "lot"]
    df = pd.DataFrame(rows, columns=cols)
    for c in cols[5:]:
        if c != "option_type":
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def model_per_side(price: pd.Series) -> pd.Series:
    return R.MODEL_PCT * price + R.MODEL_POINTS


def prepare(df: pd.DataFrame) -> pd.DataFrame:
    """Adds mid, half_spread, model and (events) measured slippage; drops unusable quotes."""
    ok = df["bid"].notna() & df["ask"].notna() & (df["ask"] >= df["bid"])
    d = df[ok].copy()
    d["mid"] = (d["bid"] + d["ask"]) / 2
    d["half_spread"] = (d["ask"] - d["bid"]) / 2
    ist = pd.to_datetime(d["at"], utc=True).dt.tz_convert(IST)
    d["hhmm"] = ist.dt.strftime("%H:%M")
    d["day"] = ist.dt.date
    d["money"] = (d["strike"] - d["spot"]).abs()
    d["bucket"] = pd.cut(d["money"], [-1, 75, 250, 10_000], labels=["ATM (<75 pts)", "near (75-250)",
                                                                     "far (>250)"])
    d["tod"] = pd.cut(ist.dt.hour * 60 + ist.dt.minute, [0, 600, 870, 2000],
                      labels=["09:15-10:00", "10:00-14:30", "14:30-15:30"])
    ref = d["ref"].where(d["ref"].notna(), d["mid"])
    d["model"] = model_per_side(ref)
    buy = d["side"] == "BUY"
    d["measured"] = (d["ask"] - d["ref"]).where(buy, d["ref"] - d["bid"])
    d.loc[d["kind"] == "SAMPLE", "measured"] = float("nan")
    d["size_ok"] = None
    have = d["ask_qty"].notna() & d["bid_qty"].notna() & d["lot"].notna()
    d.loc[have, "size_ok"] = (d.loc[have, ["ask_qty", "bid_qty"]].min(axis=1) >= d.loc[have, "lot"])
    return d


def _table(g: pd.core.groupby.DataFrameGroupBy, col: str) -> list[str]:
    out = ["| group | readings | median premium | median | 90th pct | model (median) | median / model |",
           "|---|---|---|---|---|---|---|"]
    for name, x in g:
        if len(x) == 0:
            continue
        med, p90, mod = x[col].median(), x[col].quantile(0.9), x["model"].median()
        out.append(f"| {name} | {len(x)} | {x['mid'].median():.1f} | {med:.2f} | {p90:.2f} | "
                   f"{mod:.2f} | {med / mod:.2f}x |")
    return out


def build(df: pd.DataFrame) -> tuple[str, float | None]:
    """Markdown report and the measured multiplier (None if not enough readings)."""
    total = len(df)
    d = prepare(df) if total else df
    s = d[d["kind"] == "SAMPLE"] if total else d
    e = d[d["kind"].isin(["ENTRY", "EXIT"])] if total else d
    lines = ["# SL-1.0: real slippage on NIFTY options (live Groww quotes)", "",
             f"Quotes stored: {total}; usable (bid and ask present): {len(d)}. "
             f"Samples: {len(s)} (need {R.MIN_SAMPLES}); PAPER trade quotes: {len(e)} "
             f"(need {R.MIN_EVENTS}).",
             f"Model per side = {R.MODEL_PCT:.1%} x price + {R.MODEL_POINTS} point (what every "
             "backtest charged). All figures in option points per side.", ""]
    mult = None
    if len(s):
        days = s["day"].nunique()
        lines += [f"## Half-spread by moneyness ({days} days of samples)", "",
                  "The cost of crossing the spread from the middle price. "
                  "A market order pays at least this.", ""]
        lines += _table(s.groupby("bucket", observed=True), "half_spread") + [""]
        lines += ["## Half-spread by time of day (ATM only)", ""]
        lines += _table(s[s["bucket"] == "ATM (<75 pts)"].groupby("tod", observed=True), "half_spread") + [""]
        sized = s["size_ok"].dropna()
        if len(sized):
            lines += [f"1 lot fits at the best price on {sized.astype(bool).mean():.0%} of samples "
                      "(size fields NOT_VERIFIED).", ""]
    if len(e):
        lines += ["## PAPER trades: market order a few seconds after the decision vs the backtest price", "",
                  "BUY: ask - 1-minute open; SELL: 1-minute open - bid. Positive = worse than the backtest "
                  "price before its slippage.", ""]
        lines += _table(e.groupby("kind"), "measured") + [""]
        lines += _table(e.groupby("strategy"), "measured") + [""]
    if len(e) >= R.MIN_EVENTS:
        mult = float(e["measured"].median() / e["model"].median())
        lines += [f"**Measured multiplier: {mult:.2f}x of the model** ({len(e)} trade quotes). Use it with "
                  f"`tradex.sh diagnose --slip-mult {max(mult, 0):.2f}`.", ""]
    elif len(s) >= R.MIN_SAMPLES:
        atm = s[s["bucket"] == "ATM (<75 pts)"]
        if len(atm):
            low = float(atm["half_spread"].median() / atm["model"].median())
            lines += [f"Not enough trade quotes yet. Lower bound from ATM samples (half-spread only, no "
                      f"delay): {low:.2f}x of the model.", ""]
    else:
        lines += ["Not enough readings yet for a verdict. Leave the signals service running.", ""]
    lines.append("Quotes only. No order was placed.")
    return "\n".join(lines) + "\n", mult
