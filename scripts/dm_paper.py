"""DM-2.0 swing dip-buy PAPER trades so far (held, planned, closed, running total).

The `signals` service makes the plan after each trading day's close and fills it at the next
open, by itself. This only shows the table. Run on the server:  ~/tradex/deploy/tradex.sh dm-paper
"""

from __future__ import annotations

import sys

import _bootstrap  # noqa: F401

from app.db.session import get_sessionmaker
from app.dipbuy import live as DM


def main() -> int:
    with get_sessionmaker()() as session:
        print(DM.status_text(session))
    return 0


if __name__ == "__main__":
    sys.exit(main())
