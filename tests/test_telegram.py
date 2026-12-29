from types import SimpleNamespace

import pytest

from app import telegram


@pytest.fixture
def attempts(monkeypatch) -> list:
    """Fake network: set attempts.errors to make the first calls fail."""
    class Calls(list):
        errors: list = []

    calls = Calls()

    def fake(url, payload, timeout):
        calls.append(payload)
        if len(calls) <= len(calls.errors):
            raise calls.errors[len(calls) - 1]("boom")
        return SimpleNamespace(json=lambda: {"ok": True, "result": "sent"})

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "fake-token")
    monkeypatch.setattr(telegram, "RETRY_SECONDS", 0)
    monkeypatch.setattr(telegram, "_post", fake)
    return calls


def test_connect_error_is_retried(attempts):
    attempts.errors = [telegram.httpx2.ConnectError] * 2
    assert telegram.call("sendMessage", {}) == "sent"
    assert len(attempts) == 3


def test_gives_up_after_three_attempts(attempts):
    attempts.errors = [telegram.httpx2.ConnectError] * 3
    with pytest.raises(telegram.TelegramError):
        telegram.call("sendMessage", {})
    assert len(attempts) == 3


def test_read_error_is_not_retried(attempts):
    """The message may have arrived, so sending again could duplicate it."""
    attempts.errors = [telegram.httpx2.ReadError]
    with pytest.raises(telegram.TelegramError):
        telegram.call("sendMessage", {})
    assert len(attempts) == 1
