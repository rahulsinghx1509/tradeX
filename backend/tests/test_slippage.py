"""SL-1.0: live quote sampler and the real-slippage report (quotes only, never orders)."""

from datetime import UTC, date, datetime

import pandas as pd

from app.db.models import MinuteCandle, QuoteSample, SignalTrade
from app.slippage import report as RP
from app.slippage import sampler as SM

DAY = date(2026, 12, 2)  # a Wednesday
NOW = datetime(2026, 12, 2, 4, 30, 5, tzinfo=UTC)  # 10:00:05 IST, a 15-minute sample minute


class FakeClient:
    def __init__(self):
        self.quotes = []

    def get_all_instruments(self):
        rows = []
        for k in range(25300, 26001, 50):
            for ot in ("CE", "PE"):
                rows.append(dict(exchange="NSE", segment="FNO", underlying_symbol="NIFTY",
                                 instrument_type=ot, expiry_date="2026-12-08", strike_price=k,
                                 groww_symbol=f"NSE-NIFTY-08Dec26-{k}-{ot}",
                                 trading_symbol=f"NIFTY26D08{k}{ot}"))
        rows.append(dict(exchange="NSE", segment="CASH", underlying_symbol="", instrument_type="EQ",
                         expiry_date=None, strike_price=None, groww_symbol="NSE-X", trading_symbol="X"))
        return pd.DataFrame(rows)

    def get_quote(self, exchange, segment, trading_symbol):
        self.quotes.append(trading_symbol)
        return {"last_price": 120.0, "bid_price": 119.9, "offer_price": 120.1,
                "bid_quantity": 750, "offer_quantity": 975}


def _spot(session, close=25612.0):
    session.add(MinuteCandle(groww_symbol="NSE-NIFTY", trade_date=DAY,
                             candle_time=datetime(2026, 12, 2, 4, 29, tzinfo=UTC), open=close,
                             high=close, low=close, close=close))
    session.commit()


def test_parse_quote_keeps_missing_missing():
    q = SM.parse_quote({"last_price": 10, "bid_price": 0, "offer_price": None})
    assert q["bid"] is None and q["ask"] is None and q["ltp"] == 10
    q = SM.parse_quote({"depth": {"buy": [{"price": 9.9, "quantity": 65}],
                                  "sell": [{"price": 10.1, "quantity": 130}]}})
    assert (q["bid"], q["ask"], q["bid_qty"], q["ask_qty"]) == (9.9, 10.1, 65, 130)


def test_sample_strikes_around_atm():
    assert SM.sample_strikes(25612) == [25200, 25400, 25500, 25600, 25700, 25800, 26000]


def test_step_samples_14_quotes_once_per_sample_minute(session):
    _spot(session)
    c, st = FakeClient(), SM.SamplerState()
    SM.step(session, c, st, NOW)
    SM.step(session, c, st, NOW.replace(second=35))  # second look in the same minute: no new sample
    rows = session.query(QuoteSample).all()
    # strikes 25200..26000 listed only from 25300 -> 25200 has no contract: 6 strikes x 2 = 12
    assert len(rows) == 12 and {r.kind for r in rows} == {"SAMPLE"}
    assert all(float(r.bid) == 119.9 and float(r.ask) == 120.1 for r in rows)


def test_fresh_paper_entry_is_quoted_once_and_stale_one_is_not(session):
    _spot(session)
    common = dict(strategy="ET-1.0", trade_date=DAY, mode="ATM_BUY", direction=1, side="BUY",
                  option_type="CE", strike=25600, expiry_date=date(2026, 12, 8),
                  groww_symbol="NSE-NIFTY-08Dec26-25600-CE", lot_size=65, entry_fill=121.0,
                  exit_plan="x", status="OPEN", stale_exit=False, created_at=NOW)
    session.add(SignalTrade(trade_no="20261202-01", signal_time=datetime(2026, 12, 2, 4, 30, tzinfo=UTC),
                            entry_time=datetime(2026, 12, 2, 4, 30, tzinfo=UTC), entry_price=119.5, **common))
    session.add(SignalTrade(trade_no="20261202-02", signal_time=datetime(2026, 12, 2, 4, 0, tzinfo=UTC),
                            entry_time=datetime(2026, 12, 2, 4, 0, tzinfo=UTC), entry_price=110.0, **common))
    session.commit()
    c, st = FakeClient(), SM.SamplerState()
    SM.step(session, c, st, NOW.replace(minute=31))  # not a sample minute
    SM.step(session, c, st, NOW.replace(minute=32))
    ev = session.query(QuoteSample).filter(QuoteSample.kind == "ENTRY").all()
    assert [e.trade_no for e in ev] == ["20261202-01"]
    assert float(ev[0].ref_price) == 119.5 and ev[0].side == "BUY"


def test_report_measures_buy_at_ask_against_reference():
    rows = []
    for i in range(25):
        rows.append(dict(at=NOW, kind="ENTRY", trade_no=f"n{i}", strategy="ET-1.0", side="BUY", strike=25600,
                         option_type="CE", spot=25610, ref=120.0, ltp=120.2, bid=120.1, ask=120.3,
                         bid_qty=500, ask_qty=500, lot=65))
    df = pd.DataFrame(rows)
    text, mult = RP.build(df)
    # measured 0.3 pt vs model 0.005 * 120 + 0.5 = 1.1 pt
    assert abs(mult - 0.3 / 1.1) < 1e-9
    assert "Measured multiplier" in text


def test_report_with_no_readings():
    text, mult = RP.build(pd.DataFrame(columns=["at", "kind", "trade_no", "strategy", "side", "strike",
                                                "option_type", "spot", "ref", "ltp", "bid", "ask",
                                                "bid_qty", "ask_qty", "lot"]))
    assert mult is None and "Not enough readings" in text
