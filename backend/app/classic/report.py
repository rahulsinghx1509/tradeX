"""CL-1.0 report: plain tables RK can read, one verdict per strategy against the fixed bar."""

from __future__ import annotations

import math

from app import classic as K
from app.classic import engine as E

CHECK_NAMES = {
    "trades": f"at least {K.MIN_TRADES} trades",
    "pf": f"profit factor >= {K.PF_MIN:.2f}",
    "dd": f"max drawdown < {K.DD_MAX:.0%} of ₹1L",
    "years": "every calendar year net > 0",
    "slip2x": "net > 0 at 2x slippage",
    "drop5": f"net > 0 without the best {K.DROP_BEST} trades",
    "months": "more than half of traded months net > 0",
}


def _r(x) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "–"
    if isinstance(x, float) and math.isinf(x):
        return "∞"
    return f"₹{x:,.0f}" if x >= 0 else f"-₹{-x:,.0f}"


def _pf(x: float) -> str:
    return "∞" if math.isinf(x) else f"{x:.2f}"


def to_markdown(trades: list[E.Trade], skipped: dict[str, int], coverage: dict, generated: str) -> str:
    by = {k: [t for t in trades if t.code == k] for k in K.ALL}
    rows = {k: E.summarize(v) for k, v in by.items()}
    L = [f"# {K.VERSION} classic NIFTY option strategies (RK's list, 2026-12-01)", "",
         f"Generated {generated}. NSE daily option closes (fo_daily) {coverage.get('first')} to "
         f"{coverage.get('last')}; NIFTY close to {coverage.get('spot_last')}; India VIX to "
         f"{coverage.get('vix_last')}. 1 lot = {K.LOT}, ₹1L account, hold {K.HOLD_DAYS} trading "
         "days, entry and exit at day closes. Rules and bar fixed before this run "
         "(`backend/app/classic/__init__.py`, docs/01 §31).", ""]
    L += ["## Verdict", "", "| Strategy | Verdict | Trades | Net | PF | Max DD | Net 2x slip "
          f"| Net w/o best {K.DROP_BEST} | Months up | Every year > 0? |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for k, (meaning, _, _) in K.STRATEGIES.items():
        s = rows[k]
        if not s["trades"]:
            L.append(f"| {k}: {meaning} | **FAIL** (no trades) |" + " – |" * 8)
            continue
        L.append(f"| {k}: {meaning} | **{s['verdict']}** | {s['trades']} | {_r(s['net'])} | "
                 f"{_pf(s['pf'])} | {_r(s['max_dd'])} | {_r(s['net_2x'])} | {_r(s['net_drop'])} | "
                 f"{s['months_up'] * 100:.0f}% of {s['n_months']} | "
                 f"{'yes' if s['checks']['years'] else 'no'} |")
    L += ["", "Bar (all seven needed): " + "; ".join(CHECK_NAMES.values()) + ".", ""]
    for k in K.STRATEGIES:
        s = rows[k]
        if s["trades"]:
            fails = [CHECK_NAMES[c] for c, ok in s["checks"].items() if not ok]
            msg = "all checks passed." if not fails else "failed: " + "; ".join(fails) + "."
            L.append(f"- {k}: {msg}")
    L += ["", "## Detail (judged rows, then naked-selling references)", "",
          "| Row | Trades | Win % | Gross | Costs | Net | Avg / trade | PF | Max DD | Worst | Best "
          "| Net 2x slip | PF 2x | Avg worst-case risk |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for k in K.ALL:
        s = rows[k]
        if not s["trades"]:
            L.append(f"| {k} | 0 |" + " – |" * 12)
            continue
        L.append(f"| {k} | {s['trades']} | {s['win'] * 100:.0f} | {_r(s['gross'])} | {_r(s['costs'])} | "
                 f"{_r(s['net'])} | {_r(s['avg'])} | {_pf(s['pf'])} | {_r(s['max_dd'])} | "
                 f"{_r(s['worst'])} | {_r(s['best'])} | {_r(s['net_2x'])} | {_pf(s['pf_2x'])} | "
                 f"{_r(s['avg_risk']) if not math.isnan(s['avg_risk']) else 'unlimited'} |")
    L += ["", "## Net by calendar year (trades in brackets)", ""]
    years = sorted({y for s in rows.values() if s["trades"] for y in s["years"]})
    L += ["| Row | " + " | ".join(str(y) for y in years) + " |", "|---|" + "---|" * len(years)]
    for k in K.ALL:
        s = rows[k]
        cells = []
        for y in years:
            v = s.get("years", {}).get(y) if s["trades"] else None
            cells.append("–" if v is None else f"{_r(v[0])} ({v[1]})")
        L.append(f"| {k} | " + " | ".join(cells) + " |")
    L += ["", "## Notes", "",
          "- Already tested earlier and not re-run: debit spreads intraday (DS-1.0 FAIL), credit "
          "spreads (CS-1.0 FAIL), short straddle / iron fly intraday (ST-1.0 FAIL) and overnight / "
          "to expiry (TH-A, TH-B FAIL), iron condor intraday (IC-1.0 FAIL).",
          "- Covered call and protective put are not tested: each needs 1 lot of NIFTY futures or "
          "~₹16L of NIFTY units, which does not fit ₹1L. Same payoff as a naked short put (needs "
          "~₹1.9L margin) and a long call (row LC).",
          "- NSD / NSG (naked short straddle / strangle) are shown only for comparison: ~₹1.9L margin "
          "a side, not tradable on ₹1L, never judged.",
          f"- Exit legs valued at NSE's settle price (no trade that day): "
          f"{sum(s.get('fallback', 0) for s in rows.values() if s['trades'])}.",
          "- Skipped (counted, never guessed): "
          + (", ".join(f"{k} {v}" for k, v in sorted(skipped.items())) or "none") + ".",
          "- Prices are day closes; real fills near 15:25 differ (slippage covers that). Charges use "
          "`ema921/costs.py` (NOT_VERIFIED rates). Fixed lot of 65 in every year. Drawdown is on "
          "closed trades. No intraday stop: day closes cannot show one.",
          "- PASS here means: worth PAPER trading after RK approves. Never real orders.", ""]
    return "\n".join(L) + "\n"
