"""SQLite storage for duplicate protection, the enquiry log and reviews.

Names, emails and raw messages are never written to disk. Reviews do store the
analysis (summary, budget and so on), so use fictional data only.
"""
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS enquiries (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    enquiry_key TEXT NOT NULL UNIQUE,
    contact_key TEXT NOT NULL,
    received_at TEXT NOT NULL
)
"""


REVIEW_SCHEMA = """
CREATE TABLE IF NOT EXISTS reviews (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    status     TEXT NOT NULL DEFAULT 'pending',
    edited     INTEGER NOT NULL DEFAULT 0,
    original   TEXT NOT NULL,
    final      TEXT NOT NULL,
    created_at TEXT NOT NULL,
    decided_at TEXT
)
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect(db_path: str) -> sqlite3.Connection:
    connection = sqlite3.connect(db_path, timeout=5)
    connection.execute(SCHEMA)
    connection.execute(REVIEW_SCHEMA)
    return connection


def save_enquiry(db_path: str, enquiry_key: str, contact_key: str) -> tuple[int, bool, bool]:
    """Save an enquiry once.

    Returns (record_id, is_duplicate, known_contact).
    The UNIQUE column makes the database reject repeats, even if two
    identical requests arrive at the same moment.
    """
    with closing(_connect(db_path)) as connection, connection:
        known_contact = connection.execute(
            "SELECT 1 FROM enquiries WHERE contact_key = ? LIMIT 1", (contact_key,)
        ).fetchone() is not None

        cursor = connection.execute(
            "INSERT OR IGNORE INTO enquiries (enquiry_key, contact_key, received_at) "
            "VALUES (?, ?, ?)",
            (enquiry_key, contact_key, datetime.now(timezone.utc).isoformat()),
        )
        if cursor.rowcount == 1:
            return cursor.lastrowid, False, known_contact

        record_id = connection.execute(
            "SELECT id FROM enquiries WHERE enquiry_key = ?", (enquiry_key,)
        ).fetchone()[0]
        return record_id, True, True


def create_review(db_path: str, analysis: dict) -> int:
    """Store a new pending review. 'original' is never changed afterwards."""
    text = json.dumps(analysis)
    with closing(_connect(db_path)) as connection, connection:
        return connection.execute(
            "INSERT INTO reviews (original, final, created_at) VALUES (?, ?, ?)",
            (text, text, _now()),
        ).lastrowid


def get_review(db_path: str, review_id: int) -> dict | None:
    with closing(_connect(db_path)) as connection, connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute("SELECT * FROM reviews WHERE id = ?", (review_id,)).fetchone()
    if row is None:
        return None
    review = dict(row)
    review["original"] = json.loads(review["original"])
    review["final"] = json.loads(review["final"])
    review["edited"] = bool(review["edited"])
    return review


def update_review(db_path: str, review_id: int, analysis: dict) -> bool:
    """Save a reviewer's edit, only while the review is pending."""
    with closing(_connect(db_path)) as connection, connection:
        return connection.execute(
            "UPDATE reviews SET final = ?, edited = 1 WHERE id = ? AND status = 'pending'",
            (json.dumps(analysis), review_id),
        ).rowcount == 1


def close_review(db_path: str, review_id: int, status: str) -> bool:
    """Move pending -> approved, rejected or send_failed, exactly once."""
    with closing(_connect(db_path)) as connection, connection:
        return connection.execute(
            "UPDATE reviews SET status = ?, decided_at = ? WHERE id = ? AND status = 'pending'",
            (status, _now(), review_id),
        ).rowcount == 1
