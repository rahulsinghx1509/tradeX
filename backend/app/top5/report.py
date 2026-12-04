"""T5-1.0 backtest report: how often the picks rose, did they beat a random NIFTY 50 stock, and
what trading them would have made after costs. Verdict against the pass bar in __init__ (T11)."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass

import numpy as np

from app import top5 as T
from app.top5.engine import DayResult


def money(x: float | None) -> str:
    if x is None or not math.isfinite(x):
        return "-"
    return f"-₹{abs(x):,.0f}" if x < 0 else f"₹{x:,.0f}"


def _t(x: np.ndarray) -> float:
    if len(x) < 2 or x.std(ddof=1) == 0:
        return float("nan")
    return float(x.mean() / (x.std(ddof=1) / math.sqrt(len(x))))


@dataclass
class Watch:
    pick_days: int
    picks: int
    rose_pct: float            # picks up at 15:00 vs 09:20
    base_rose_pct: float       # every NIFTY 50 stock with prices, same days
    avg_pct: float
    base_avg_pct: float
    elig_avg_pct: float
    excess_pct: float          # day-level mean of (picks avg - all avg)
    excess_elig_pct: float
    t: float
    by_year: dict


@dataclass
class Trading:
    trades: int
    win_pct: float
    gross: float
    costs: float
    net: float
    pf: float
    max_dd: float
    net_2x: float
    net_wo_best: float
    by_year: dict
    months_up: int
    months: int
    reasons: Counter


def _pick_ret(o) -> float | None:
    if o.entry is None or o.close_1500 is None or o.entry <= 0:
        return None
    return (o.close_1500 / o.entry - 1) * 100


def watch(days: list[DayResult]) -> Watch:
    rets, base, elig_avgs, ex, ex_e = [], [], [], [], []
    by_year: dict = defaultdict(list)
    n_days = 0
    for d in days:
        pr = [x for x in (_pick_ret(o) for o in d.outcomes) if x is not None]
        if not pr or not d.all_returns:
            continue
        n_days += 1
        rets += pr
        base += d.all_returns
        e = float(np.mean(pr)) - float(np.mean(d.all_returns))
        ex.append(e)
        by_year[d.day.year].append(e)
        if d.eligible_returns:
            elig_avgs.append(float(np.mean(d.eligible_returns)))
            ex_e.append(float(np.mean(pr)) - float(np.mean(d.eligible_returns)))
    r, b, x = np.array(rets), np.array(base), np.array(ex)
    return Watch(n_days, len(r),
                 float((r > 0).mean() * 100) if len(r) else float("nan"),
                 float((b > 0).mean() * 100) if len(b) else float("nan"),
                 float(r.mean()) if len(r) else float("nan"),
                 float(b.mean()) if len(b) else float("nan"),
                 float(np.mean(elig_avgs)) if elig_avgs else float("nan"),
                 float(x.mean()) if len(x) else float("nan"),
                 float(np.mean(ex_e)) if ex_e else float("nan"),
                 _t(x), {y: (len(v), float(np.mean(v))) for y, v in sorted(by_year.items())})


def trading(days: list[DayResult]) -> Trading:
    outs = sorted(((d.day, o) for d in days for o in d.outcomes if o.net is not None),
                  key=lambda x: (x[0], x[1].entry_time))
    nets = np.array([o.net for _, o in outs], dtype=float)
    if not len(nets):
        return Trading(0, 0, 0, 0, 0, 0, 0, 0, 0, {}, 0, 0, Counter())
    gross = float(sum(o.gross for _, o in outs))
    wins, losses = nets[nets > 0].sum(), -nets[nets < 0].sum()
    eq = np.cumsum(nets)
    dd = float((np.maximum.accumulate(np.concatenate([[0.0], eq]))[1:] - eq).max())
    by_year: dict = defaultdict(float)
    by_month: dict = defaultdict(float)
    for d, o in outs:
        by_year[d.year] += o.net
        by_month[(d.year, d.month)] += o.net
    best = np.sort(nets)[::-1]
    return Trading(len(nets), float((nets > 0).mean() * 100), gross, gross - float(nets.sum()),
                   float(nets.sum()), float(wins / losses) if losses else math.inf, dd,
                   float(sum(o.net_2x for _, o in outs)), float(best[T.DROP_BEST:].sum()),
                   dict(sorted(by_year.items())), sum(1 for v in by_month.values() if v > 0),
                   len(by_month), Counter(o.reason for _, o in outs))


def verdict_watch(w: Watch) -> list[str]:
    why = []
    if not (w.excess_pct >= T.MIN_EXCESS_PCT):
        why.append(f"excess {w.excess_pct:+.3f}% < {T.MIN_EXCESS_PCT}%")
    if not (w.t >= T.MIN_T):
        why.append(f"t {w.t:.2f} < {T.MIN_T}")
    bad = [str(y) for y, (n, e) in w.by_year.items() if n >= T.MIN_YEAR_DAYS and e <= 0]
    if bad:
        why.append("excess <= 0 in " + ", ".join(bad))
    return why


def verdict_trading(s: Trading) -> list[str]:
    why = []
    if s.trades < T.MIN_TRADES:
        why.append(f"only {s.trades} trades")
    if s.net <= 0:
        why.append("net <= 0")
    if s.pf < T.MIN_PF:
        why.append(f"PF {s.pf:.2f} < {T.MIN_PF}")
    bad = [str(y) for y, v in s.by_year.items() if v <= 0]
    if bad:
        why.append("loss in " + ", ".join(bad))
    if s.max_dd >= T.MAX_DD:
        why.append(f"max DD {money(s.max_dd)}")
    if s.net_2x <= 0:
        why.append("net <= 0 at 2x slippage")
    if s.net_wo_best <= 0:
        why.append(f"net <= 0 without the best {T.DROP_BEST}")
    return why


def by_bucket(days: list[DayResult], key) -> dict:
    """{bucket: (picks, rose %, avg %)} for rank or points."""
    acc: dict = defaultdict(list)
    for d in days:
        for p, o in zip(d.picks, d.outcomes, strict=True):
            x = _pick_ret(o)
            if x is not None:
                acc[key(p)].append(x)
    return {k: (len(v), float((np.array(v) > 0).mean() * 100), float(np.mean(v)))
            for k, v in sorted(acc.items())}


def markdown(days: list[DayResult], stocks: int, vix_note: str) -> tuple[str, bool, bool]:
    w, s = watch(days), trading(days)
    vw, vt = verdict_watch(w), verdict_trading(s)
    blocked = Counter(d.blocked.split(" (")[0] if d.blocked else None for d in days)
    no_pick = sum(1 for d in days if d.blocked is None and not d.picks)
    first, last = (days[0].day, days[-1].day) if days else (None, None)
    out = [f"# {T.VERSION} {T.NAME}: backtest", "",
           "A ranked watchlist for RK's own judgment, not a prediction. PAPER only, no orders.",
           "Rules (fixed before this run): backend/app/top5/__init__.py.", "",
           f"- Stocks: {stocks} (today's NIFTY 50; survivorship bias flatters results).",
           f"- Days scored: {len(days)} ({first} to {last}); market filter blocked "
           f"{sum(v for k, v in blocked.items() if k)} days; {no_pick} days had no stock with "
           f">= {T.MIN_POINTS} points.",
           f"- {vix_note}", ""]
    reasons = [f"{k}: {v}" for k, v in blocked.most_common() if k]
    if reasons:
        out += ["Blocked days by reason: " + "; ".join(reasons), ""]
    out += ["## 1. How often did the picks rise? (09:20 open -> 15:00, no stop/target)", "",
            "| | Picks | Rose % | Avg move % |", "|---|---|---|---|",
            f"| Top-5 picks | {w.picks} | {w.rose_pct:.1f} | {w.avg_pct:+.3f} |",
            f"| Every NIFTY 50 stock, same days (random pick) | - | {w.base_rose_pct:.1f} | "
            f"{w.base_avg_pct:+.3f} |",
            f"| Stocks that passed the gates, same days | - | - | {w.elig_avg_pct:+.3f} |", "",
            f"- Pick days: {w.pick_days}. Excess over a random NIFTY 50 stock: **{w.excess_pct:+.3f}%** "
            f"per pick per day (t = {w.t:.2f}); over the gated stocks: {w.excess_elig_pct:+.3f}%.",
            "- Excess by year: " + ", ".join(f"{y} {e:+.3f}% ({n} days)"
                                              for y, (n, e) in w.by_year.items()), "",
            "| Rank | Picks | Rose % | Avg % |", "|---|---|---|---|"]
    out += [f"| {k} | {n} | {r:.1f} | {a:+.3f} |"
            for k, (n, r, a) in by_bucket(days, lambda p: p.rank).items()]
    out += ["", "| Points | Picks | Rose % | Avg % |", "|---|---|---|---|"]
    out += [f"| {k} | {n} | {r:.1f} | {a:+.3f} |"
            for k, (n, r, a) in by_bucket(days, lambda p: p.points).items()]
    out += ["", f"## 2. Trading the picks (stop 0.5 x ATR, target {T.TARGET_R}R, out at 15:00, "
            f"₹{T.RISK:,.0f} risk, Groww intraday costs + slippage)", "",
            "| Trades | Win % | Gross | Costs | Net | PF | Max DD | Net 2x slip | Net w/o best 5 | "
            "Months up |", "|---|---|---|---|---|---|---|---|---|---|",
            f"| {s.trades} | {s.win_pct:.1f} | {money(s.gross)} | {money(s.costs)} | {money(s.net)} | "
            f"{s.pf:.2f} | {money(s.max_dd)} | {money(s.net_2x)} | {money(s.net_wo_best)} | "
            f"{s.months_up}/{s.months} |", "",
            "- Net by year: " + ", ".join(f"{y} {money(v)}" for y, v in s.by_year.items()),
            "- Exits: " + ", ".join(f"{k} {v}" for k, v in s.reasons.most_common()), "",
            "## Verdict", "",
            f"- W (watchlist beats a random NIFTY 50 stock): **{'PASS' if not vw else 'FAIL'}**"
            + (f" ({'; '.join(vw)})" if vw else ""),
            f"- T (trading the picks after costs): **{'PASS' if not vt else 'FAIL'}**"
            + (f" ({'; '.join(vt)})" if vt else ""), "",
            "Whatever the verdict, the 09:20 alert stays PAPER. A FAIL is recorded, not tuned."]
    return "\n".join(out) + "\n", not vw, not vt
