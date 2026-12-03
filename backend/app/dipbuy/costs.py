"""DM-1.0 delivery cost stack (rules D9 in __init__). Every rate NOT_VERIFIED."""

from __future__ import annotations

from datetime import date

EXCHANGE_CHANGE = date(2024, 10, 1)
DP_CHARGE = 13.50
GST = 0.18


def _brokerage(value: float) -> float:
    return min(20.0, max(5.0, 0.001 * value))


def round_trip(buy_value: float, sell_value: float, sell_day: date, etf: bool) -> float:
    """₹ charges for one buy order and one sell order (no slippage)."""
    exch_rate = 0.0000322 if sell_day < EXCHANGE_CHANGE else 0.0000297
    brokerage = _brokerage(buy_value) + _brokerage(sell_value)
    exchange = (buy_value + sell_value) * exch_rate
    sebi = (buy_value + sell_value) * 10 / 1e7
    stt = sell_value * 0.00001 if etf else (buy_value + sell_value) * 0.001
    stamp = buy_value * 0.00015
    gst = (brokerage + exchange + sebi + DP_CHARGE) * GST
    return round(brokerage + exchange + sebi + stt + stamp + DP_CHARGE + gst, 2)
