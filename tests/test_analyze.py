import json
from types import SimpleNamespace

import pytest

from app import llm
from app.schemas import LLMAnalysis

BODY = {"company": "Demo Labs", "message": "Can we see a demo of your support chatbot?"}


def fake_groq(monkeypatch, content: str) -> None:
    """Replace the Groq client so no network call or key is needed."""
    completion = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))], usage=None
    )
    client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **kwargs: completion))
    )
    monkeypatch.setattr(llm, "Groq", lambda **kwargs: client)
    monkeypatch.setenv("LLM_MODE", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "fake-key-for-tests")


def test_mock_analysis(client):
    response = client.post("/analyze", json=BODY)
    assert response.status_code == 200
    data = response.json()
    assert data["source"] == "mock"
    assert data["intent_category"] == "demo_request"
    assert data["suggested_priority"] == "medium"
    assert data["budget"] == "unknown"
    assert data["human_review_required"] is True


def test_email_is_not_accepted_by_analyze(client):
    response = client.post("/analyze", json={**BODY, "email": "asha@example.com"})
    assert response.status_code == 422


def test_schema_meets_strict_mode_rules():
    schema = LLMAnalysis.model_json_schema()
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(schema["properties"])


def test_valid_groq_output(client, monkeypatch):
    content = llm._mock_analysis("demo").model_dump_json()
    fake_groq(monkeypatch, content)
    response = client.post("/analyze", json=BODY)
    assert response.status_code == 200
    assert response.json()["source"] == "groq"


@pytest.mark.parametrize("content", ["not json", json.dumps({"summary": "only one field"})])
def test_bad_llm_output_is_rejected(client, monkeypatch, content):
    fake_groq(monkeypatch, content)
    response = client.post("/analyze", json=BODY)
    assert response.status_code == 502
    assert response.json() == {"error": "llm_failed", "reason": "invalid_output"}


def test_missing_key(client, monkeypatch):
    monkeypatch.setenv("LLM_MODE", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "")
    response = client.post("/analyze", json=BODY)
    assert response.status_code == 503


def test_prompt_contains_business_rules():
    """Catches accidental removal. It does not prove the model follows them."""
    for rule in ("Priority (apply exactly)", "is not a requirement", "tight or urgent"):
        assert rule in llm.SYSTEM_PROMPT