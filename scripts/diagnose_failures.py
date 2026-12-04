"""DX-1.0: read-only diagnosis of every backtest's trades (docs/08_WHY_STRATEGIES_FAIL.md).

Reads the trade CSVs the backtests already wrote in reports/ and, for each strategy row, splits
the result into gross edge, slippage and charges. It then shows what the net would have been at
0x, 0.25x and 0.5x of the engine's slippage assumption (0.5% + 0.5 point a side), how likely the
gross edge is to be just noise (t-stat), and how much of it came from the best 5 trades.

No Groww calls, no database, no orders. Writes reports/diagnose_failures.md.
Run on the server:  ~/tradex/deploy/tradex.sh diagnose
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import _bootstrap  # noqa: F401
import pandas as pd

from app.core.config import REPO_ROOT

REPORTS = Path(REPO_ROOT) / "reports"

# file -> columns that name a strategy row (first ones present are used)
FILES = {
    "ema921_trades.csv": ["timeframe", "mode"],
    "orb_et_trades.csv": ["timeframe", "mode"],
    "straddle_trades.csv": ["day"],  # one row per leg; summed per day below
    "stock_trades.csv": ["row"],
    "spread_trades.csv": ["row"],
    "et_retest_trades.csv": [],
    "mr4_trades.csv": ["row"],
    "premium_trades.csv": ["candidate"],
    "classic_trades.csv": ["code"],
    "agent_trades.csv": ["strategy"],
}
GROSS = ["gross_pnl", "gross"]
NET = ["net_pnl", "net", "pnl"]


def _first(df: pd.DataFrame, names: list[str]) -> str | None:
    return next((c for c in names if c in df.columns), None)


def split_costs(df: pd.DataFrame) -> pd.DataFrame:
    """Columns gross, slip, charges, net (₹ per trade). slip/charges are NaN when not separable."""
    g, n = _first(df, GROSS), _first(df, NET)
    out = pd.DataFrame({"gross": pd.to_numeric(df[g], errors="coerce"),
                        "net": pd.to_numeric(df[n], errors="coerce")})
    if "slippage" in df.columns and "charges" in df.columns:
        out["slip"] = pd.to_numeric(df["slippage"], errors="coerce")
        out["charges"] = pd.to_numeric(df["charges"], errors="coerce")
    elif "net_2x" in df.columns:  # daily engines: 2x adds the same slippage once more
        out["slip"] = out["net"] - pd.to_numeric(df["net_2x"], errors="coerce")
        out["charges"] = (out["gross"] - out["net"]) - out["slip"]
    else:
        out["slip"] = math.nan
        out["charges"] = math.nan
    return out


def summarize(t: pd.DataFrame, extra_mult: float | None = None) -> dict:
    n = len(t)
    g = t["gross"]
    sd = g.std(ddof=1) if n > 1 else math.nan
    tstat = g.mean() / (sd / math.sqrt(n)) if n > 1 and sd > 0 else math.nan
    best5 = g.sort_values(ascending=False).head(5).sum()
    row = {
        "trades": n,
        "gross": g.sum(),
        "gross/trade": g.mean(),
        "t(gross)": tstat,
        "slip": t["slip"].sum(min_count=len(t)),  # NaN (shown "-") when not separable
        "charges": t["charges"].sum(min_count=len(t)),
        "costs/trade": (g - t["net"]).mean(),
        "net": t["net"].sum(),
        "best5 gross": best5,
    }
    if t["slip"].notna().all():
        base = g - t["charges"]
        mults = (0.0, 0.25, 0.5) + ((extra_mult,) if extra_mult is not None else ())
        for k in mults:
            row[f"net@{k:g}x slip"] = (base - k * t["slip"]).sum()
    return row


def load(name: str, groups: list[str]) -> pd.DataFrame | None:
    path = REPORTS / name
    if not path.exists():
        return None
    df = pd.read_csv(path)
    if df.empty or _first(df, GROSS) is None or _first(df, NET) is None:
        return None
    t = split_costs(df)
    if name == "straddle_trades.csv":  # legs -> one trade a day
        t["day"] = df["day"]
        t = t.groupby("day", as_index=False).sum(min_count=1)
        t["row"] = "ST-1.0"
        return t
    keys = [c for c in groups if c in df.columns]
    t["row"] = df[keys].astype(str).agg(" ".join, axis=1) if keys else name.replace("_trades.csv", "")
    return t


def fmt(v) -> str:
    if isinstance(v, float):
        if math.isnan(v):
            return "-"
        return f"{v:,.2f}" if abs(v) < 10 else f"{v:,.0f}"
    return str(v)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--slip-mult", type=float, default=None,
                   help="also show net at this multiple of the model slippage (e.g. from slippage-report)")
    a = p.parse_args(argv)
    lines = ["# DX-1.0: where the money went, per backtest row", "",
             "gross = before slippage and charges. t(gross) above ~2 is the usual 'maybe real' line,",
             "but with 100+ rule sets tested, ~3+ is needed before believing it (multiple testing).",
             "net@Kx slip = charges in full, slippage at K times the engine's 0.5% + 0.5 pt a side.", ""]
    found = 0
    for name, groups in FILES.items():
        t = load(name, groups)
        if t is None:
            lines += [f"## {name}", "", "not found, or no gross/net columns (not run here)", ""]
            continue
        found += 1
        rows = [{"row": r, **summarize(g, a.slip_mult)} for r, g in t.groupby("row") if len(g) >= 5]
        if not rows:
            continue
        df = pd.DataFrame(rows).sort_values("net", ascending=False)
        cols = list(df.columns)
        lines += [f"## {name}", "", "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
        lines += ["| " + " | ".join(fmt(v) for v in r) + " |" for r in df.itertuples(index=False)]
        lines.append("")
    REPORTS.mkdir(exist_ok=True)
    out = REPORTS / "diagnose_failures.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"\nSaved {out} ({found} trade files read)")
    return 0 if found else 1


if __name__ == "__main__":
    sys.exit(main())
