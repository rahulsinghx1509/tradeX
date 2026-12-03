"""SL-1.0: how much a market order really costs on NIFTY options, from the live quotes the
`signals` service stores (quote_samples). Read-only: no Groww calls, no orders.

Writes reports/slippage_report.md. Run on the server:  ~/tradex/deploy/tradex.sh slippage-report
"""

from __future__ import annotations

import sys
from pathlib import Path

import _bootstrap  # noqa: F401

from app.core.config import REPO_ROOT
from app.db.session import get_sessionmaker
from app.slippage import report as RP


def main() -> int:
    with get_sessionmaker()() as session:
        text, _ = RP.build(RP.load(session))
    out = Path(REPO_ROOT) / "reports"
    out.mkdir(exist_ok=True)
    (out / "slippage_report.md").write_text(text, encoding="utf-8")
    print(text)
    print(f"Saved {out / 'slippage_report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
