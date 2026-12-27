import os

from app import db, sync

ENQUIRY = {
    "name": "Asha Test",
    "email": "asha.test@example.com",
    "message": "Please tell me your pricing.",
}


def events() -> list:
    rows = db.recent_events(os.environ["DATABASE_PATH"])
    return [(step, ref, outcome) for _, step, ref, outcome in rows]


def test_accept_and_duplicate_are_logged(client):
    client.post("/webhook/contact", json=ENQUIRY)
    client.post("/webhook/contact", json=ENQUIRY)
    assert events() == [("enquiry", 1, "accepted"), ("enquiry", 1, "duplicate")]


def test_log_holds_no_personal_data(client):
    client.post("/webhook/contact", json=ENQUIRY)
    text = str(db.recent_events(os.environ["DATABASE_PATH"]))
    for value in ENQUIRY.values():
        assert value not in text


def test_decision_and_hubspot_result_are_logged(client):
    path = os.environ["DATABASE_PATH"]
    review_id = db.create_review(path, {"summary": "x"})
    db.link_contact(path, review_id, "123")
    db.close_review(path, review_id, "approved")
    db.claim_sync(path, review_id)
    db.finish_sync(path, review_id, "failed", "rate_limited")
    assert events() == [
        ("review", 1, "created"),
        ("review", 1, "approved"),
        ("hubspot", 1, "failed:rate_limited"),
    ]


def test_skipped_sync_is_logged(client):
    path = os.environ["DATABASE_PATH"]
    review_id = db.create_review(path, {"summary": "x"})
    db.link_contact(path, review_id, "123")
    assert sync.sync_review(path, review_id) == "skipped"
    assert events()[-1] == ("hubspot", 1, "skipped")