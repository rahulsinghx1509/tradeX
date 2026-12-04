"""DM-1.0 daily dip-buy: indicators, fills on the next open, exits, slots, split guard, costs, bar."""

from datetime import date, timedelta

import numpy as np
import pandas as pd

from app import dipbuy as D
from app.dipbuy import costs as C
from app.dipbuy import engine as E
from app.dipbuy import store as ST


def _bars(closes, opens=None, start=date(2020, 1, 1)):
    days = [start + timedelta(days=i) for i in range(len(closes))]
    opens = closes if opens is None else opens
    return pd.DataFrame({"trade_date": days, "open": np.array(opens, float),
                         "close": np.array(closes, float)})


def _uptrend_with_dip(n=260, dip_at=230):
    c = list(np.linspace(100, 150, n))
    c[dip_at], c[dip_at + 1] = c[dip_at - 1] * 0.97, c[dip_at - 1] * 0.95  # two down days
    for i in range(dip_at + 2, n):
        c[i] = c[dip_at - 1] * 1.01 + (i - dip_at) * 0.1  # bounce
    return c


def test_rsi_wilder_bounds_and_all_up():
    s = pd.Series([1, 2, 3, 4, 5], dtype=float)
    r = E.rsi_wilder(s)
    assert r.iloc[-1] == 100.0
    down = E.rsi_wilder(pd.Series([5, 4, 3, 2, 1], dtype=float))
    assert down.iloc[-1] == 0.0


def test_signal_needs_sma200_and_low_rsi():
    b, _ = E.indicators(_bars(_uptrend_with_dip()))
    assert not b["signal"].iloc[:199].any()  # no SMA200 yet
    assert b["signal"].iloc[230] and b["signal"].iloc[231]  # the down days, still above SMA200


