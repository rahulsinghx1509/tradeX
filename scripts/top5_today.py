"""T5-1.0: show the top-5 NIFTY 50 morning picks the signals service made (today or a past day).

The signals service makes them by itself at 09:21 on trading days and logs every message.
While Telegram is down, use this to read them. Read-only: no Groww calls, no orders.

Usage (from the repository root):
    python scripts/top5_today.py                    # today
    python scripts/top5_today.py --date 2026-12-04
On the server:  ~/tradex/deploy/tradex.sh top5 [--date YYYY-MM-DD]
"""

import argparse
import sys
from datetime import date

import _bootstrap  # noqa: F401

from app import top5 as T
from app.db.session import get_sessionmaker
from app.ema921.loader import ist_today
from app.top5 import live as LV


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--date", help="YYYY-MM-DD (default today)")
    a = p.parse_args()
    day = date.fromisoformat(a.date) if a.date else ist_today()
    with get_sessionmaker()() as session:
        rows = LV.today_rows(session, day)
    if not rows:
        print(f"{T.VERSION}: no picks stored for {day:%a %d %b %Y}. Either the market filter "
              "blocked the day, no stock scored enough, it is before 09:21, or the signals "
              "service was off. The reason is in: ~/tradex/deploy/tradex.sh logs signals")
        return 0
    print(f"🧪 PAPER · {T.VERSION} {T.NAME} · {day:%a %d %b %Y}")
    print("A ranked watchlist to support your own judgment, not a prediction.\n")
    for r in rows:
        print(f"{r.rank}) Trade #{r.trade_no} · {r.symbol} · score {r.points}/{T.MAX_POINTS}")
        print(f"   Why: {r.reasons}")
        print(f"   Reference {LV._px(r.ref_price)} · paper entry (09:20 open) {LV._px(r.entry_price)} "
              f"· stop {LV._px(r.stop)} · target {LV._px(r.target)} · {r.qty} shares")
    print("\n".join(LV.report_lines(rows)))
    print("\nPaper trades only. No order was placed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
