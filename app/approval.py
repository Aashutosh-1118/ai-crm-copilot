"""Human approval: what the reviewer sees and what each action does."""
import logging

from pydantic import ValidationError

from app import db, sync, telegram
from app.schemas import AnalysisResponse

logger = logging.getLogger("crm_copilot.approval")

# Short word typed by the reviewer -> field that may be edited (an allowlist).
EDITABLE = {
    "priority": "suggested_priority",
    "intent": "intent_category",
    "action": "recommended_next_action",
    "summary": "summary",
}


def format_review(review_id: int, analysis: AnalysisResponse, message: str | None = None) -> str:
    lines = [f"Review #{review_id} ({analysis.source})"]
    if message:
        lines += ["", f"Enquiry: {message[:1000]}"]
    lines += [
        "",
        f"Summary: {analysis.summary}",
        f"Intent: {analysis.intent_category}",
        f"Priority: {analysis.suggested_priority} ({analysis.priority_reason})",
        f"Next action: {analysis.recommended_next_action}",
        f"Budget: {analysis.budget}",
        f"Timeline: {analysis.timeline}",
        f"Requirements: {analysis.requirements}",
    ]
    return "\n".join(lines)


def buttons(review_id: int) -> list:
    return [[
        {"text": "Approve", "callback_data": f"approve:{review_id}"},
        {"text": "Edit", "callback_data": f"edit:{review_id}"},
        {"text": "Reject", "callback_data": f"reject:{review_id}"},
    ]]


def decide(db_path: str, review_id: int, decision: str) -> str:
    """Approve or reject once. A second click changes nothing."""
    if db.close_review(db_path, review_id, decision):
        logger.info("Review %s: %s", review_id, decision)
        reply = f"Review #{review_id} {decision}."
        if decision == "approved":
            outcome = sync.sync_review(db_path, review_id)
            if outcome != "not_linked":
                reply += f"\nHubSpot: {outcome}"
        return reply
    review = db.get_review(db_path, review_id)
    if review is None:
        return f"Review #{review_id} was not found."
    return f"Review #{review_id} is already {review['status']}."


def apply_edit(db_path: str, review_id: int, field: str, value: str) -> str:
    review = db.get_review(db_path, review_id)
    if review is None or review["status"] != "pending":
        return f"Review #{review_id} is not waiting for a decision."
    if field not in EDITABLE or not value.strip():
        return f"You can edit: {', '.join(EDITABLE)}."

    changed = {**review["final"], EDITABLE[field]: value.strip()}
    if field in ("priority", "intent"):
        changed[EDITABLE[field]] = value.strip().lower()
    try:
        analysis = AnalysisResponse(**changed)  # same validation as LLM output
    except ValidationError:
        return f"'{value}' is not a valid {field}. Nothing was changed."

    if not db.update_review(db_path, review_id, analysis.model_dump()):
        return f"Review #{review_id} is not waiting for a decision."
    logger.info("Review %s: edited %s", review_id, field)
    telegram.send_message(format_review(review_id, analysis), buttons(review_id))
    return "Updated. Press Approve when you are happy."


def edit_help(review_id: int) -> str:
    return (
        "Send one of these, changing the value:\n"
        f"/edit {review_id} priority high\n"
        f"/edit {review_id} intent pricing_enquiry\n"
        f"/edit {review_id} action Call the customer tomorrow\n"
        f"/edit {review_id} summary New summary text"
    )


def handle_update(db_path: str, update: dict) -> None:
    """Process one Telegram button click or typed command."""
    click = update.get("callback_query")
    message = click.get("message", {}) if click else update.get("message", {})
    sender = (click or message).get("from", {}).get("id")

    # Only the configured reviewer, in their private chat, may decide.
    allowed = telegram.chat_id()
    if str(message.get("chat", {}).get("id")) != allowed or str(sender) != allowed:
        logger.warning("Ignored an update from someone who is not the reviewer")
        return

    if click:
        # Only stops the button's loading spinner. It fails for old taps, and that
        # must not stop the decision from being saved.
        try:
            telegram.call("answerCallbackQuery", {"callback_query_id": click["id"]})
        except telegram.TelegramError as error:
            logger.warning("Could not acknowledge the tap: %s", error)
        action, _, number = click.get("data", "").partition(":")
        if not number.isdigit():
            return
        review_id = int(number)
        if action == "approve":
            telegram.send_message(decide(db_path, review_id, "approved"))
        elif action == "reject":
            telegram.send_message(decide(db_path, review_id, "rejected"))
        elif action == "edit":
            telegram.send_message(edit_help(review_id))
        return

    parts = message.get("text", "").split(maxsplit=3)
    if len(parts) == 4 and parts[0] == "/edit" and parts[1].isdigit():
        telegram.send_message(apply_edit(db_path, int(parts[1]), parts[2].lower(), parts[3]))