"""Email alerts (plain text, no links), sent straight away over SMTP.

Set up (once), Gmail example:
1. Use a Gmail account just for sending alerts (safer than your main one).
2. Turn on 2-Step Verification for it, then create an "app password" (16 letters).
3. In .env:  SMTP_USER=<sending address>  SMTP_PASSWORD=<app password>
             ALERT_EMAIL_TO=<the address you read on your phone>
4. Run:  deploy/tradex.sh test-alert

Each alert is one email. The subject is the alert's first line, so the phone's
notification already shows what happened. The day-report picture is attached.
"""

from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage

from app.alerts.telegram import AlertError

SUBJECT_LEN = 120


def addresses(value: str | None) -> list[str]:
    return [a.strip() for a in (value or "").split(",") if a.strip()]


def subject_for(text: str) -> str:
    first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "alert")
    return f"TradeX: {first}"[:SUBJECT_LEN]


class EmailNotifier:
    def __init__(self, host: str, port: int, user: str, password: str, to: list[str],
                 smtp_factory=None, timeout: float = 20):
        self._host, self._port = host, port
        self._user, self._password = user, password
        self._to = to or [user]
        self._timeout = timeout
        self._factory = smtp_factory  # tests pass a fake

    def _connect(self):
        if self._factory:
            return self._factory(self._host, self._port)
        ctx = ssl.create_default_context()
        if self._port == 465:
            return smtplib.SMTP_SSL(self._host, self._port, timeout=self._timeout, context=ctx)
        smtp = smtplib.SMTP(self._host, self._port, timeout=self._timeout)
        smtp.starttls(context=ctx)
        return smtp

    def _deliver(self, msg: EmailMessage) -> None:
        msg["From"] = self._user
        msg["To"] = ", ".join(self._to)
        try:
            with self._connect() as smtp:
                smtp.login(self._user, self._password)
                smtp.send_message(msg)
        except smtplib.SMTPAuthenticationError:
            raise AlertError("Email login refused: check SMTP_USER and the app password") from None
        except (smtplib.SMTPException, OSError) as exc:
            # Never include the password; the exception type is enough to diagnose.
            raise AlertError(f"Could not send email ({type(exc).__name__})") from None

    def send(self, text: str) -> None:
        msg = EmailMessage()
        msg["Subject"] = subject_for(text)
        msg.set_content(text)
        self._deliver(msg)

    def send_photo(self, png: bytes, caption: str = "") -> None:
        msg = EmailMessage()
        msg["Subject"] = subject_for(caption or "picture")
        msg.set_content(caption or "TradeX picture attached.")
        msg.add_attachment(png, maintype="image", subtype="png", filename="report.png")
        self._deliver(msg)


class MultiNotifier:
    """Sends every alert on every channel; one channel failing never stops the others."""

    def __init__(self, notifiers: list):
        self.notifiers = notifiers

    def _each(self, method: str, *args) -> None:
        errors = []
        for n in self.notifiers:
            try:
                getattr(n, method)(*args)
            except AlertError as exc:
                errors.append(f"{type(n).__name__}: {exc}")
        if errors:
            raise AlertError("; ".join(errors))

    def send(self, text: str) -> None:
        self._each("send", text)

    def send_photo(self, png: bytes, caption: str = "") -> None:
        self._each("send_photo", png, caption)
