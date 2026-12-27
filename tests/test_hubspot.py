import logging
import os

import pytest

from app import approval, db, hubspot, sync, telegram

BODY = {"message": "Can we see a demo?", "email": "priya.sharma@example.com"}


@pytest.fixture
def crm(client, monkeypatch) -> dict:
    """Fake HubSpot and Telegram. Nothing leaves your computer."""
    state = {"properties": {}, "writes": [], "messages": [], "fail": None}
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "fake")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    monkeypatch.setattr(telegram, "call", lambda method, payload, **kw: state["messages"].append(payload))

    def update(contact_id, properties):
        if state["fail"]:
            raise hubspot.HubSpotError(state["fail"])
        state["writes"].append((contact_id, properties))
        state["properties"] = dict(properties)

    monkeypatch.setattr(hubspot, "find_contact_id", lambda email: "501")
    monkeypatch.setattr(
        hubspot, "get_ai_properties",
        lambda cid: {name: state["properties"].get(name) for name in hubspot.ALLOWED},
    )
    monkeypatch.setattr(hubspot, "update_contact", update)
    return state


def path() -> str:
    return os.environ["DATABASE_PATH"]


def test_nothing_is_written_before_approval(client, crm):
    client.post("/review", json=BODY)
    assert client.post("/reviews/1/sync").json() == {"result": "skipped"}
    assert crm["writes"] == []


def test_approval_writes_allowed_fields_once(client, crm):
    client.post("/review", json=BODY)
    assert "HubSpot: synced" in approval.decide(path(), 1, "approved")
    approval.decide(path(), 1, "approved")
    client.post("/reviews/1/sync")
    assert len(crm["writes"]) == 1
    contact_id, properties = crm["writes"][0]
    assert contact_id == "501" and set(properties) == set(hubspot.ALLOWED)
    assert client.get("/reviews/1").json()["hubspot"] == "synced"


def test_reject_writes_nothing(client, crm):
    client.post("/review", json=BODY)
    approval.decide(path(), 1, "rejected")
    client.post("/reviews/1/sync")
    assert crm["writes"] == []


def test_identical_values_are_not_rewritten(client, crm):
    client.post("/review", json=BODY)
    db.close_review(path(), 1, "approved")
    crm["properties"] = sync.build_properties(1, db.get_review(path(), 1)["final"])
    assert sync.sync_review(path(), 1) == "unchanged"
    assert crm["writes"] == []


def test_failure_keeps_approval_and_can_be_retried(client, crm):
    client.post("/review", json=BODY)
    crm["fail"] = "rate_limited"
    assert "failed:rate_limited" in approval.decide(path(), 1, "approved")
    assert client.get("/reviews/1").json()["status"] == "approved"
    crm["fail"] = None
    assert client.post("/reviews/1/sync").json() == {"result": "synced"}


def test_unknown_contact_creates_nothing(client, crm, monkeypatch):
    def missing(email):
        raise hubspot.HubSpotError("contact_not_found")

    monkeypatch.setattr(hubspot, "find_contact_id", missing)
    assert client.post("/review", json=BODY).status_code == 404
    assert client.get("/reviews/1").status_code == 404
    assert crm["messages"] == []


def test_email_is_not_stored_or_sent_on(client, crm, caplog):
    with caplog.at_level(logging.INFO):
        client.post("/review", json=BODY)
    with open(path(), "rb") as database:
        assert b"priya.sharma@example.com" not in database.read()
    assert "priya.sharma" not in str(crm["messages"]) + caplog.text


def test_only_allowlisted_properties_can_be_written():
    with pytest.raises(hubspot.HubSpotError):
        hubspot.update_contact("501", {"email": "changed@example.com"})


@pytest.mark.parametrize("codes, calls, ok", [([429, 200], 2, True), ([401], 1, False), ([500, 500, 500], 3, False)])
def test_retries_only_temporary_errors(monkeypatch, codes, calls, ok):
    monkeypatch.setenv("HUBSPOT_SERVICE_KEY", "fake")
    monkeypatch.setattr(hubspot.time, "sleep", lambda seconds: None)
    seen = []

    def fake(method, url, **kwargs):
        seen.append(url)
        return hubspot.httpx2.Response(codes[len(seen) - 1], json={"id": "501"})

    monkeypatch.setattr(hubspot.httpx2, "request", fake)
    if ok:
        assert hubspot.find_contact_id("priya.sharma@example.com") == "501"
    else:
        with pytest.raises(hubspot.HubSpotError):
            hubspot.find_contact_id("priya.sharma@example.com")
    assert len(seen) == calls
