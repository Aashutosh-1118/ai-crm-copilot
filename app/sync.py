"""Write an approved review to HubSpot once, with loop protection."""
import logging

from app import db, hubspot

logger = logging.getLogger("crm_copilot.sync")


def build_properties(review_id: int, final: dict) -> dict[str, str]:
    return {
        "ai_intent": final["intent_category"],
        "ai_priority": final["suggested_priority"],
        "ai_summary": final["summary"],
        "ai_next_action": final["recommended_next_action"],
        "ai_review_id": str(review_id),
    }


def sync_review(db_path: str, review_id: int) -> str:
    """Returns: synced, unchanged, failed:<reason>, skipped or not_linked."""
    review = db.get_review(db_path, review_id)
    link = db.get_link(db_path, review_id)
    if link is None:
        return "not_linked"
    # Protection 1: only approved reviews, and only one sync at a time, once.
    if review is None or review["status"] != "approved" or not db.claim_sync(db_path, review_id):
        db.log_event(db_path, "hubspot", review_id, "skipped")
        return "skipped"

    wanted = build_properties(review_id, review["final"])
    try:
        # Protection 2: if HubSpot already holds these values, do not write.
        # An identical write could still wake up automations.
        if hubspot.get_ai_properties(link["contact_id"]) == wanted:
            result = "unchanged"
        else:
            hubspot.update_contact(link["contact_id"], wanted)
            result = "synced"
    except hubspot.HubSpotError as error:
        db.finish_sync(db_path, review_id, "failed", str(error))
        logger.error("Review %s: HubSpot failed (%s)", review_id, error)
        return f"failed:{error}"

    db.finish_sync(db_path, review_id, "synced", None)
    logger.info("Review %s: HubSpot %s", review_id, result)
    return result