"""Telegram alerts.

How to set up (once):
1. In Telegram, message @BotFather, send /newbot, and follow the steps.
   BotFather gives you a bot token. Put it in .env as TELEGRAM_BOT_TOKEN.
   Never paste it into a chat or commit it.
2. Open your new bot in Telegram and send it any message (e.g. "hi").
3. Run:  python scripts/telegram_chat_id.py   and copy the number into .env
   as TELEGRAM_CHAT_ID.
4. Run:  python scripts/send_test_alert.py   - you should get a message.

More than one person: Telegram bots can't message a phone number, only a chat that has
messaged the bot. Each person opens the bot and sends it "hi"; step 3 then prints every chat
id. Put them all in TELEGRAM_CHAT_ID separated by commas, e.g. TELEGRAM_CHAT_ID=111,222.

Today this sends test and heartbeat messages. Entry/exit alerts are added once
the rule engine exists and has been backtested.
"""

from __future__ import annotations

import logging

import httpx

from app.core.config import Settings

log = logging.getLogger(__name__)
API = "https://api.telegram.org"
MAX_LEN = 4000  # Telegram's limit is 4096 characters


class AlertError(RuntimeError):
    pass


def chat_ids(value: str | None) -> list[str]:
    """TELEGRAM_CHAT_ID may hold several ids separated by commas."""
    return [c.strip() for c in (value or "").split(",") if c.strip()]


class TelegramNotifier:
    def __init__(self, token: str, chat_id: str, client: httpx.Client | None = None):
        self._token = token
        self._chat_ids = chat_ids(chat_id)
        self._client = client or httpx.Client(timeout=10)

    def _url(self, method: str) -> str:
        return f"{API}/bot{self._token}/{method}"

    def send(self, text: str) -> None:
        """Send to every chat. One chat failing never stops the others; the error lists them all."""
        errors = []
        for n, chat in enumerate(self._chat_ids, start=1):
            try:
                self._send_one(chat, text)
            except AlertError as exc:
                errors.append(f"chat {n} of {len(self._chat_ids)}: {exc}"
                              if len(self._chat_ids) > 1 else str(exc))
        if errors:
            raise AlertError("; ".join(errors))

    def _send_one(self, chat_id: str, text: str) -> None:
        try:
            resp = self._client.post(self._url("sendMessage"),
                                     json={"chat_id": chat_id, "text": text[:MAX_LEN],
                                           "disable_web_page_preview": True})
        except httpx.HTTPError as exc:
            raise AlertError(f"Could not reach Telegram ({type(exc).__name__})") from None
        try:
            body = resp.json()
        except ValueError:
            body = {}
        if resp.status_code != 200 or not body.get("ok"):
            # Telegram's description is safe to show; the token is never included.
            desc = body.get("description", "")
            raise AlertError(f"Telegram rejected the message: HTTP {resp.status_code} {desc}")

    def send_photo(self, png: bytes, caption: str = "") -> None:
        """Send a PNG picture to every chat (same error handling as send)."""
        errors = []
        for n, chat in enumerate(self._chat_ids, start=1):
            try:
                resp = self._client.post(self._url("sendPhoto"),
                                         data={"chat_id": chat, "caption": caption[:1000]},
                                         files={"photo": ("report.png", png, "image/png")})
                body = resp.json() if resp.headers.get("content-type", "").startswith(
                    "application/json") else {}
                if resp.status_code != 200 or not body.get("ok"):
                    raise AlertError(f"Telegram rejected the photo: HTTP {resp.status_code} "
                                     f"{body.get('description', '')}")
            except httpx.HTTPError as exc:
                errors.append(f"chat {n}: could not reach Telegram ({type(exc).__name__})")
            except AlertError as exc:
                errors.append(f"chat {n}: {exc}")
        if errors:
            raise AlertError("; ".join(errors))

    def recent_chat_ids(self) -> list[dict]:
        """Chats that have messaged the bot recently (used to find TELEGRAM_CHAT_ID)."""
        resp = self._client.get(self._url("getUpdates"))
        if resp.status_code != 200:
            raise AlertError(f"getUpdates failed: HTTP {resp.status_code}")
        chats = {}
        for upd in resp.json().get("result", []):
            chat = (upd.get("message") or upd.get("channel_post") or {}).get("chat")
            if chat:
                chats[chat["id"]] = {"chat_id": chat["id"], "type": chat.get("type"),
                                     "name": chat.get("title") or chat.get("first_name")}
        return list(chats.values())


class ConsoleNotifier:
    """Used when Telegram is not configured: prints alerts instead of sending them."""

    def send(self, text: str) -> None:
        print(f"[ALERT - Telegram not configured]\n{text}")

    def send_photo(self, png: bytes, caption: str = "") -> None:
        print(f"[ALERT - Telegram not configured] picture ({len(png):,} bytes): {caption}")


def get_notifier(settings: Settings):
    """Every channel that is configured (Telegram, email); the console if none is."""
    from app.alerts.email import EmailNotifier, MultiNotifier, addresses

    channels: list = []
    if settings.telegram_bot_token and chat_ids(settings.telegram_chat_id):
        channels.append(TelegramNotifier(settings.telegram_bot_token.get_secret_value(),
                                         settings.telegram_chat_id))
    if settings.smtp_user and settings.smtp_password:
        channels.append(EmailNotifier(settings.smtp_host, settings.smtp_port, settings.smtp_user,
                                      settings.smtp_password.get_secret_value(),
                                      addresses(settings.alert_email_to)))
    if not channels:
        return ConsoleNotifier()
    return channels[0] if len(channels) == 1 else MultiNotifier(channels)
