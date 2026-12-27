"""Pydantic models: the shape of data coming in and going out."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# Simple format check. It catches typos, it does not prove the inbox exists.
EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class ContactEnquiry(BaseModel):
    """A new enquiry sent to the webhook. Use fictional data only."""

    # extra="forbid" rejects unknown fields, so a typo like "emial" fails loudly.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=100)
    email: str = Field(max_length=254, pattern=EMAIL_PATTERN)
    message: str = Field(min_length=1, max_length=5000)
    company: str | None = Field(default=None, max_length=150)


class WebhookResponse(BaseModel):
    """What the webhook sends back."""

    status: Literal["accepted", "duplicate"]
    record_id: int
    known_contact: bool


class HealthResponse(BaseModel):
    status: Literal["ok"]


# ---- Phase 2: LLM analysis -------------------------------------------------

class AnalyzeRequest(BaseModel):
    """Only what the LLM needs. Name and email are deliberately left out."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    message: str = Field(min_length=1, max_length=5000)
    company: str | None = Field(default=None, max_length=150)


class LLMAnalysis(BaseModel):
    """The fixed JSON the LLM must return.

    Every field is required and extra fields are forbidden, which is what
    Groq's strict mode needs.
    """

    model_config = ConfigDict(extra="forbid")

    summary: str
    intent_category: Literal[
        "product_enquiry",
        "demo_request",
        "pricing_enquiry",
        "technical_integration",
        "support_request",
        "partnership_enquiry",
        "other",
    ]
    suggested_priority: Literal["low", "medium", "high"]
    priority_reason: str
    recommended_next_action: str
    budget: str
    timeline: str
    requirements: str
    missing_information: list[str]


class AnalysisResponse(LLMAnalysis):
    """LLM output plus facts set by our own code, never by the LLM."""

    human_review_required: Literal[True] = True
    source: Literal["mock", "groq"]


# ---- Phase 3: human approval -----------------------------------------------

class ReviewRequest(AnalyzeRequest):
    """Like /analyze, plus an email used only to find the HubSpot contact."""

    email: str | None = Field(default=None, max_length=254, pattern=EMAIL_PATTERN)


class ReviewCreated(BaseModel):
    review_id: int
    status: Literal["pending"]


class ReviewStatus(BaseModel):
    id: int
    status: Literal["pending", "approved", "rejected", "send_failed"]
    edited: bool
    original: AnalysisResponse
    final: AnalysisResponse
    created_at: str
    decided_at: str | None
    hubspot: Literal["waiting", "syncing", "synced", "failed"] | None = None
    hubspot_error: str | None = None


class SyncResult(BaseModel):
    result: str
