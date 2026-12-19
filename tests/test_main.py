import pytest

import main
from fakes import FakeSearch, FakeTelegram
from vhsbot.store import MemoryBlobs, Store


class Request:
    def __init__(self, body=None, secret="s3cret"):
        self.headers = {} if secret is None else {"X-Telegram-Bot-Api-Secret-Token": secret}
        self.body = body

    def get_json(self, silent=False):
        return self.body


def update(update_id=1, chat_id=1, text="/list", chat_type="private"):
    message = {"chat": {"id": chat_id, "type": chat_type}, "from": {"first_name": "O"}}
    if text is not None:
        message["text"] = text
    return {"update_id": update_id, "message": message}


@pytest.fixture
def bot(monkeypatch):
    store, telegram, search = Store(MemoryBlobs()), FakeTelegram(), FakeSearch({})
    for name, value in {"OWNER_CHAT_ID": "1", "WEBHOOK_SECRET": "s3cret", "BOT_USERNAME": "vhs_bot"}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(main, "deps", lambda: (store, telegram, search))
    monkeypatch.setattr(main, "link_hits", lambda keyword: None)
    return store, telegram, search


@pytest.mark.parametrize("secret", [None, "wrong"])
def test_bad_secret_is_403(bot, secret):
    assert main.webhook(Request(update(), secret))[1] == 403
    assert bot[1].sent == []


def test_repeated_update_id_ignored(bot):
    store, telegram, _ = bot
    main.webhook(Request(update(7)))
    main.webhook(Request(update(7)))
    assert len(telegram.sent) == 1
    for number in range(100, 220):
        main.webhook(Request(update(number)))
    assert len(store.get_meta().recent_updates) == 100


@pytest.mark.parametrize("body", [update(chat_type="group"), update(text=None), {"update_id": 1}, None])
def test_group_and_non_text_ignored(bot, body):
    assert main.webhook(Request(body))[1] == 200
    assert bot[1].sent == []


def test_handler_error_still_200(bot, monkeypatch):
    store, telegram, _ = bot
    main.webhook(Request(update(1)))  # creates the owner

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(main, "handle", boom)
    assert main.webhook(Request(update(2)))[1] == 200
    assert telegram.sent[-1] == (1, "Something went wrong. Please try again.")
    before = len(telegram.sent)
    assert main.webhook(Request(update(3, chat_id=99)))[1] == 200
    assert len(telegram.sent) == before


def test_daily_runs(bot, monkeypatch):
    calls = []
    monkeypatch.setattr(main, "daily_run", lambda store, telegram, search, owner: calls.append(owner))
    assert main.daily(Request())[1] == 200
    assert calls == [1]


def test_daily_crash_tells_owner(bot, monkeypatch):
    def boom(*args):
        raise RuntimeError("boom")

    monkeypatch.setattr(main, "daily_run", boom)
    assert main.daily(Request())[1] == 500
    assert "daily check failed" in bot[1].to(1)