def test_entry_next_open_exit_after_close_above_sma5():
    res = E.run({"AAA": _bars(_uptrend_with_dip())}, D.SLOTS, D.SLOT_RUPEES)
    t = res.trades[0]
    days = _bars(_uptrend_with_dip())["trade_date"]
    assert t.signal_day == days[230] and t.entry_day == days[231]
    assert t.reason in ("SMA5", "TIME") and t.exit_day > t.entry_day
    assert t.qty == int(D.SLOT_RUPEES // t.entry)
    assert abs(t.net - (t.gross - t.slip - t.charges)) < 0.01


def test_time_exit_after_hold_max_days():
    c = _uptrend_with_dip()
    for i in range(232, 260):
        c[i] = c[231] * (1 - 0.001 * (i - 231))  # keeps drifting down: never above SMA5
    c = [x if i < 232 else max(x, 0) for i, x in enumerate(c)]
    res = E.run({"AAA": _bars(c)}, 5, 20_000)
    t = res.trades[0]
    assert t.reason == "TIME" and t.days_held == D.HOLD_MAX


def test_slots_limit_and_lowest_rsi_first():
    c = _uptrend_with_dip()
    deeper = list(c)
    deeper[230] = c[229] * 0.90
    data = {"AAA": _bars(c), "BBB": _bars(deeper)}
    res = E.run(data, 1, 20_000)
    assert res.trades[0].symbol == "BBB" and res.full_days >= 1


def test_split_restarts_indicators_and_drops_held_trade():
    c = _uptrend_with_dip()
    c[233:] = [x / 2 for x in c[233:]]  # 1:2 split while held (entered on day 232)
    res = E.run({"AAA": _bars(c)}, 5, 20_000)
    assert res.suspects and res.suspects[0][0] == "AAA"
    assert res.dropped == 1


def test_missing_open_is_no_fill():
    c = _uptrend_with_dip()
    o = list(c)
    o[231] = float("nan")
    res = E.run({"AAA": _bars(c, o)}, 5, 20_000)
    assert res.no_fill == 1


def test_costs_stock_vs_etf():
    stock = C.round_trip(20_000, 20_200, date(2025, 1, 2), etf=False)
    etf = C.round_trip(20_000, 20_200, date(2025, 1, 2), etf=True)
    assert 95 < stock < 115  # ~₹40 STT + ₹40 brokerage + DP + stamp + GST
    assert etf < stock - 35  # no STT on the buy, tiny on the sell


def test_summary_checks_and_verdict():
    tr = [E.Trade("A", date(2020, 1, d), date(2020, 1, d), date(2020, 1, d + 1), 10, 100, 101, 5, 2, "SMA5",
                  1000, 10, 50, 940, 930) for d in range(1, 28)]
    s = E.summarize(tr)
    assert s["verdict"] == "FAIL" and not s["checks"]["trades >= 60"] and s["checks"]["max DD < ₹20k"]


def test_store_roundtrip(session):
    class Cd:
        def __init__(self, t, o, c):
            self.time, self.open, self.high, self.low, self.close, self.volume = t, o, o, c, c, 5
    from datetime import UTC, datetime
    ST.save(session, "NIFTYBEES", [Cd(datetime(2025, 1, 2, 3, 45, tzinfo=UTC), 260.0, 261.0)])
    session.commit()
    assert ST.last_day(session, "NIFTYBEES") == date(2025, 1, 2)
    got = ST.load(session, ["NIFTYBEES"])["NIFTYBEES"]
    assert float(got["close"].iloc[0]) == 261.0


def test_buy_and_hold_reference():
    bh = E.buy_and_hold(_bars([100, 110, 120]), date(2020, 1, 1))
    assert bh["net"] > 0 and bh["end"] == date(2020, 1, 3)


# ----------------------------------------------------------------------------- DM-2.0 swing
def test_swing_signals_are_a_subset_of_dm1():
    c = _uptrend_with_dip()
    s10, _ = E.indicators(_bars(c))
    s5, _ = E.indicators(_bars(c), D.W_RSI_BELOW)
    assert not (s5["signal"] & ~s10["signal"]).any()
    assert s5["signal"].sum() <= s10["signal"].sum()


def test_swing_sma5_exit_waits_for_hold_min():
    data = {"AAA": _bars(_uptrend_with_dip())}
    quick = E.run(data, 5, 20_000)
    swing = E.run(data, D.W_SLOTS, D.W_SLOT_RUPEES, rsi_below=100.0,
                  hold_min=D.W_HOLD_MIN, hold_max=D.W_HOLD_MAX)
    assert quick.trades[0].days_held < D.W_HOLD_MIN  # DM-1.0 is out early on the bounce
    t = swing.trades[0]
    assert t.reason == "SMA5" and t.days_held == D.W_HOLD_MIN
    assert t.qty == int(D.W_SLOT_RUPEES // t.entry)


def test_swing_time_exit_at_hold_max():
    c = _uptrend_with_dip()
    for i in range(232, 260):
        c[i] = c[231] * (1 - 0.001 * (i - 231))  # never closes above SMA5
    res = E.run({"AAA": _bars(c)}, D.W_SLOTS, D.W_SLOT_RUPEES, rsi_below=100.0,
                hold_min=D.W_HOLD_MIN, hold_max=D.W_HOLD_MAX)
    t = res.trades[0]
    assert t.reason == "TIME" and t.days_held == D.W_HOLD_MAX


# ----------------------------------------------------------------------------- DM-2.1 refinement
def test_market_filter_blocks_signals_on_days_nifty_is_below_its_200_day_average():
    c = _uptrend_with_dip()
    data = {"AAA": _bars(c)}
    days = _bars(c)["trade_date"]
    nifty_up = _bars(list(np.linspace(100, 200, len(c))))
    nifty_dn = _bars(list(np.linspace(200, 100, len(c))))
    assert all(E.market_ok(nifty_up).values()) and not any(E.market_ok(nifty_dn).values())
    assert len(E.market_ok(nifty_up)) == len(c) - D.SMA_LONG + 1
    base = E.run(data, 5, 20_000)
    up = E.run(data, 5, 20_000, entry_ok=E.market_ok(nifty_up))
    dn = E.run(data, 5, 20_000, entry_ok=E.market_ok(nifty_dn))
    assert [t.entry_day for t in up.trades] == [t.entry_day for t in base.trades]
    assert not dn.trades
    assert not E.run(data, 5, 20_000, entry_ok={}).trades  # no NIFTY data -> no buys
    assert days[230] in E.market_ok(nifty_up)
