"""T5-1.0 top-5 NIFTY 50 morning picks: readings, points, market filter, exits, backtest, live."""

import inspect
from datetime import UTC, date, datetime, time, timedelta

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import select

from app import top5 as T
from app.core.market_time import IST, trading_days
from app.db.models import SignalTrade, StockPick
from app.live import engine as LE
from app.live.report_card import render_png
from app.stocks import store as SS
from app.top5 import engine as E
from app.top5 import live as LV
from app.top5 import report as R

DAYS = trading_days(date(2026, 5, 4), date(2026, 11, 3))
DAY = DAYS[-1]


# ----------------------------------------------------------------------------- synthetic market
def _closes(sym: str) -> list[float]:
    n = len(DAYS)
    if sym == "NIFTY":
        return [20000 * 1.001 ** k for k in range(n)]
    if sym == "DOWN":
        return [1000 * 0.997 ** k for k in range(n)]
    out = [1000 * 1.004 ** k for k in range(n)]
    if sym == "UP":  # three falling days right before DAY: an RSI(2) dip in an uptrend
        for k in (n - 4, n - 3, n - 2):
            out[k] = out[k - 1] * 0.985
    return out


def _day_bars(sym: str, k: int):
    """75 five-minute bars (start time IST, o, h, l, c, v) for day index k."""
    closes = _closes(sym)
    d, prev = DAYS[k], closes[k - 1] if k else closes[0]
    rows = []
    if d == DAY and sym in ("UP", "NIFTY", "FLAT"):
        o1 = prev * (1.001 if sym == "NIFTY" else 1.005)
        c1 = o1 * 1.002
        path = [c1 * (1 + 0.001 * i) for i in range(75)]  # rises 0.1% a bar after 09:20
        px = [o1] + path
        for i in range(75):
            o, c = px[i], px[i + 1]
            v = 3000.0 if i == 0 and sym == "UP" else 1000.0
            rows.append((i, o, max(o, c) * 1.0002, min(o, c) * 0.9998, c, v))
    else:
        close = closes[k]
        for i in range(75):
            o = prev + (close - prev) * i / 75
            c = prev + (close - prev) * (i + 1) / 75
            rows.append((i, o, max(o, c) * 1.0002, min(o, c) * 0.9998, c, 1000.0))
    t0 = datetime.combine(d, time(9, 15), tzinfo=IST)
    return [(t0 + timedelta(minutes=5 * i), o, h, lo, c, v) for i, o, h, lo, c, v in rows]


def frame(sym: str, upto: int | None = None) -> pd.DataFrame:
    rows = [b for k in range(len(DAYS) if upto is None else upto) for b in _day_bars(sym, k)]
    df = pd.DataFrame(rows, columns=["time", "open", "high", "low", "close", "volume"]).set_index("time")
    df.index = pd.DatetimeIndex(df.index)
    df["day"] = df.index.date
    return df


def bars(day, spec):
    """spec: list of (start 'HH:MM', o, h, l, c)."""
    rows = [(datetime.combine(day, time.fromisoformat(t), tzinfo=IST), o, h, lo, c, 100.0)
            for t, o, h, lo, c in spec]
    df = pd.DataFrame(rows, columns=["time", "open", "high", "low", "close", "volume"]).set_index("time")
    df.index = pd.DatetimeIndex(df.index)
    df["day"] = df.index.date
    return df


# ----------------------------------------------------------------------------- readings / points
def test_points_reward_a_dip_in_an_uptrend_and_gates_drop_downtrends():
    nifty = E.daily_bars(frame("NIFTY"))
    up = E.readings(E.daily_bars(frame("UP")), nifty)
    down = E.readings(E.daily_bars(frame("DOWN")), nifty)
    p = E.score_row("UP", DAY, up.loc[DAY])
    assert p is not None and p.points >= T.MIN_POINTS
    assert any("RSI(2)" in w for w in p.reasons) and "first 5 minutes green" in p.reasons
    assert up.loc[DAY, "rvol"] == pytest.approx(3.0)
    assert E.score_row("DOWN", DAY, down.loc[DAY]) is None  # below its 50-day average


