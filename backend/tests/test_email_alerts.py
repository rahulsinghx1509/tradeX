"""Email alert channel: plain text, subject from the first line, password never leaked."""

import smtplib

import pytest

from app.alerts.email import EmailNotifier, MultiNotifier, subject_for
from app.alerts.telegram import AlertError, ConsoleNotifier, TelegramNotifier, get_notifier
from app.core.config import Settings

PASSWORD = "abcd efgh ijkl mnop"


class FakeSMTP:
    sent: list = []

    def __init__(self, host, port, fail=None):
        self.host, self.port, self.fail = host, port, fail

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def login(self, user, password):
        if self.fail == "auth":
            raise smtplib.SMTPAuthenticationError(535, b"bad")
        assert password == PASSWORD

    def send_message(self, msg):
        if self.fail == "send":
            raise smtplib.SMTPServerDisconnected(f"lost {PASSWORD}")
        FakeSMTP.sent.append(msg)


def notifier(fail=None, to=None):
    FakeSMTP.sent = []
    return EmailNotifier("smtp.example", 465, "bot@example.com", PASSWORD,
                         to if to is not None else ["me@example.com"],
                         smtp_factory=lambda h, p: FakeSMTP(h, p, fail))


def test_send_plain_text_with_first_line_subject():
    notifier().send("\nPAPER Trade #20261204-01 ENTRY · ET-1.0\nBuy NIFTY 24500 PE at 112")
    msg = FakeSMTP.sent[0]
    assert msg["Subject"] == "TradeX: PAPER Trade #20261204-01 ENTRY · ET-1.0"
    assert msg["To"] == "me@example.com" and msg["From"] == "bot@example.com"
    assert msg.get_content_type() == "text/plain"
    assert "Buy NIFTY 24500 PE at 112" in msg.get_content()


def test_blank_recipient_means_send_to_self():
    notifier(to=[]).send("x")
    assert FakeSMTP.sent[0]["To"] == "bot@example.com"


def test_photo_is_attached():
    notifier().send_photo(b"\x89PNGfake", "PAPER day report 04 Dec 2026")
    msg = FakeSMTP.sent[0]
    att = [p for p in msg.iter_attachments()]
    assert att[0].get_content_type() == "image/png" and att[0].get_content() == b"\x89PNGfake"


@pytest.mark.parametrize("fail", ["auth", "send"])
def test_errors_never_leak_password(fail):
    with pytest.raises(AlertError) as e:
        notifier(fail).send("x")
    assert PASSWORD not in str(e.value)


def test_subject_is_short():
    assert len(subject_for("A" * 500)) == 120


def test_multi_sends_everywhere_even_if_one_fails():
    class Bad:
        def send(self, t):
            raise AlertError("down")
    good = notifier()
    with pytest.raises(AlertError, match="down"):
        MultiNotifier([Bad(), good]).send("hello")
    assert len(FakeSMTP.sent) == 1


def test_get_notifier_picks_configured_channels():
    assert isinstance(get_notifier(Settings(_env_file=None)), ConsoleNotifier)
    email_only = get_notifier(Settings(_env_file=None, smtp_user="a@b.c", smtp_password="p"))
    assert isinstance(email_only, EmailNotifier)
    both = get_notifier(Settings(_env_file=None, smtp_user="a@b.c", smtp_password="p",
                                 telegram_bot_token="t", telegram_chat_id="1"))
    assert isinstance(both, MultiNotifier)
    assert [type(n) for n in both.notifiers] == [TelegramNotifier, EmailNotifier]


def test_dummy_alerts_are_all_marked_dummy_and_paper():
    import sys
    from datetime import date
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    from send_test_alert import dummy_alerts
    msgs = dummy_alerts(date(2026, 12, 4))
    assert len(msgs) == 3
    assert all("DUMMY" in m.splitlines()[0] and "No order was placed" in m for m in msgs)
    assert not any("http" in m for m in msgs)
