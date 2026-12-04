"""DM-1.0: backtest the daily dip-buy on NIFTY 50 stocks (DM-S) and NIFTYBEES (DM-E).

Needs `tradex.sh dm-load` first. No Groww calls, no orders. Writes reports/dm_backtest.md and
reports/dm_trades.csv. Run on the server:  ~/tradex/deploy/tradex.sh dm-backtest
"""

from __future__ import annotations

import sys
from pathlib import Path

import _bootstrap  # noqa: F401
import pandas as pd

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
        data = ST.load(session, stocks + [D.ETF_SYMBOL])
    stock_data = {s: data[s] for s in stocks if s in data}
    etf_data = {D.ETF_SYMBOL: data[D.ETF_SYMBOL]} if D.ETF_SYMBOL in data else {}
    if not stock_data and not etf_data:
        print("No daily bars stored. Run ~/tradex/deploy/tradex.sh dm-load first.")
        return 1
    rows = {}
    s_res = E.run(stock_data, D.SLOTS, D.SLOT_RUPEES)
    rows["DM-S NIFTY 50 stocks (judged)"] = (s_res, E.summarize(s_res.trades))
    e_res = E.run(etf_data, 1, D.ETF_RUPEES, etf=True)
    rows["DM-E NIFTYBEES (judged)"] = (e_res, E.summarize(e_res.trades))
    bh = None
    if etf_data:
        ind, _ = E.indicators(etf_data[D.ETF_SYMBOL])
        first = ind.dropna(subset=["sma200"])["trade_date"]
        bh = E.buy_and_hold(etf_data[D.ETF_SYMBOL], first.iloc[0]) if len(first) else None
    all_days = [d for b in data.values() for d in b["trade_date"]]
    meta = [f"Data: {len(stock_data)} NIFTY 50 stocks + {'NIFTYBEES' if etf_data else 'no ETF'}, "
            f"{min(all_days)} to {max(all_days)} (Groww 1-day candles; today's members only, so "
            "survivorship bias flatters DM-S)."]
    if etf_data:
        e = etf_data[D.ETF_SYMBOL]["trade_date"]
        meta.append(f"NIFTYBEES daily data: {e.min()} to {e.max()} ({len(e)} days; 200 are needed "
                    "before the first signal).")
    starts = sorted(b["trade_date"].min() for b in stock_data.values())
    if starts:
        meta.append(f"Stock data starts: earliest {starts[0]}, median {starts[len(starts) // 2]}, "
                    f"latest {starts[-1]}.")
    text = R.build(rows, bh, meta)
    out = Path(REPO_ROOT) / "reports"
    out.mkdir(exist_ok=True)
    (out / "dm_backtest.md").write_text(text, encoding="utf-8")
    frames = [E.to_frame(res.trades).assign(row=name.split(" ")[0]) for name, (res, _) in rows.items()
              if res.trades]
    if frames:
        pd.concat(frames).to_csv(out / "dm_trades.csv", index=False)
    print(text)
    print(f"Saved {out / 'dm_backtest.md'} and {out / 'dm_trades.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
