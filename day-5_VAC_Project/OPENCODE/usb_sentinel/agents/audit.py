"""Agent 5 - Audit Agent.

Appends metadata-only transfer events to SQLite and chains every record to the
previous one with SHA-256.  Database triggers make the events table append-only
for normal application workflows (UPDATE and DELETE are rejected).

Integrity model (stated honestly): the hash chain plus a separately stored
"anchor" file holding the latest sequence number and head hash detects casual
or out-of-band modification of existing rows, deletion of rows and truncation
of the tail.  It is tamper-evident, not tamper-proof: a determined attacker who
can rewrite the database, the anchor file *and* recompute every hash could
forge a self-consistent log.  Protecting the files with OS permissions or an
external anchor is required to raise the bar further.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from ..database import Database
from ..models import (
    AuditEvent,
    RecordCheck,
    VerificationIssue,
    VerificationReport,
    compute_event_hash,
)
from ..utils import GENESIS_HASH, format_utc, now_utc
from .base import BaseAgent

_HEX64 = re.compile(r"^[0-9a-f]{64}$")

_INSERT_SQL = """
INSERT INTO events (
    seq, event_id, timestamp_utc, username, file_name, source_path,
    destination_device, device_id, destination_path, file_size, classification,
    classification_rules, reason, transfer_status, failure_reason,
    prev_hash, record_hash
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


class AuditAgent(BaseAgent):
    key = "audit"
    name = "Audit Agent"
    role = "Stores transfer metadata in an append-only, hash-chained audit log."

    def __init__(
        self,
        db: Database,
        anchor_path: str | Path,
        clock: Callable[[], datetime] | None = None,
    ):
        self.db = db
        self.anchor_path = Path(anchor_path)
        self._clock = clock or now_utc
        self._lock = threading.RLock()
        self.db.initialize()
        with closing(self.db.connect()) as conn:
            count = int(conn.execute("SELECT COUNT(*) AS c FROM events").fetchone()["c"])
        if not self.anchor_path.exists() and count == 0:
            self._write_anchor(0, GENESIS_HASH)

    # ------------------------------------------------------------------ append
    def record(
        self,
        *,
        timestamp_utc: str,
        username: str,
        file_name: str,
        source_path: str,
        destination_device: str,
        device_id: str,
        destination_path: str,
        file_size: int,
        classification: str,
        classification_rules: list[str],
        reason: str,
        transfer_status: str,
        failure_reason: str | None = None,
    ) -> AuditEvent:
        """Append one event to the hash chain and return it.

        There is deliberately no update or delete method in this class.
        """
        with self._lock:
            with closing(self.db.connect()) as conn:
                try:
                    conn.execute("BEGIN IMMEDIATE")
                    row = conn.execute(
                        "SELECT seq, record_hash FROM events ORDER BY seq DESC LIMIT 1"
                    ).fetchone()
                    seq = int(row["seq"]) + 1 if row is not None else 1
                    prev_hash = row["record_hash"] if row is not None else GENESIS_HASH

                    event = AuditEvent(
                        seq=seq,
                        event_id=uuid.uuid4().hex,
                        timestamp_utc=timestamp_utc,
                        username=username,
                        file_name=file_name,
                        source_path=source_path,
                        destination_device=destination_device,
                        device_id=device_id,
                        destination_path=destination_path,
                        file_size=int(file_size),
                        classification=classification,
                        classification_rules=list(classification_rules),
                        reason=reason,
                        transfer_status=transfer_status,
                        failure_reason=failure_reason,
                        prev_hash=prev_hash,
                        record_hash="",
                    )
                    event.record_hash = compute_event_hash(event)
                    conn.execute(
                        _INSERT_SQL,
                        (
                            event.seq,
                            event.event_id,
                            event.timestamp_utc,
                            event.username,
                            event.file_name,
                            event.source_path,
                            event.destination_device,
                            event.device_id,
                            event.destination_path,
                            event.file_size,
                            event.classification,
                            json.dumps(event.classification_rules),
                            event.reason,
                            event.transfer_status,
                            event.failure_reason,
                            event.prev_hash,
                            event.record_hash,
                        ),
                    )
                    conn.commit()
                except Exception:
                    conn.rollback()
                    raise
            # Seal the new head outside the DB transaction but inside the lock.
            self._write_anchor(event.seq, event.record_hash)
            return event

    # ----------------------------------------------------------------- queries
    def list_events(self, limit: int | None = None) -> list[AuditEvent]:
        sql = "SELECT * FROM events ORDER BY seq DESC"
        params: tuple[Any, ...] = ()
        if limit is not None:
            sql += " LIMIT ?"
            params = (int(limit),)
        with closing(self.db.connect()) as conn:
            rows = conn.execute(sql, params).fetchall()
        return [AuditEvent.from_row(r) for r in rows]

    def get_event(self, event_id: str) -> AuditEvent | None:
        with closing(self.db.connect()) as conn:
            row = conn.execute("SELECT * FROM events WHERE event_id = ?", (event_id,)).fetchone()
        return AuditEvent.from_row(row) if row is not None else None

    def event_count(self) -> int:
        with closing(self.db.connect()) as conn:
            return int(conn.execute("SELECT COUNT(*) AS c FROM events").fetchone()["c"])

    def summary(self) -> dict[str, Any]:
        with closing(self.db.connect()) as conn:
            ev = conn.execute(
                """
                SELECT COUNT(*) AS total,
                       COALESCE(SUM(CASE WHEN transfer_status = 'COMPLETED' THEN 1 ELSE 0 END), 0) AS completed,
                       COALESCE(SUM(CASE WHEN transfer_status = 'FAILED' THEN 1 ELSE 0 END), 0) AS failed,
                       COALESCE(MAX(seq), 0) AS last_seq,
                       MAX(timestamp_utc) AS last_timestamp
                FROM events
                """
            ).fetchone()
            alerts = conn.execute(
                "SELECT COUNT(*) AS total, COUNT(DISTINCT event_id) AS flagged_events FROM alerts"
            ).fetchone()
        return {
            "total": int(ev["total"]),
            "completed": int(ev["completed"]),
            "failed": int(ev["failed"]),
            "last_seq": int(ev["last_seq"]),
            "last_timestamp": ev["last_timestamp"],
            "alerts": int(alerts["total"]),
            "flagged_events": int(alerts["flagged_events"]),
        }

    # -------------------------------------------------------------- verification
    def _read_anchor(self) -> tuple[dict[str, Any] | None, str]:
        """Return ``(anchor_document, status)`` where status is ok/missing/corrupt."""
        if not self.anchor_path.exists():
            return None, "missing"
        try:
            doc = json.loads(self.anchor_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None, "corrupt"
        if not isinstance(doc, dict):
            return None, "corrupt"
        seq = doc.get("seq")
        count = doc.get("count")
        head = doc.get("head_hash")
        if (
            not isinstance(seq, int)
            or not isinstance(count, int)
            or seq < 0
            or count < 0
            or not isinstance(head, str)
            or not _HEX64.match(head)
        ):
            return None, "corrupt"
        return doc, "ok"

    def _write_anchor(self, seq: int, head_hash: str) -> None:
        doc = {
            "version": 1,
            "seq": int(seq),
            "count": int(seq),
            "head_hash": head_hash,
            "sealed_at_utc": format_utc(self._clock()),
        }
        self.anchor_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.anchor_path.with_name(self.anchor_path.name + ".tmp")
        tmp.write_text(json.dumps(doc, indent=2), encoding="utf-8")
        self._replace_file(tmp, self.anchor_path)

    @staticmethod
    def _replace_file(source: Path, target: Path, attempts: int = 8) -> None:
        """Atomically replace ``target`` with ``source``.

        On Windows, ``os.replace`` can fail transiently with a sharing violation
        or access-denied error while anti-malware scanners, indexers or backup
        tools briefly hold ``target`` open.  Retry briefly before giving up.
        """
        for attempt in range(attempts):
            try:
                os.replace(source, target)
                return
            except PermissionError:
                if attempt == attempts - 1:
                    raise
                time.sleep(0.01 * (attempt + 1))

    def verify_chain(self) -> VerificationReport:
        """Recompute the whole chain and compare it with the sealed anchor."""
        with closing(self.db.connect()) as conn:
            rows = conn.execute("SELECT * FROM events ORDER BY seq ASC").fetchall()

        issues: list[VerificationIssue] = []
        checks: list[RecordCheck] = []
        expected_prev = GENESIS_HASH
        expected_seq = 1
        head_seq = 0
        head_hash = GENESIS_HASH

        for row in rows:
            event = AuditEvent.from_row(row)
            codes: list[str] = []
            if event.seq != expected_seq:
                codes.append("SEQUENCE_GAP")
                issues.append(
                    VerificationIssue(
                        event.seq,
                        "SEQUENCE_GAP",
                        f"Expected sequence number {expected_seq} but found {event.seq}; "
                        "one or more records may have been deleted or reordered.",
                    )
                )
            if event.prev_hash != expected_prev:
                codes.append("BROKEN_LINK")
                issues.append(
                    VerificationIssue(
                        event.seq,
                        "BROKEN_LINK",
                        f"Record {event.seq} does not link to the preceding record "
                        "(previous-hash mismatch).",
                    )
                )
            recomputed = compute_event_hash(event)
            if recomputed != event.record_hash:
                codes.append("MODIFIED_RECORD")
                issues.append(
                    VerificationIssue(
                        event.seq,
                        "MODIFIED_RECORD",
                        f"Record {event.seq} content no longer matches its stored SHA-256 hash; "
                        "the record was modified after it was written.",
                    )
                )
            checks.append(
                RecordCheck(
                    seq=event.seq,
                    event_id=event.event_id,
                    timestamp_utc=event.timestamp_utc,
                    ok=not codes,
                    codes=codes,
                )
            )
            expected_prev = event.record_hash
            expected_seq = event.seq + 1
            head_seq = event.seq
            head_hash = event.record_hash

        anchor, status = self._read_anchor()
        anchor_seq = anchor_count = anchor_hash = None
        if status == "corrupt":
            issues.append(
                VerificationIssue(
                    None,
                    "ANCHOR_MISMATCH",
                    "The sealed anchor file is unreadable or malformed; the sealed head cannot be trusted.",
                )
            )
        elif status == "missing":
            if rows:
                issues.append(
                    VerificationIssue(
                        None,
                        "ANCHOR_MISMATCH",
                        "The sealed anchor file is missing but audit records exist; the log head "
                        "cannot be confirmed (possible deletion of the anchor or rollback).",
                    )
                )
        else:
            assert anchor is not None
            anchor_seq = int(anchor["seq"])
            anchor_count = int(anchor["count"])
            anchor_hash = str(anchor["head_hash"])
            if anchor_count != len(rows) or anchor_seq != head_seq or anchor_hash != head_hash:
                issues.append(
                    VerificationIssue(
                        None,
                        "ANCHOR_MISMATCH",
                        "The audit database head does not match the sealed anchor "
                        f"(database: seq {head_seq}, {len(rows)} record(s), hash {head_hash[:16]}...; "
                        f"anchor: seq {anchor_seq}, {anchor_count} record(s), hash {anchor_hash[:16]}...). "
                        "Records may have been appended, removed or rolled back outside the application.",
                    )
                )

        return VerificationReport(
            valid=not issues,
            checked_at_utc=format_utc(self._clock()),
            events_checked=len(rows),
            issues=issues,
            records=checks,
            anchor_seq=anchor_seq,
            anchor_count=anchor_count,
            anchor_hash=anchor_hash,
            anchor_status=status,
            db_head_seq=head_seq,
            db_head_hash=head_hash,
            anchor_path=str(self.anchor_path),
        )
