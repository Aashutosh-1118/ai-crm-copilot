import logging

import pytest

from app import approval, db, telegram

BODY = {"message": "Can we see a demo of your support chatbot?"}
REVIEWER = 1001


@pytest.fixture
def sent(client, monkeypatch) -> list:
    """Configure a fake Telegram and record what would be sent."""
    messages: list = []
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "fake-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", str(REVIEWER))
    monkeypatch.setattr(telegram, "call", lambda method, payload, **kw: messages.append(payload))
    return messages


def click(action: str, review_id: int = 1, user: int = REVIEWER) -> dict:
    return {"callback_query": {
        "id": "c1", "data": f"{action}:{review_id}", "from": {"id": user},
        "message": {"chat": {"id": user}},
    }}


def typed(text: str) -> dict:
    return {"message": {"text": text, "from": {"id": REVIEWER}, "chat": {"id": REVIEWER}}}


def run(update: dict) -> None:
    import os
    approval.handle_update(os.environ["DATABASE_PATH"], update)


def test_review_is_sent_and_pending(client, sent):
    response = client.post("/review", json=BODY)
    assert response.status_code == 201
    assert response.json() == {"review_id": 1, "status": "pending"}
    assert len(sent[0]["reply_markup"]["inline_keyboard"][0]) == 3


def test_approve_only_once(client, sent):
    client.post("/review", json=BODY)
    run(click("approve"))
    run(click("reject"))
    assert client.get("/reviews/1").json()["status"] == "approved"
    assert "already approved" in sent[-1]["text"]


def test_reject(client, sent):
    client.post("/review", json=BODY)
    run(click("reject"))
    assert client.get("/reviews/1").json()["status"] == "rejected"


def test_edit_keeps_original(client, sent):
    client.post("/review", json=BODY)
    run(typed("/edit 1 priority HIGH"))
    review = client.get("/reviews/1").json()
    assert review["edited"] is True
    assert review["final"]["suggested_priority"] == "high"
    assert review["original"]["suggested_priority"] == "medium"
    assert review["status"] == "pending"


@pytest.mark.parametrize("command", ["/edit 1 priority huge", "/edit 1 source groq"])
def test_bad_edit_changes_nothing(client, sent, command):
    client.post("/review", json=BODY)
    run(typed(command))
    assert client.get("/reviews/1").json()["edited"] is False


def test_stranger_cannot_approve(client, sent):
    client.post("/review", json=BODY)
    run(click("approve", user=999))
    assert client.get("/reviews/1").json()["status"] == "pending"


def test_telegram_not_configured(client):
    assert client.post("/review", json=BODY).status_code == 503


def test_telegram_failure_is_recorded(client, sent, monkeypatch):
    def fail(*args, **kwargs):
        raise telegram.TelegramError("sendMessage: ConnectError")

    monkeypatch.setattr(telegram, "call", fail)
    assert client.post("/review", json=BODY).status_code == 502
    assert client.get("/reviews/1").json()["status"] == "send_failed"


def test_token_is_not_logged(client, monkeypatch, caplog):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "secret-token-123")

    def refuse(url, *args, **kwargs):
        raise telegram.httpx2.ConnectError(f"cannot reach {url}")

    monkeypatch.setattr(telegram, "_post", refuse)
    monkeypatch.setattr(telegram, "RETRY_SECONDS", 0)
    with caplog.at_level(logging.DEBUG), pytest.raises(telegram.TelegramError) as error:
        telegram.call("getMe", {})
    assert "secret-token-123" not in str(error.value) + caplog.text
    assert logging.getLogger("httpx2").level == logging.WARNING


def test_approval_saved_when_tap_acknowledgement_fails(client, sent, monkeypatch):
    client.post("/review", json=BODY)
    messages: list = []

    def call(method, payload, **kwargs):
        if method == "answerCallbackQuery":
            raise telegram.TelegramError("answerCallbackQuery: query is too old")
        messages.append(payload)

    monkeypatch.setattr(telegram, "call", call)
    run(click("approve"))
    assert client.get("/reviews/1").json()["status"] == "approved"
    assert "approved" in messages[-1]["text"]