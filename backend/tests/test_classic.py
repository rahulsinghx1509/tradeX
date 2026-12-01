"""CL-1.0: triggers use only past days, legs and strikes, 3-day trades, costs and the pass bar."""

import math
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from app import classic as K
from app.classic import engine as E
from app.classic import report as R
from app.premium import engine as PE
from app.services import option_metrics as om

DAYS = [d.date() for d in pd.bdate_range("2024-01-01", "2024-03-29")]
EXPIRIES = [d.date() for d in pd.date_range("2024-01-04", "2024-04-25", freq="7D")]  # Thursdays
IV = 0.13


def spot_path(trend: float = 0.004) -> pd.Series:
    """Rising NIFTY (a breakout every few days) from 21,000."""
    idx = pd.to_datetime(DAYS)
    return pd.Series(21000 * np.exp(trend * np.arange(len(idx))), index=idx)


def frame(spot: pd.Series) -> pd.DataFrame:
    rows = []
    for d in DAYS:
        s = float(spot[pd.Timestamp(d)])
        exps = [e for e in EXPIRIES if e >= d][:2]
        atm = round(s / 50) * 50
        for e in exps:
            t = max((e - d).days, 0.2) / 365
            for k in np.arange(atm - 1500, atm + 1550, 50.0):
                for kind in ("CE", "PE"):
                    px = max(0.05, round(om.black76(s, k, t, IV, kind == "CE"), 2))
                    rows.append(dict(trade_date=d, instrument=kind, expiry_date=e, strike=k,
                                     close=px, settle=px, volume=100))
    return pd.DataFrame(rows)


def flat_vix(level: float) -> pd.Series:
    return pd.Series(level, index=pd.to_datetime(DAYS))


def test_breakout_uses_only_days_before_entry():
    s = pd.Series(100.0, index=pd.to_datetime(DAYS))
    d = DAYS[30]
    assert E.breakout(s, d) is None
    s2 = s.copy()
    s2[pd.Timestamp(d)] = 200.0  # the entry day itself never counts
    assert E.breakout(s2, d) is None
    s2[pd.Timestamp(DAYS[29])] = 101.0
    assert E.breakout(s2, d) == "BULL"
    s2[pd.Timestamp(DAYS[29])] = 99.0
    assert E.breakout(s2, d) == "BEAR"
    assert E.breakout(s.iloc[:10], DAYS[10]) is None  # too little history


def test_vol_state_cheap_rich_missing_and_vj():
    s = spot_path(0.0) * np.exp(np.random.default_rng(3).normal(0, 0.008, len(DAYS)))
    d = DAYS[40]
    hv = PE.hv20(s, d)
    assert E.vol_state(s, flat_vix(hv - 2), d) == "CHEAP_VOL"
    assert E.vol_state(s, flat_vix(hv + 2), d) == "RICH_VOL"
    assert E.vol_state(s, None, d) is None
    jump = flat_vix(hv + 2)
    jump[pd.Timestamp(DAYS[39])] = (hv + 2) * 1.2  # VIX jump: no selling (VJ-1.0)
    assert E.vol_state(s, jump, d) is None
    stale = flat_vix(hv + 2).iloc[:30]
    assert E.vol_state(s, stale, d) is None


def test_strikes_for_every_structure():
    s = spot_path()
    book = E.Book(frame(s))
    d = DAYS[25]
    exp = [e for e in EXPIRIES if e > d][1]
    s0 = float(s[pd.Timestamp(d)])
    for code, (_, _, spec) in K.ALL.items():
        legs, atm, sp = E.open_legs(book, d, exp, s0, spec)
        off = max(50.0, round(sp / 2 / 50) * 50)
        wing = max(100.0, round(sp / 50) * 50)
        assert abs(atm - s0) <= 25
        want = [E.strike_for(p, atm, off, wing) for _, p, _ in spec]
        assert [lg.strike for lg in legs] == want, code
        assert [lg.side for lg in legs] == [x for _, _, x in spec]
    bcs, _, _ = E.open_legs(book, d, exp, s0, K.ALL["BCS"][2])
    assert bcs[1].strike - bcs[0].strike == off


