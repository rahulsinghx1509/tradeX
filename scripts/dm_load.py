"""DM-1.0: load Groww 1-day candles for today's NIFTY 50 members and NIFTYBEES (from 2015).

Read-only, resumable (each symbol continues from its last stored day). Uses the member list
`stock-load` saved; if there is none yet, downloads NSE's lists first.
Run on the server:  ~/tradex/deploy/tradex.sh dm-load
"""

from __future__ import annotations

import sys

import _bootstrap  # noqa: F401

from app import dipbuy as D
from app.core.config import get_settings
from app.db.session import get_sessionmaker
from app.dipbuy import loader as L
from app.ema921 import loader as EL
from app.providers.groww import GrowwProvider
from app.stocks import loader as SL
from app.stocks import store as SS


def main() -> int:
    provider = GrowwProvider(get_settings())
    client = provider.client()
    with get_sessionmaker()() as session:
        if not SS.members(session):
            from stock_load import refresh_members
            print(refresh_members(session, client))
        stocks = [(s, g) for s, idx, g in SS.members(session) if idx == D.STOCK_INDEX]
        etf, missing = SL.match_groww([(D.ETF_SYMBOL, "ETF")], client.get_all_instruments())
        todo = stocks + [(s, g) for s, _, g in etf]
        print(f"DM-1.0 load: {len(stocks)} NIFTY 50 stocks + {len(etf)} ETF"
              + (f" (not in Groww: {', '.join(missing)})" if missing else ""))
        rep = L.load_all(session, client, todo, EL.ist_today())
    print(f"Done: {rep.symbols} symbols, {rep.candles:,} daily candles stored.")
    if rep.first_day:
        late = sorted((d, s) for s, d in rep.first_day.items() if d > D.DATA_START.replace(year=2016))
        if late:
            print("History starts later for: " + ", ".join(f"{s} {d}" for d, s in late[:20]))
    for e in rep.errors:
        print("ERROR", e)
    return 1 if rep.errors and not rep.candles else 0


if __name__ == "__main__":
    sys.exit(main())
