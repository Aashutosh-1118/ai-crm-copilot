import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch) -> TestClient:
    """A test client with its own empty database for every test."""
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    # Tests must never call the real API, whatever your .env says.
    monkeypatch.setenv("LLM_MODE", "mock")
    return TestClient(app)
