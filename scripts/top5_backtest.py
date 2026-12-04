"""T5-1.0: backtest the 09:20 "top 5 NIFTY 50 stocks that might go up today" watchlist.

Uses the 5-minute candles `stock-load` saved (stock_candles) and India VIX daily closes. For
every past day it ranks the NIFTY 50 stocks exactly as the live alert does at 09:20, then checks
how often the 5 picks actually rose by 15:00, whether they beat a random NIFTY 50 stock, and what
trading them would have made after costs. No Groww calls, no orders.
Writes reports/top5_backtest.md and reports/top5_picks.csv.

Usage (from the repository root):
    python scripts/top5_backtest.py
On the server:  ~/tradex/deploy/tradex.sh top5-backtest
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import _bootstrap  # noqa: F401

from app import top5 as T
from app.core.config import REPO_ROOT
from app.db.session import get_sessionmaker
from app.stocks import store as SS
from app.top5 import engine as E
from app.top5 import live as LV
from app.top5 import report as R


def main() -> int:
    with get_sessionmaker()() as session:
        symbols = [s for s, idx, _ in SS.members(session) if idx == T.STOCK_INDEX]
        if not symbols:
            print("No NIFTY 50 member list. Run ~/tradex/deploy/tradex.sh stock-load first.")
            return 1
        nifty = SS.load_candles(session, SS.INDEX_SYMBOL)
        if nifty.empty:
            print("No NIFTY 5-minute candles. Run ~/tradex/deploy/tradex.sh stock-load first.")
            return 1
        print(f"Reading 5-minute candles for {len(symbols)} NIFTY 50 stocks...")
        stocks = {s: SS.load_candles(session, s) for s in symbols}
        vix = LV.vix_closes(session)
    have = sum(1 for df in stocks.values() if not df.empty)
    vix_note = (f"India VIX daily closes {vix.index.min():%Y-%m-%d} to {vix.index.max():%Y-%m-%d}."
                if vix is not None and len(vix) else
                "India VIX closes MISSING: every day is blocked by the VIX filter (project rule).")
    days = E.backtest(stocks, nifty, lambda d: LV.vix_blocked(vix, d))
    text, _, _ = R.markdown(days, have, vix_note)
    out = Path(REPO_ROOT) / "reports"
    out.mkdir(exist_ok=True)
    (out / "top5_backtest.md").write_text(text, encoding="utf-8")
    with open(out / "top5_picks.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["day", "rank", "symbol", "points", "rs_open_pct", "entry", "stop", "target", "qty",
                    "close_1500", "exit", "exit_reason", "gross", "costs", "net", "reasons"])
        for d in days:
            for p, o in zip(d.picks, d.outcomes, strict=True):
                costs = None if o.net is None else round(o.gross - o.net, 2)
                w.writerow([d.day, p.rank, p.symbol, p.points, round(p.rs_open_pct, 3), o.entry,
                            None if o.stop is None else round(o.stop, 2),
                            None if o.target is None else round(o.target, 2), o.qty, o.close_1500,
                            o.exit, o.reason, None if o.gross is None else round(o.gross, 2), costs,
                            None if o.net is None else round(o.net, 2), "; ".join(p.reasons)])
    print(text)
    print(f"Saved {out / 'top5_backtest.md'} and {out / 'top5_picks.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
