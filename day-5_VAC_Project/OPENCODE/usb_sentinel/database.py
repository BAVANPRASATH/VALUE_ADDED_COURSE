"""SQLite schema and connection helpers for the audit database."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    seq                 INTEGER PRIMARY KEY,
    event_id            TEXT NOT NULL UNIQUE,
    timestamp_utc       TEXT NOT NULL,
    username            TEXT NOT NULL,
    file_name           TEXT NOT NULL,
    source_path         TEXT NOT NULL,
    destination_device  TEXT NOT NULL,
    device_id           TEXT NOT NULL,
    destination_path    TEXT NOT NULL,
    file_size           INTEGER NOT NULL,
    classification      TEXT NOT NULL,
    classification_rules TEXT NOT NULL,
    reason              TEXT NOT NULL,
    transfer_status     TEXT NOT NULL,
    failure_reason      TEXT,
    prev_hash           TEXT NOT NULL,
    record_hash         TEXT NOT NULL
);

-- Audit events are append-only at the database level: normal workflows can
-- INSERT and SELECT, but UPDATE and DELETE are rejected by these triggers.
CREATE TRIGGER IF NOT EXISTS events_no_update
BEFORE UPDATE ON events
BEGIN
    SELECT RAISE(ABORT, 'Audit events are append-only: UPDATE is not permitted');
END;

CREATE TRIGGER IF NOT EXISTS events_no_delete
BEFORE DELETE ON events
BEGIN
    SELECT RAISE(ABORT, 'Audit events are append-only: DELETE is not permitted');
END;

CREATE TABLE IF NOT EXISTS alerts (
    alert_id    TEXT PRIMARY KEY,
    event_id    TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    alert_type  TEXT NOT NULL,
    severity    TEXT NOT NULL,
    message     TEXT NOT NULL,
    details     TEXT NOT NULL,
    UNIQUE (event_id, alert_type)
);

CREATE INDEX IF NOT EXISTS idx_events_timestamp ON events(timestamp_utc);
CREATE INDEX IF NOT EXISTS idx_events_user_file ON events(username, file_name);
CREATE INDEX IF NOT EXISTS idx_alerts_event ON alerts(event_id);
"""


class Database:
    """Thin wrapper that opens short-lived connections to the audit DB."""

    def __init__(self, path: str | Path):
        self.path = Path(path)

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as conn:
            conn.executescript(SCHEMA)
            conn.commit()
