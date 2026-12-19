import importlib.util
from pathlib import Path

import requests

spec = importlib.util.spec_from_file_location(
    "set_webhook", Path(__file__).parent.parent / "scripts" / "set_webhook.py")


def load():
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Response:
    def __init__(self, ok):
        self.ok_ = ok

    def json(self):
        return {"ok": self.ok_, "description": "d"}


def run(monkeypatch, post):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "TOKEN123")
    monkeypatch.setenv("WEBHOOK_SECRET", "s3cret")
    module = load()
    monkeypatch.setattr(module.requests, "post", post)
    return module.main(["https://example.test/hook"])


def test_registers_webhook(monkeypatch, capsys):
    sent = {}

    def post(url, json, timeout):
        sent.update(json)
        return Response(True)

    assert run(monkeypatch, post) == 0
    assert sent == {"url": "https://example.test/hook", "secret_token": "s3cret", "allowed_updates": ["message"]}
    assert "TOKEN123" not in capsys.readouterr().out


def test_failure_never_prints_token(monkeypatch, capsys):
    def post(url, json, timeout):
        raise requests.ConnectionError(url)

    assert run(monkeypatch, post) == 1
    out = capsys.readouterr()
    assert "TOKEN123" not in out.out + out.err


def test_rejected(monkeypatch):
    assert run(monkeypatch, lambda url, json, timeout: Response(False)) == 1
