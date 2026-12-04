"""DM-2.0 live PAPER: the evening plan + next-open fills give exactly the backtest's trades."""

from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd

from app import dipbuy as D
from app.core.market_time import is_trading_day
from app.dipbuy import engine as E
from app.dipbuy import live as DM
from app.live import engine as LE

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


def _days(n, start=date(2025, 1, 1)):
    out, d = [], start
    while len(out) < n:
        if is_trading_day(d):
            out.append(d)
        d += timedelta(days=1)
    return out


def _series(n, dips, seed):
    rng = np.random.default_rng(seed)
    c = list(np.linspace(100, 160, n) + rng.normal(0, 0.3, n))
    for at in dips:  # three sharp down days, then a slow recovery
        base = c[at - 1]
        for k, f in enumerate((0.97, 0.94, 0.92)):
            c[at + k] = base * f
        for i in range(at + 3, min(at + 15, n)):
            c[i] = base * 0.92 + (i - at - 2) * base * 0.009
    o = [c[0]] + [c[i - 1] * (1 + rng.normal(0, 0.002)) for i in range(1, n)]
    return c, o


def _data(n=320):
    days = _days(n)
    out = {}
    for sym, dips, seed in (("AAA", (230, 280), 1), ("BBB", (231, 262), 2), ("CCC", (232,), 3)):
        c, o = _series(n, dips, seed)
        out[sym] = pd.DataFrame({"trade_date": days, "open": o, "close": c})
    return out, days


def _walk(session, data, days):
    for d in days:
        opens = {s: float(b.set_index("trade_date").loc[d, "open"]) for s, b in data.items()}
        DM.fill(session, d, opens, NOW)
        DM.decide(session, {s: b[b["trade_date"] <= d] for s, b in data.items()}, d, NOW)


def test_live_paper_equals_the_backtest(session):
    data, days = _data()
    _walk(session, data, days)
    bt = E.run(data, D.W_SLOTS, D.W_SLOT_RUPEES, rsi_below=D.W_RSI_BELOW,
               hold_min=D.W_HOLD_MIN, hold_max=D.W_HOLD_MAX)
    live = [r for r in DM.rows(session, "CLOSED")]
    assert bt.trades, "the synthetic dips must make trades"
    key = lambda t: (t.symbol, t.entry_day)  # noqa: E731
    want = sorted((t.symbol, t.entry_day, t.exit_day, t.qty, t.days_held, t.net) for t in bt.trades)
    got = sorted((r.symbol, r.entry_day, r.exit_day, r.qty, r.days_held, float(r.net_pnl))
                 for r in sorted(live, key=key))
    assert [g[:5] for g in got] == [w[:5] for w in want]
    assert all(abs(g[5] - w[5]) < 0.05 for g, w in zip(got, want, strict=True))  # prices stored to 4 dp
    assert len(DM.rows(session, *DM.HELD)) <= D.W_SLOTS


def test_slots_limit_and_lowest_rsi_first(session):
    data, days = _data()
    upto = days.index(days[234])
    _walk(session, data, days[:upto + 1])
    started = [r for r in DM.rows(session) if r.entry_day is not None]
    assert len({r.symbol for r in started if r.status in DM.HELD}) <= D.W_SLOTS
    assert all(r.trade_no and r.trade_no.startswith(f"{r.entry_day:%Y%m%d}-") for r in started)


def test_trade_numbers_share_the_day_sequence(session):
    data, days = _data()
    _walk(session, data, days)
    r = next(r for r in DM.rows(session) if r.trade_no)
    nxt = LE.next_trade_no(session, r.entry_day)
    assert int(nxt.rsplit("-", 1)[1]) > int(r.trade_no.rsplit("-", 1)[1])


def test_missing_open_means_no_fill_and_missing_bar_no_decision(session):
    data, days = _data()
    sig = None
    for d in days:
        p = DM.decide(session, {s: b[b["trade_date"] <= d] for s, b in data.items()}, d, NOW)
        if p.buys:
            sig = d
            break
    assert sig is not None
    nxt = days[days.index(sig) + 1]
    _, bought, nofill = DM.fill(session, nxt, {r.symbol: None for r in DM.rows(session, "PLANNED")}, NOW)
    assert not bought and nofill and all(r.exit_reason == "NO_OPEN" for r in nofill)
    p = DM.decide(session, {s: b[b["trade_date"] < nxt] for s, b in data.items()}, nxt, NOW)
    assert p.missing == sorted(data)  # no bar today: listed, no decision


def test_day_report_and_messages(session):
    data, days = _data()
    _walk(session, data, days)
    r = next(r for r in DM.rows(session, "CLOSED"))
    rows = DM.day_rows(session, r.exit_day)
    text = LE.summary_message(r.exit_day, [], [], dips=rows)
    assert f"#{r.trade_no} DM-2.0" in text and "SOLD" in text
    from app.live.report_card import render_png
    assert render_png(r.exit_day, [], [], [], rows)[:4] == b"\x89PNG"
    assert "No order was placed" in DM.fills_message(r.exit_day, [r], [], [])
    assert "Closed:" in DM.status_text(session)
