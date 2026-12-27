"""HubSpot contact reads and allowlisted updates. Never creates or deletes."""
import logging
import os
import time
from urllib.parse import quote

import httpx2

BASE_URL = "https://api.hubapi.com/crm/objects/2026-03/contacts"

# The only properties this app is allowed to write.
ALLOWED = ("ai_intent", "ai_priority", "ai_summary", "ai_next_action", "ai_review_id")

# Request URLs can contain an email address, so keep the HTTP library quiet.
for noisy in ("httpx2", "httpcore2"):
    logging.getLogger(noisy).setLevel(logging.WARNING)


class HubSpotError(Exception):
    """The message is a short code with no personal data or secrets."""


def is_configured() -> bool:
    return bool(os.getenv("HUBSPOT_SERVICE_KEY", "").strip())


def _request(method: str, path: str, **kwargs) -> dict:
    key = os.getenv("HUBSPOT_SERVICE_KEY", "").strip()
    if not key:
        raise HubSpotError("not_configured")

    for attempt in range(3):
        try:
            response = httpx2.request(
                method,
                f"{BASE_URL}/{path}",
                headers={"Authorization": f"Bearer {key}"},
                timeout=15.0,
                **kwargs,
            )
        except httpx2.HTTPError:
            raise HubSpotError("network_error") from None

        code = response.status_code
        if code < 300:
            return response.json()
        # Only temporary problems are retried, and only twice.
        if (code == 429 or code >= 500) and attempt < 2:
            wait = response.headers.get("Retry-After", "")
            time.sleep(min(int(wait), 10) if wait.isdigit() else 2 ** attempt)
            continue
        names = {401: "bad_key", 403: "missing_scope", 404: "contact_not_found", 429: "rate_limited"}
        raise HubSpotError(names.get(code, f"http_{code}"))


def find_contact_id(email: str) -> str:
    """Return the id of an existing contact. Raises if there is none."""
    return _request("GET", quote(email, safe="@"), params={"idProperty": "email"})["id"]


def get_ai_properties(contact_id: str) -> dict:
    data = _request("GET", quote(contact_id, safe=""), params={"properties": ",".join(ALLOWED)})
    return {name: data["properties"].get(name) for name in ALLOWED}


def update_contact(contact_id: str, properties: dict[str, str]) -> None:
    blocked = set(properties) - set(ALLOWED)
    if blocked:
        raise HubSpotError("property_not_allowed")
    _request("PATCH", quote(contact_id, safe=""), json={"properties": properties})
