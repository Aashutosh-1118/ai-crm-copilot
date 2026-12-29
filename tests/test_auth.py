import pytest

ENQUIRY = {
    "name": "Asha Verma",
    "email": "asha@example.com",
    "message": "We would like a demo next week.",
}

PROTECTED = [
    ("post", "/webhook/contact", ENQUIRY),
    ("post", "/analyze", {"message": "What is the price?"}),
    ("post", "/review", {"message": "What is the price?"}),
    ("get", "/reviews/1", None),
    ("post", "/reviews/1/sync", None),
]


@pytest.mark.parametrize("key", [None, "", "wrong-key"])
@pytest.mark.parametrize("method, path, body", PROTECTED)
def test_missing_or_wrong_key_is_rejected(client, method, path, body, key):
    client.headers.pop("X-API-Key")
    headers = {} if key is None else {"X-API-Key": key}
    response = client.request(method, path, json=body, headers=headers)
    assert response.status_code == 401
    assert response.json() == {"detail": "unauthorized"}


def test_rejected_request_saves_nothing(client):
    good_key = client.headers.pop("X-API-Key")
    client.post("/webhook/contact", json=ENQUIRY)
    response = client.post("/webhook/contact", json=ENQUIRY, headers={"X-API-Key": good_key})
    assert response.json()["status"] == "accepted"  # not "duplicate"


def test_no_key_configured_stays_closed(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "")
    response = client.post("/webhook/contact", json=ENQUIRY)
    assert response.status_code == 503
    assert response.json() == {"detail": "auth_not_configured"}


def test_health_needs_no_key(client):
    client.headers.pop("X-API-Key")
    assert client.get("/health").status_code == 200
