"""Send a test alert on every configured channel (Telegram and/or email, see .env.example).

    python scripts/send_test_alert.py           # one short test message
    python scripts/send_test_alert.py --dummy   # 3 DUMMY alerts shaped like real ones:
                                                # an entry, its exit, a DM-2.0 evening plan
On the server: deploy/tradex.sh test-alert [--dummy]
"""

import argparse
import sys

import _bootstrap  # noqa: F401

from app.alerts.telegram import AlertError, ConsoleNotifier, get_notifier
from app.core.config import get_settings
from app.ema921.loader import ist_today

DUMMY = "DUMMY TEST, NOT A REAL SIGNAL"


def dummy_alerts(day) -> list[str]:
    """Made-up numbers in the same layout as the live alerts. Every one says DUMMY."""
    tid = f"{day:%Y%m%d}-99"
    return [
        "\n".join([
            f"🧪 PAPER · Trade #{tid} · ENTRY · ET-1.0 ({DUMMY})",
            "10:15 IST · ▼ SHORT NIFTY at 24,480.00",
            "Action: SELL NIFTY 24500 CE (weekly)",
            "Quantity: 1 lot = 75",
            "Price: ₹112 (1-min open); with slippage ≈ ₹111.5",
            "Premium received ≈ ₹8,400; selling needs margin (about ₹1L+ a lot)",
            f"I'll send 'Trade #{tid} EXIT' when it closes.",
            "Paper trade only. No order was placed."]),
        "\n".join([
            f"🧪 PAPER · Trade #{tid} · EXIT · ET-1.0 ({DUMMY})",
            "11:40 IST · reason: trailing stop",
            "Action: BUY back NIFTY 24500 CE (weekly) · 1 lot = 75",
            "Price: ₹112 → ₹96 (with slippage ₹111.5 → ₹96.5)",
            "NIFTY 24,480.00 → 24,431.00",
            "P&L: gross ₹1,200 · slippage + charges ₹190 · net ₹1,010",
            "Paper trade only. No order was placed."]),
        "\n".join([
            f"🧪 PAPER · DM-2.0 swing dip-buy · after the close {day:%a %d %b %Y} ({DUMMY})",
            "Plan for the open next trading day (PAPER, 2 slots, no stop):",
            "SELL Trade #DUMMY-01 · EXAMPLESTOCK · 40 sh · closed above its 5-day average after 3 days",
            "BUY EXAMPLESTOCK2 · one slot at the open · RSI(2) 4.2, above its 200-day average",
            "Paper trades only. No order was placed."]),
    ]


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--dummy", action="store_true", help="send 3 DUMMY alerts shaped like real ones")
    a = p.parse_args()
    notifier = get_notifier(get_settings())
    if isinstance(notifier, ConsoleNotifier):
        print("No alert channel configured. Add TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID, "
              "or SMTP_USER + SMTP_PASSWORD + ALERT_EMAIL_TO, to .env")
        return 1
    messages = (dummy_alerts(ist_today()) if a.dummy else
                ["TradeX test alert: notifications are connected.\nPAPER only. No order is ever placed."])
    try:
        for m in messages:
            notifier.send(m)
    except AlertError as exc:
        print(f"Failed: {exc}")
        return 1
    print(f"Sent {len(messages)} message(s) ({type(notifier).__name__}). Check your phone.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
