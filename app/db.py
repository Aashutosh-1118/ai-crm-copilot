"""SQLite storage for duplicate protection and the enquiry log.

Only hashes are stored. Names, emails and messages are never written to disk.
"""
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


def _connect(db_path: str) -> sqlite3.Connection:
    connection = sqlite3.connect(db_path, timeout=5)
    connection.execute(SCHEMA)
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
