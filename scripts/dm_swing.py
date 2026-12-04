"""DM-2.0: swing dip-buy on NIFTY 50 stocks (2 x ₹50k, hold 5-10 days, RSI(2) < 5 only).

Rules W1-W5 in backend/app/dipbuy/__init__.py, fixed before this run. Uses the daily bars that
`tradex.sh dm-load` already stored. No Groww calls, no orders. Writes reports/dm_swing.md and
reports/dm_swing_trades.csv. Run on the server:  ~/tradex/deploy/tradex.sh dm-swing
"""

from __future__ import annotations

import sys
from pathlib import Path

import _bootstrap  # noqa: F401

from app import dipbuy as D
from app.core.config import REPO_ROOT
from app.db.session import get_sessionmaker
from app.dipbuy import engine as E
from app.dipbuy import report as R
from app.dipbuy import store as ST
from app.stocks import store as SS


def main() -> int:
    with get_sessionmaker()() as session:
        stocks = [s for s, idx, _ in SS.members(session) if idx == D.STOCK_INDEX]
        data = {s: b for s, b in ST.load(session, stocks).items() if b is not None and not b.empty}
    if not data:
        print("No daily bars stored. Run ~/tradex/deploy/tradex.sh dm-load first.")
        return 1
    res = E.run(data, D.W_SLOTS, D.W_SLOT_RUPEES, rsi_below=D.W_RSI_BELOW,
                hold_min=D.W_HOLD_MIN, hold_max=D.W_HOLD_MAX)
    s = E.summarize(res.trades)
    days = [d for b in data.values() for d in b["trade_date"]]
    meta = [f"Data: {len(data)} NIFTY 50 stocks, {min(days)} to {max(days)} (Groww 1-day candles; "
            "today's members only, so survivorship bias flatters the result).",
            f"Rules: close > 200-day average and RSI(2) < {D.W_RSI_BELOW:g}; {D.W_SLOTS} x "
            f"₹{D.W_SLOT_RUPEES:,.0f}; sell after a close above the 5-day average once held "
            f"{D.W_HOLD_MIN} days, always by day {D.W_HOLD_MAX}; no stop.",
            "Compare DM-1.0 (5 x ₹20k, RSI(2) < 10, up to 5 days): 1,134 trades, gross +₹82k, "
            "charges ₹116k (~₹102 a trade, 0.51%), net -₹55k, PF 0.79."]
    if s.get("trades"):
        per = s["charges"] / s["trades"]
        meta.append(f"Here: charges ₹{per:,.0f} a trade ({per / D.W_SLOT_RUPEES:.2%} of ₹50k), "
                    f"gross ₹{s['gross'] / s['trades']:,.0f} a trade "
                    f"({s['gross'] / s['trades'] / D.W_SLOT_RUPEES:.2%}).")
    text = R.build({"DM-W NIFTY 50 swing (judged)": (res, s)}, None, meta,
                   title="DM-2.0: swing dip-buy in NIFTY 50 stocks")
    out = Path(REPO_ROOT) / "reports"
    out.mkdir(exist_ok=True)
    (out / "dm_swing.md").write_text(text, encoding="utf-8")
    if res.trades:
        E.to_frame(res.trades).assign(row="DM-W").to_csv(out / "dm_swing_trades.csv", index=False)
    print(text)
    print(f"Saved {out / 'dm_swing.md'} and {out / 'dm_swing_trades.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