def test_worst_loss_capped_or_unlimited():
    calls = [E.Leg("CE", 21000, 1, 200.0), E.Leg("CE", 21200, -1, 120.0)]
    assert E._worst_loss(calls, 80.0) == pytest.approx(80 * K.LOT)  # debit spread: the debit
    fly = [E.Leg("CE", 21000, -1, 150), E.Leg("PE", 21000, -1, 150),
           E.Leg("CE", 21300, 1, 30), E.Leg("PE", 20700, 1, 30)]
    assert E._worst_loss(fly, -240.0) == pytest.approx((300 - 240) * K.LOT)
    naked = [E.Leg("CE", 21000, -1, 150), E.Leg("PE", 21000, -1, 150)]
    assert math.isnan(E._worst_loss(naked, -300.0))


def test_long_call_trades_hold_three_days_without_overlap():
    s = spot_path()
    book = E.Book(frame(s))
    sk = {}
    sig = E.signals(book.days, s, flat_vix(12.0))
    trades = E.build("LC", book, s, sig, sk)
    assert len(trades) >= 5
    for a, b in zip(trades, trades[1:], strict=False):
        assert b.entry_day > a.exit_day
    for t in trades:
        i = book.days.index(t.entry_day)
        assert t.exit_day == book.days[i + K.HOLD_DAYS] and t.expiry > t.exit_day
        assert "BULL" in sig[t.entry_day]
        lg = t.legs[0]
        assert t.gross == pytest.approx((lg.exit - lg.entry) * K.LOT)
        assert t.net < t.gross and t.net_2x < t.net
        assert t.costs == pytest.approx(t.gross - t.net)
    assert sum(t.gross for t in trades) > 0  # NIFTY kept rising: calls gained
    assert E.build("LP", book, s, sig, {}) == []  # no breakdown in a rising market


def test_build_all_and_report():
    s = spot_path()
    book = E.Book(frame(s))
    sk = {}
    trades = E.build_all(book, s, flat_vix(5.0), sk)  # VIX far below HV20? only if HV>5
    md = R.to_markdown(trades, sk, {"first": DAYS[0], "last": DAYS[-1], "spot_last": DAYS[-1],
                                    "vix_last": DAYS[-1]}, "now")
    assert "## Verdict" in md and "**FAIL**" in md  # far too few trades to pass
    assert "Covered call and protective put are not tested" in md
    df = E.to_frame(trades)
    assert set(df.code) <= set(K.ALL)


def _fake(nets: list[float], start=date(2020, 1, 3)) -> list[E.Trade]:
    out = []
    for i, n in enumerate(nets):
        d = start + timedelta(days=7 * i)
        out.append(E.Trade("LC", d, d + timedelta(days=3), d + timedelta(days=6), 1, 1, 1, 300,
                           150, gross=n + 200, net=n, net_2x=n - 50, costs=200, premium_at_risk=9000))
    return out


def test_bar_pass_and_each_failure():
    s = E.summarize(_fake([1500, -1000] * 200))
    assert s["verdict"] == "PASS", s["checks"]
    assert not E.summarize(_fake([1500, -1000] * 20))["checks"]["trades"]
    assert not E.summarize(_fake([1050, -1000] * 200))["checks"]["pf"]
    assert not E.summarize(_fake([-1000] * 25 + [1500, -1000] * 200))["checks"]["dd"]
    assert not E.summarize(_fake([-100] * 300 + [20000] * 5))["checks"]["drop5"]
    # each month: 3 small losses, 1 big win -> net up every month; then flip: most months down
    few_big = ([-300, -300, -300, 3000] * 100)
    assert E.summarize(_fake(few_big))["checks"]["months"]
    lumpy = [-200] * 8 + [2500] * 1
    s = E.summarize(_fake(lumpy * 45))
    assert s["net"] > 0 and not s["checks"]["months"]


def test_no_trade_rules_fixed():
    assert (K.HOLD_DAYS, K.BREAKOUT_DAYS, K.LOT, K.MIN_TRADES, K.PF_MIN) == (3, 20, 65, 60, 1.10)
    assert set(K.STRATEGIES) == {"LC", "LP", "BCS", "BPS", "LSD", "LSG", "HSD", "HSG"}