def test_readings_use_only_what_is_known_at_0920():
    """Changing DAY's later bars must not change DAY's readings (no look-ahead)."""
    nifty = E.daily_bars(frame("NIFTY"))
    df = frame("UP")
    a = E.readings(E.daily_bars(df), nifty).loc[DAY]
    late = df.index.map(lambda t: t.date() == DAY and t.time() >= time(9, 20))
    df.loc[late, ["open", "high", "low", "close"]] *= 0.9
    b = E.readings(E.daily_bars(df), nifty).loc[DAY]
    pd.testing.assert_series_equal(a, b)


def test_missing_reading_big_gap_or_split_makes_a_stock_ineligible():
    nifty = E.daily_bars(frame("NIFTY"))
    row = E.readings(E.daily_bars(frame("UP")), nifty).loc[DAY].copy()
    assert E.score_row("UP", DAY, row) is not None
    for k, v in (("rvol", np.nan), ("gap_pct", 3.5), ("split_recent", True), ("n_closes", 30)):
        r = row.copy()
        r[k] = v
        assert E.score_row("UP", DAY, r) is None, k


def test_rank_keeps_min_points_and_top_five_in_order():
    cands = [E.Pick(f"S{i}", DAY, pts, rs, [], 100, 100, 1) for i, (pts, rs) in
             enumerate([(7, 0.1), (3, 9.0), (5, 0.2), (5, 0.9), (4, 0), (6, -1), (4, 0.5), (4, 0.4)])]
    ranked = E.rank(cands)
    assert [p.symbol for p in ranked] == ["S0", "S5", "S3", "S2", "S6"]
    assert [p.rank for p in ranked] == [1, 2, 3, 4, 5]


def test_market_filter():
    nr = E.nifty_readings(E.daily_bars(frame("NIFTY")))
    assert E.market_block(nr, DAY, False) is None
    assert "VIX" in E.market_block(nr, DAY, True)
    bad = nr.copy()
    bad.loc[DAY, "prev_day_pct"] = -2.0
    assert "fell" in E.market_block(bad, DAY, False)
    bad = nr.copy()
    bad.loc[DAY, "open_move_pct"] = -1.2
    assert "09:20" in E.market_block(bad, DAY, False)
    assert "missing" in E.market_block(nr.drop(index=DAY), DAY, False)


# ----------------------------------------------------------------------------- the trade
def test_plan_clamps_the_stop_and_sizes_by_risk():
    p = E.plan(1000.0, atr=2.0)  # 0.5 x ATR = 1 -> clamped up to 0.5% = 5
    assert p.stop == pytest.approx(995) and p.target == pytest.approx(1007.5)
    assert p.qty == 100  # min(1000 / 5, 1e5 / 1000)
    p = E.plan(1000.0, atr=100.0)  # 50 -> clamped down to 2% = 20
    assert p.stop == pytest.approx(980) and p.qty == 50


def test_exits_stop_target_both_and_square_off():
    d = DAY
    atr = 2.0  # stop 995, target 1007.5 on a 1000 entry
    tgt = E.simulate(bars(d, [("09:15", 990, 999, 989, 998), ("09:20", 1000, 1002, 999, 1001),
                              ("09:25", 1001, 1008, 1000, 1007)]), d, atr)
    assert (tgt.reason, tgt.exit, tgt.entry) == ("TARGET", 1007.5, 1000)
    stop = E.simulate(bars(d, [("09:20", 1000, 1001, 994, 996)]), d, atr)
    assert (stop.reason, stop.exit) == ("STOP", 995)
    both = E.simulate(bars(d, [("09:20", 1000, 1010, 990, 1000)]), d, atr)
    assert both.reason == "STOP"  # both touched: the stop counts
    gap = E.simulate(bars(d, [("09:20", 1000, 1001, 999, 1000), ("09:25", 990, 991, 989, 990)]), d, atr)
    assert (gap.reason, gap.exit) == ("STOP", 990)  # opened below the stop: filled at the open
    sq = E.simulate(bars(d, [("09:20", 1000, 1001, 999, 1000), ("14:55", 1003, 1004, 1002, 1003),
                             ("15:00", 1004, 1005, 1003, 1004)]), d, atr)
    assert (sq.reason, sq.exit, sq.close_1500) == ("SQUARE_OFF", 1004, 1004)
    assert sq.net < sq.gross and sq.net_2x < sq.net
    none = E.simulate(bars(d, [("09:15", 1000, 1001, 999, 1000)]), d, atr)
    assert none.reason == "NO_ENTRY" and none.net is None


