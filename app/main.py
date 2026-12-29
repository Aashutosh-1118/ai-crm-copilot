"""FastAPI entry point."""
import logging
import os
import sqlite3

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app import approval, db, hubspot, llm, rules, sync, telegram
from app.security import require_api_key
from app.schemas import (
    AnalysisResponse,
    AnalyzeRequest,
    ContactEnquiry,
    HealthResponse,
    ReviewCreated,
    ReviewRequest,
    ReviewStatus,
    SyncResult,
    WebhookResponse,
)

load_dotenv()  # reads .env if it exists

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("crm_copilot")

# Added to every endpoint except /health.
PROTECTED = [Depends(require_api_key)]

app = FastAPI(title="AI CRM Copilot", version="0.4.0")


def database_path() -> str:
    # Read on each call so tests can point at a temporary database.
    return os.getenv("DATABASE_PATH", "crm_copilot.db")


@app.exception_handler(RequestValidationError)
async def handle_invalid_input(request: Request, error: RequestValidationError) -> JSONResponse:
    """Say which field is wrong without echoing the submitted data back."""
    problems = [
        {"field": ".".join(str(part) for part in item["loc"]), "problem": item["msg"]}
        for item in error.errors()
    ]
    logger.warning("Rejected invalid request with %d problem(s)", len(problems))
    return JSONResponse(status_code=422, content={"error": "invalid_input", "details": problems})


@app.exception_handler(sqlite3.Error)
async def handle_database_error(request: Request, error: sqlite3.Error) -> JSONResponse:
    logger.error("Database error: %s", type(error).__name__)
    return JSONResponse(status_code=503, content={"error": "storage_unavailable"})


@app.exception_handler(llm.LLMConfigError)
async def handle_llm_config(request: Request, error: llm.LLMConfigError) -> JSONResponse:
    logger.error("LLM configuration problem: %s", error)
    db.log_event(database_path(), "llm", None, "not_configured")
    return JSONResponse(status_code=503, content={"error": "llm_not_configured"})


@app.exception_handler(llm.LLMError)
async def handle_llm_failure(request: Request, error: llm.LLMError) -> JSONResponse:
    db.log_event(database_path(), "llm", None, "failed")
    return JSONResponse(status_code=502, content={"error": "llm_failed", "reason": str(error)})


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok")


@app.post(
    "/webhook/contact",
    response_model=WebhookResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=PROTECTED,
)
def receive_contact(enquiry: ContactEnquiry, response: Response) -> WebhookResponse:
    record_id, is_duplicate, known_contact = db.save_enquiry(
        database_path(),
        rules.enquiry_key(enquiry.email, enquiry.message),
        rules.contact_key(enquiry.email),
    )
    result = "duplicate" if is_duplicate else "accepted"
    if is_duplicate:
        response.status_code = status.HTTP_200_OK
    # Log the record id and outcome only, never personal data.
    logger.info("Enquiry %s: %s", record_id, result)
    return WebhookResponse(status=result, record_id=record_id, known_contact=known_contact)


@app.post("/analyze", response_model=AnalysisResponse, dependencies=PROTECTED)
def analyze(request: AnalyzeRequest) -> AnalysisResponse:
    """Suggest a classification. Nothing is saved or sent to a CRM."""
    return llm.analyse_enquiry(request.message, request.company)


@app.post(
    "/review",
    response_model=ReviewCreated,
    status_code=status.HTTP_201_CREATED,
    dependencies=PROTECTED,
)
def request_review(request: ReviewRequest) -> ReviewCreated:
    """Analyse an enquiry and send it to the reviewer on Telegram."""
    if not telegram.is_configured():
        raise HTTPException(status_code=503, detail="telegram_not_configured")

    # Find the contact first. If it does not exist, stop; we never create one.
    contact_id = None
    if request.email:
        try:
            contact_id = hubspot.find_contact_id(request.email)
        except hubspot.HubSpotError as error:
            logger.error("Contact lookup failed: %s", error)
            db.log_event(database_path(), "hubspot_lookup", None, f"failed:{error}")
            code = {"contact_not_found": 404, "not_configured": 503}.get(str(error), 502)
            raise HTTPException(status_code=code, detail=f"hubspot_{error}") from None

    analysis = llm.analyse_enquiry(request.message, request.company)
    review_id = db.create_review(database_path(), analysis.model_dump())
    if contact_id:
        db.link_contact(database_path(), review_id, contact_id)
    try:
        telegram.send_message(
            approval.format_review(review_id, analysis, request.message),
            approval.buttons(review_id),
        )
    except telegram.TelegramError as error:
        db.close_review(database_path(), review_id, "send_failed")
        logger.error("Review %s not sent: %s", review_id, error)
        raise HTTPException(status_code=502, detail="telegram_failed") from None
    return ReviewCreated(review_id=review_id, status="pending")


@app.get("/reviews/{review_id}", response_model=ReviewStatus, dependencies=PROTECTED)
def read_review(review_id: int) -> ReviewStatus:
    review = db.get_review(database_path(), review_id)
    if review is None:
        raise HTTPException(status_code=404, detail="review_not_found")
    link = db.get_link(database_path(), review_id) or {}
    return ReviewStatus(**review, hubspot=link.get("sync"), hubspot_error=link.get("error"))


@app.post("/reviews/{review_id}/sync", response_model=SyncResult, dependencies=PROTECTED)
def retry_sync(review_id: int) -> SyncResult:
    """Retry a failed HubSpot update. A finished sync is never repeated."""
    return SyncResult(result=sync.sync_review(database_path(), review_id))