"""SQLite storage for duplicate protection, reviews and the execution log.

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


# Which HubSpot contact a review belongs to. We keep the contact id, not the email.
LINK_SCHEMA = """
CREATE TABLE IF NOT EXISTS review_links (
    review_id  INTEGER PRIMARY KEY,
    contact_id TEXT NOT NULL,
    sync       TEXT NOT NULL DEFAULT 'waiting',
    error      TEXT,
    synced_at  TEXT
)
"""


# One row per thing that happened. Only step names, ids and short result codes.
EVENT_SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    at      TEXT NOT NULL,
    step    TEXT NOT NULL,
    ref     INTEGER,
    outcome TEXT NOT NULL
)
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect(db_path: str) -> sqlite3.Connection:
    connection = sqlite3.connect(db_path, timeout=5)
    connection.execute(SCHEMA)
    connection.execute(REVIEW_SCHEMA)
    connection.execute(LINK_SCHEMA)
    connection.execute(EVENT_SCHEMA)
    return connection


def _event(connection: sqlite3.Connection, step: str, ref: int | None, outcome: str) -> None:
    connection.execute(
        "INSERT INTO events (at, step, ref, outcome) VALUES (?, ?, ?, ?)",
        (_now(), step, ref, outcome),
    )


def log_event(db_path: str, step: str, ref: int | None, outcome: str) -> None:
    """Record a failure or a skip. Never let logging hide the original problem."""
    try:
        with closing(_connect(db_path)) as connection, connection:
            _event(connection, step, ref, outcome)
    except sqlite3.Error:
        pass


def recent_events(db_path: str, limit: int = 30) -> list[tuple]:
    """Newest events, returned oldest first: (at, step, ref, outcome)."""
    with closing(_connect(db_path)) as connection, connection:
        rows = connection.execute(
            "SELECT at, step, ref, outcome FROM events ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return rows[::-1]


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
            _event(connection, "enquiry", cursor.lastrowid, "accepted")
            return cursor.lastrowid, False, known_contact

        record_id = connection.execute(
            "SELECT id FROM enquiries WHERE enquiry_key = ?", (enquiry_key,)
        ).fetchone()[0]
        _event(connection, "enquiry", record_id, "duplicate")
        return record_id, True, True


def create_review(db_path: str, analysis: dict) -> int:
    """Store a new pending review. 'original' is never changed afterwards."""
    text = json.dumps(analysis)
    with closing(_connect(db_path)) as connection, connection:
        review_id = connection.execute(
            "INSERT INTO reviews (original, final, created_at) VALUES (?, ?, ?)",
            (text, text, _now()),
        ).lastrowid
        _event(connection, "review", review_id, "created")
        return review_id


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
        changed = connection.execute(
            "UPDATE reviews SET final = ?, edited = 1 WHERE id = ? AND status = 'pending'",
            (json.dumps(analysis), review_id),
        ).rowcount == 1
        if changed:
            _event(connection, "review", review_id, "edited")
        return changed


def close_review(db_path: str, review_id: int, status: str) -> bool:
    """Move pending -> approved, rejected or send_failed, exactly once."""
    with closing(_connect(db_path)) as connection, connection:
        changed = connection.execute(
            "UPDATE reviews SET status = ?, decided_at = ? WHERE id = ? AND status = 'pending'",
            (status, _now(), review_id),
        ).rowcount == 1
        if changed:
            _event(connection, "review", review_id, status)
        return changed


def link_contact(db_path: str, review_id: int, contact_id: str) -> None:
    with closing(_connect(db_path)) as connection, connection:
        connection.execute(
            "INSERT INTO review_links (review_id, contact_id) VALUES (?, ?)",
            (review_id, contact_id),
        )


def get_link(db_path: str, review_id: int) -> dict | None:
    with closing(_connect(db_path)) as connection, connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            "SELECT * FROM review_links WHERE review_id = ?", (review_id,)
        ).fetchone()
    return dict(row) if row else None


def claim_sync(db_path: str, review_id: int) -> bool:
    """Only one caller can move waiting/failed to syncing."""
    with closing(_connect(db_path)) as connection, connection:
        return connection.execute(
            "UPDATE review_links SET sync = 'syncing', error = NULL "
            "WHERE review_id = ? AND sync IN ('waiting', 'failed')",
            (review_id,),
        ).rowcount == 1


def finish_sync(db_path: str, review_id: int, state: str, error: str | None) -> None:
    with closing(_connect(db_path)) as connection, connection:
        connection.execute(
            "UPDATE review_links SET sync = ?, error = ?, synced_at = ? WHERE review_id = ?",
            (state, error, _now() if state == "synced" else None, review_id),
        )
        _event(connection, "hubspot", review_id, f"{state}:{error}" if error else state)