def test_live_exit_never_uses_a_bar_before_it_closes():
    d = DAY
    b = bars(d, [("09:20", 1000, 1001, 999, 1000), ("09:25", 1001, 1010, 1000, 1009)])
    at = lambda h, m, s=0: datetime.combine(d, time(h, m, s), tzinfo=IST)  # noqa: E731
    o = E.simulate(b, d, 2.0, as_of=at(9, 29))
    assert o.entry == 1000 and o.exit is None  # the 09:25 bar is still open
    o = E.simulate(b, d, 2.0, as_of=at(9, 30, 5))
    assert o.reason == "TARGET"


# ----------------------------------------------------------------------------- backtest + report
def test_backtest_picks_the_dip_and_reports_both_verdicts():
    stocks = {s: frame(s) for s in ("UP", "DOWN", "FLAT")}
    days = E.backtest(stocks, frame("NIFTY"), lambda d: False, log=lambda _: None)
    last = [d for d in days if d.day == DAY][0]
    assert last.blocked is None and last.picks[0].symbol == "UP"
    assert last.outcomes[0].reason == "TARGET" and last.outcomes[0].net > 0
    assert len(last.all_returns) == 3
    text, w_ok, t_ok = R.markdown(days, 3, "VIX test")
    assert "## Verdict" in text and "random" in text
    assert w_ok and t_ok  # a steady synthetic uptrend: both parts pass
    few, _, t_few = R.markdown([d for d in days if d.day >= DAYS[-20]], 3, "VIX test")
    assert t_few is False and "only" in few  # fewer than 100 trades
    blocked = E.backtest(stocks, frame("NIFTY"), lambda d: True, log=lambda _: None)
    assert all(d.blocked and not d.picks for d in blocked)


# ----------------------------------------------------------------------------- live
class Notes:
    def __init__(self):
        self.msgs = []

    def send(self, text):
        self.msgs.append(text)


class ClockGroww:
    """Serves the synthetic 5-minute candles that have STARTED by the clock."""

    def __init__(self):
        self.clock = None
        self.calls = 0

    def get_historical_candles(self, exchange, segment, groww_symbol, start_time, end_time,
                               candle_interval):
        assert candle_interval == "5minute"
        self.calls += 1
        sym = groww_symbol.removeprefix("NSE-")
        s, e = date.fromisoformat(start_time[:10]), date.fromisoformat(end_time[:10])
        rows = []
        for k, d in enumerate(DAYS):
            if s <= d <= e:
                for t, o, h, lo, c, v in _day_bars(sym, k):
                    if self.clock is None or t <= self.clock:
                        rows.append([t.strftime("%Y-%m-%d %H:%M:%S"), o, h, lo, c, v, None])
        return {"candles": rows}


def _members(session):
    SS.save_members(session, [("UP", "NIFTY 50", "NSE-UP"), ("DOWN", "NIFTY 50", "NSE-DOWN"),
                              ("FLAT", "NIFTY 50", "NSE-FLAT"), ("NXT", "NIFTY Next 50", "NSE-NXT")])
    session.commit()


def _live_day(session, g, notes, monkeypatch, vix_ok=True, until=time(15, 6)):
    monkeypatch.setattr(LV, "vix_blocked", lambda vix, day: not vix_ok)
    state = LV.Top5State()
    t = datetime.combine(DAY, time(8, 50), tzinfo=IST)
    end = datetime.combine(DAY, until, tzinfo=IST)
    while t <= end:
        g.clock = t
        LV.step(session, g, notes, state, t.astimezone(UTC))
        t += timedelta(minutes=1)
    return state


