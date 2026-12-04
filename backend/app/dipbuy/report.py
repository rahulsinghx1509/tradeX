"""DM-1.0 report (markdown)."""

from __future__ import annotations

import math

from app import dipbuy as D
from app.dipbuy import engine as E


def _rs(x: float) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "-"
    return f"-₹{abs(x):,.0f}" if x < 0 else f"₹{x:,.0f}"


def _row(name: str, s: dict) -> str:
    if not s.get("trades"):
        return f"| {name} | 0 | | | | | | | | | | FAIL |"
    costs = _rs(s["slip"] + s["charges"])
    return (f"| {name} | {s['trades']} | {s['win']:.0%} | {_rs(s['gross'])} | {costs} | "
            f"{_rs(s['net'])} | {s['pf']:.2f} | {_rs(s['max_dd'])} | {_rs(s['net_2x'])} | "
            f"{_rs(s['without_best'])} | {s['months_up']:.0%} | **{s['verdict']}** |")


def build(rows: dict[str, tuple[E.Result, dict]], bh: dict | None, meta: list[str],
          title: str = "DM-1.0: daily dip-buy in NIFTY 50 stocks and NIFTYBEES",
          footer: str | None = None) -> str:
    one = len(rows) == 1
    L = [f"# {title}", "",
         "Rules and bar fixed in `backend/app/dipbuy/__init__.py` before this run. "
         "Backtest only, no orders.", ""]
    L += meta + [""]
    L += ["| Row | Trades | Win | Gross | Costs | Net | PF | Max DD | Net 2x slip | Net w/o best 5 "
          "| Months up | Verdict |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for name, (_, s) in rows.items():
        L.append(_row(name, s))
    if bh:
        L += ["", f"Reference (not judged): NIFTYBEES bought {bh['start']} and held to {bh['end']} "
              f"({bh['years']:.1f} years), ₹1L, after costs: {_rs(bh['net'])}."]
    for name, (res, s) in rows.items():
        L += ["", f"## {name}", ""]
        if not s.get("trades"):
            L.append("No trades.")
            continue
        L += ["Checks: " + "; ".join(f"{k} {'pass' if v else 'FAIL'}" for k, v in s["checks"].items()), "",
              f"Average net a trade {_rs(s['avg'])}, gross t-stat {s['gross_t']:.2f}, average hold "
              f"{s['avg_days']:.1f} days, worst trade {_rs(s['worst'])}, best {_rs(s['best'])}.",
              f"Slippage {_rs(s['slip'])}, charges {_rs(s['charges'])}. First entry {s['first']}, "
              f"last exit {s['last']}.",
              "Net by year: " + ", ".join(f"{y} {_rs(v)}" for y, v in s["years"].items()) + ".",
              f"Signals not filled (no open): {res.no_fill}; skipped because every slot was in use: "
              f"{res.full_days}; trades dropped across a suspected split: {res.dropped}."]
        if res.suspects:
            shown = ", ".join(f"{sym} {d} ({r:.2f}x)" for sym, d, r in res.suspects[:15])
            more = f" and {len(res.suspects) - 15} more" if len(res.suspects) > 15 else ""
            L.append(f"Suspected splits/bonuses (close / previous close outside {D.SPLIT_GUARD}): "
                     f"{shown}{more}.")
    first = ("One more test on the same data" if one else "Two rows are judged")
    L += ["", footer or (f"{first}, so a PASS could still be luck: PAPER first, only after RK "
                         "approves. A FAIL is recorded, not tuned."), "No order was placed."]
    return "\n".join(L) + "\n"
