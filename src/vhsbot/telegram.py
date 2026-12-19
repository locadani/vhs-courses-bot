"""Send Telegram messages."""
import requests

LIMIT = 4096


class TelegramError(Exception):
    """Sending failed. Never carries the URL, which contains the bot token."""


class Blocked(TelegramError):
    """The person blocked the bot."""


def split_message(text: str, limit: int = LIMIT) -> list[str]:
    parts: list[str] = []
    current = ""
    for block in text.split("\n\n"):
        joined = f"{current}\n\n{block}" if current else block
        if len(joined) <= limit:
            current = joined
            continue
        if current:
            parts.append(current)
        while len(block) > limit:
            parts.append(block[:limit])
            block = block[limit:]
        current = block
    if current:
        parts.append(current)
    return parts


class Telegram:
    def __init__(self, token: str, session=None):
        self._url = f"https://api.telegram.org/bot{token}/sendMessage"
        self._session = session or requests.Session()

    def send(self, chat_id: int, text: str) -> None:
        for part in split_message(text):
            try:
                response = self._session.post(
                    self._url, json={"chat_id": chat_id, "text": part, "disable_web_page_preview": True},
                    timeout=30)
            except requests.RequestException as error:
                raise TelegramError(type(error).__name__) from None
            if response.status_code == 403:
                raise Blocked("blocked")
            if response.status_code != 200:
                raise TelegramError(f"status {response.status_code}")