def test_live_day_equals_the_backtest_and_numbers_after_option_trades(session, monkeypatch):
    _members(session)
    # an option trade earlier today already took number 01
    session.add(SignalTrade(trade_no=f"{DAY:%Y%m%d}-01", strategy="ORB-1.0", trade_date=DAY,
                            mode="ATM_BUY", signal_time=datetime(2026, 11, 3, 4, 0, tzinfo=UTC),
                            direction=1, side="BUY", option_type="CE", strike=24000,
                            expiry_date=DAY, groww_symbol="X", lot_size=65,
                            entry_time=datetime(2026, 11, 3, 4, 1, tzinfo=UTC), entry_price=100,
                            entry_fill=100.5, exit_plan="x", status="OPEN", stale_exit=False,
                            created_at=datetime(2026, 11, 3, 4, 1, tzinfo=UTC)))
    session.commit()
    g, notes = ClockGroww(), Notes()
    _live_day(session, g, notes, monkeypatch)
    rows = LV.today_rows(session, DAY)
    bt = E.backtest({s: frame(s) for s in ("UP", "DOWN", "FLAT")}, frame("NIFTY"), lambda d: False,
                    log=lambda _: None)
    want = [d for d in bt if d.day == DAY][0]
    assert [r.symbol for r in rows] == [p.symbol for p in want.picks] and rows[0].symbol == "UP"
    # one sequence across option trades and picks: 01 was the option trade
    assert [r.trade_no for r in rows] == [f"{DAY:%Y%m%d}-{n:02d}" for n in range(2, len(rows) + 2)]
    pick_msgs = [m for m in notes.msgs if "Top-5 morning picks" in m]
    assert len(pick_msgs) == 1 and "UP" in pick_msgs[0] and "not a prediction" in pick_msgs[0]
    assert sum("· EXIT ·" in m for m in notes.msgs) == len(rows)
    for r, o in zip(rows, want.outcomes, strict=True):  # live result == the backtest's
        assert r.status == "CLOSED" and r.exit_reason == o.reason
        assert float(r.entry_price) == pytest.approx(o.entry)
        assert float(r.exit_price) == pytest.approx(o.exit)
        assert float(r.net_pnl) == pytest.approx(o.net, abs=0.01)
        assert r.qty == o.qty


def test_live_restart_does_not_send_the_picks_twice(session, monkeypatch):
    _members(session)
    g, notes = ClockGroww(), Notes()
    _live_day(session, g, notes, monkeypatch, until=time(9, 30))
    _live_day(session, g, notes, monkeypatch, until=time(9, 40))  # a fresh state = a restart
    assert sum("Top-5 morning picks" in m for m in notes.msgs) == 1
    assert len({r.symbol for r in LV.today_rows(session, DAY)}) == len(LV.today_rows(session, DAY)) >= 1


def test_missing_vix_means_no_picks(session, monkeypatch):
    _members(session)
    g, notes = ClockGroww(), Notes()
    _live_day(session, g, notes, monkeypatch, vix_ok=False, until=time(9, 30))
    assert LV.today_rows(session, DAY) == []
    assert any("NO PICKS" in m and "VIX" in m for m in notes.msgs)


def test_day_report_lists_picks_in_the_total_and_picture(session, monkeypatch):
    _members(session)
    g, notes = ClockGroww(), Notes()
    _live_day(session, g, notes, monkeypatch)
    picks = LE.day_picks(session, DAY)
    text = LE.summary_message(DAY, [], [], picks=picks)
    assert f"#{picks[0].trade_no} T5-1.0" in text
    total = [ln for ln in text.splitlines() if ln.startswith("TOTAL")][0]
    assert f"({len(picks)} closed)" in total
    assert render_png(DAY, [], [], picks)[:4] == b"\x89PNG"


def test_no_order_code():
    for mod in (E, LV, R):
        src = inspect.getsource(mod).lower()
        assert "place_order" not in src and "modify_order" not in src and "cancel_order" not in src
    assert select(StockPick).column_descriptions  # table exists in the models
