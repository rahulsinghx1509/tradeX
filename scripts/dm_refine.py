"""DM-2.1: the two pre-written refinements of the DM-2.0 swing dip-buy, on NIFTY 50 AND NIFTY Next 50.

Rules R1-R5 in backend/app/dipbuy/__init__.py, fixed before this run: A = DM-2.0 + market filter
(NIFTY above its 200-day average), B = A with 3 x ₹33k. A variant passes only if all seven checks
pass on BOTH universes (the Next 50 was never used by a dip-buy test). Needs `tradex.sh dm-load`
(it now also loads NIFTY and the Next 50). No Groww calls, no orders.
Writes reports/dm_refine.md and reports/dm_refine_trades.csv.
Run on the server:  ~/tradex/deploy/tradex.sh dm-refine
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


def _run(data, slots, rupees, ok):
    res = E.run(data, slots, rupees, rsi_below=D.W_RSI_BELOW, hold_min=D.W_HOLD_MIN,
                hold_max=D.W_HOLD_MAX, entry_ok=ok)
    return res, E.summarize(res.trades)


def main() -> int:
    with get_sessionmaker()() as session:
        members = SS.members(session)
        n50 = [s for s, idx, _ in members if idx == D.STOCK_INDEX]
        nx = [s for s, idx, _ in members if idx != D.STOCK_INDEX and s not in set(n50)]
        data = {s: b for s, b in ST.load(session, n50 + nx + [D.NIFTY_SYMBOL]).items()
                if b is not None and not b.empty}
    nifty = data.pop(D.NIFTY_SYMBOL, None)
    if nifty is None:
        print("No NIFTY daily bars stored, so the market filter can't be checked (missing stays "
              "missing). Run ~/tradex/deploy/tradex.sh dm-load first.")
        return 1
    ok = E.market_ok(nifty)
    u50 = {s: data[s] for s in n50 if s in data}
    unx = {s: data[s] for s in nx if s in data}
    if not unx:
        print("No NIFTY Next 50 daily bars stored. Run ~/tradex/deploy/tradex.sh dm-load first.")
        return 1
    rows = {
        "A NIFTY 50 (judged)": _run(u50, D.W_SLOTS, D.W_SLOT_RUPEES, ok),
        "A Next 50 (judged)": _run(unx, D.W_SLOTS, D.W_SLOT_RUPEES, ok),
        "B NIFTY 50 (judged)": _run(u50, D.R_SLOTS_B, D.R_SLOT_RUPEES_B, ok),
        "B Next 50 (judged)": _run(unx, D.R_SLOTS_B, D.R_SLOT_RUPEES_B, ok),
        "DM-2.0 NIFTY 50 (reference)": _run(u50, D.W_SLOTS, D.W_SLOT_RUPEES, None),
        "DM-2.0 Next 50 (reference)": _run(unx, D.W_SLOTS, D.W_SLOT_RUPEES, None),
    }
    verdict = {}
    for v in ("A", "B"):
        both = [s for k, (_, s) in rows.items() if k.startswith(f"{v} ")]
        verdict[v] = "PASS" if all(s.get("verdict") == "PASS" for s in both) else "FAIL"
    days_up = sum(ok.values())
    meta = [f"Data: {len(u50)} NIFTY 50 + {len(unx)} NIFTY Next 50 stocks, NIFTY index "
            f"{nifty['trade_date'].min()} to {nifty['trade_date'].max()} (Groww 1-day candles; "
            "today's members only, so survivorship bias flatters every row).",
            f"Market filter: NIFTY above its 200-day average on {days_up} of {len(ok)} days with a "
            "200-day average.",
            f"**Verdict (needs a pass on BOTH universes): A {verdict['A']}, B {verdict['B']}.**"]
    text = R.build(rows, None, meta, title="DM-2.1: two pre-written refinements of the swing dip-buy",
                   footer="A variant passes only if both of its rows pass. The fixes were chosen "
                          "after seeing DM-2.0's losing years, so even a PASS goes to PAPER first, "
                          "and only replaces the live DM-2.0 if RK approves. A FAIL is recorded, "
                          "not tuned.")
    out = Path(REPO_ROOT) / "reports"
    out.mkdir(exist_ok=True)
    (out / "dm_refine.md").write_text(text, encoding="utf-8")
    frames = [E.to_frame(res.trades).assign(row=k) for k, (res, _) in rows.items() if res.trades]
    if frames:
        pd.concat(frames).to_csv(out / "dm_refine_trades.csv", index=False)
    print(text)
    print(f"Saved {out / 'dm_refine.md'} and {out / 'dm_refine_trades.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
