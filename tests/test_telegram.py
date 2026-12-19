import pytest
import requests

from vhsbot.telegram import Blocked, Telegram, TelegramError, split_message


class Session:
    def __init__(self, status=200, error=None):
        self.status, self.error, self.posts = status, error, []

    def post(self, url, json=None, timeout=None):
        if self.error:
            raise self.error
        self.posts.append(json)
        return type("R", (), {"status_code": self.status})()


def test_split_on_block_boundaries():
    text = "\n\n".join(f"{i} " + "x" * 1000 for i in range(10))
    parts = split_message(text)
    assert len(parts) > 1 and all(len(p) <= 4096 for p in parts)
    assert "\n\n".join(parts) == text


def test_split_oversized_block():
    parts = split_message("x" * 9000)
    assert [len(p) for p in parts] == [4096, 4096, 808]


def test_send_posts_plain_text():
    session = Session()
    Telegram("t", session).send(5, "a *b*")
    assert session.posts == [{"chat_id": 5, "text": "a *b*", "disable_web_page_preview": True}]


def test_send_403_raises_blocked():
    with pytest.raises(Blocked):
        Telegram("t", Session(403)).send(5, "hi")


@pytest.mark.parametrize("session", [
    Session(500), Session(error=requests.ConnectionError("https://api.telegram.org/botSECRET/x"))])
def test_errors_never_carry_the_token(session):
    with pytest.raises(TelegramError) as caught:
        Telegram("SECRET", session).send(5, "hi")
    assert "SECRET" not in str(caught.value)
    assert caught.value.__suppress_context__ or caught.value.__context__ is None
