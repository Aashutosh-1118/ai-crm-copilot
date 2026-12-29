"""API key check for the endpoints that read or change data."""
import logging
import os
import secrets

from fastapi import HTTPException, Security
from fastapi.security import APIKeyHeader

logger = logging.getLogger("crm_copilot.security")

# auto_error=False lets us choose the reply ourselves. This also adds the
# "Authorize" button on the /docs page.
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def require_api_key(sent: str | None = Security(api_key_header)) -> None:
    """Reject the request unless it carries the key from .env."""
    expected = os.getenv("API_KEY", "").strip()
    if not expected:
        # No key configured means closed, not open.
        logger.error("API_KEY is missing in .env")
        raise HTTPException(status_code=503, detail="auth_not_configured")
    # compare_digest takes the same time however many characters match.
    if not sent or not secrets.compare_digest(sent.encode(), expected.encode()):
        logger.warning("Rejected a request with a missing or wrong API key")
        raise HTTPException(status_code=401, detail="unauthorized")
