"""FastAPI entry point."""
import logging
import os
import sqlite3

from dotenv import load_dotenv
from fastapi import FastAPI, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app import db, llm, rules
from app.schemas import (
    AnalysisResponse,
    AnalyzeRequest,
    ContactEnquiry,
    HealthResponse,
    WebhookResponse,
)

load_dotenv()  # reads .env if it exists

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("crm_copilot")

app = FastAPI(title="AI CRM Copilot", version="0.2.0")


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
    return JSONResponse(status_code=503, content={"error": "llm_not_configured"})


@app.exception_handler(llm.LLMError)
async def handle_llm_failure(request: Request, error: llm.LLMError) -> JSONResponse:
    return JSONResponse(status_code=502, content={"error": "llm_failed", "reason": str(error)})


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok")


@app.post("/webhook/contact", response_model=WebhookResponse, status_code=status.HTTP_201_CREATED)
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


@app.post("/analyze", response_model=AnalysisResponse)
def analyze(request: AnalyzeRequest) -> AnalysisResponse:
    """Suggest a classification. Nothing is saved or sent to a CRM."""
    return llm.analyse_enquiry(request.message, request.company)
