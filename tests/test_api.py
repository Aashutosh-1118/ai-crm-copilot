import pytest

VALID = {
    "name": "Asha Verma",
    "email": "asha@example.com",
    "company": "Demo Labs",
    "message": "Can we see a demo of your support chatbot?",
}


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_valid_enquiry_is_accepted(client):
    response = client.post("/webhook/contact", json=VALID)
    assert response.status_code == 201
    assert response.json() == {"status": "accepted", "record_id": 1, "known_contact": False}


def test_company_is_optional(client):
    payload = {key: value for key, value in VALID.items() if key != "company"}
    assert client.post("/webhook/contact", json=payload).status_code == 201


def test_same_enquiry_is_a_duplicate(client):
    client.post("/webhook/contact", json=VALID)
    repeat = {**VALID, "email": "  ASHA@Example.com "}
    response = client.post("/webhook/contact", json=repeat)
    assert response.status_code == 200
    assert response.json() == {"status": "duplicate", "record_id": 1, "known_contact": True}


def test_new_message_from_known_contact_is_accepted(client):
    client.post("/webhook/contact", json=VALID)
    response = client.post("/webhook/contact", json={**VALID, "message": "What is the price?"})
    assert response.status_code == 201
    assert response.json()["known_contact"] is True


@pytest.mark.parametrize(
    "change",
    [
        {"email": "not-an-email"},
        {"name": "   "},
        {"message": ""},
        {"message": "x" * 5001},
        {"unexpected": "field"},
    ],
)
def test_invalid_data_is_rejected(client, change):
    response = client.post("/webhook/contact", json={**VALID, **change})
    assert response.status_code == 422
    assert response.json()["error"] == "invalid_input"


def test_missing_field_is_rejected(client):
    response = client.post("/webhook/contact", json={"name": "Asha Verma"})
    assert response.status_code == 422


def test_broken_json_is_rejected(client):
    response = client.post(
        "/webhook/contact", content="{bad", headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 422


def test_error_does_not_echo_submitted_data(client):
    response = client.post("/webhook/contact", json={**VALID, "email": "secret-value"})
    assert "secret-value" not in response.text
