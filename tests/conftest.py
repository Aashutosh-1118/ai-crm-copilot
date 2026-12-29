import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch) -> TestClient:
    """A test client with its own empty database for every test."""
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    # Tests must never call the real API, whatever your .env says.
    monkeypatch.setenv("LLM_MODE", "mock")
    # ...and must never message your real Telegram.
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "")
    # ...or touch your real CRM.
    monkeypatch.setenv("HUBSPOT_SERVICE_KEY", "")
    monkeypatch.setenv("API_KEY", "test-key")
    return TestClient(app, headers={"X-API-Key": "test-key"})
