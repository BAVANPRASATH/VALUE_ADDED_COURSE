"""Domain models shared by agents, the harness and the UI.

No model in this module ever carries the *contents* of a transferred file.
Only metadata is represented and persisted.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Iterable

from .utils import GENESIS_HASH


# ---------------------------------------------------------------------------
# Devices / files / classification
# ---------------------------------------------------------------------------
@dataclass
class DeviceInfo:
    device_id: str
    label: str
    drive_letter: str
    path: str
    filesystem: str
    total_bytes: int
    free_bytes: int
    is_mock: bool = False
    kind: str = "Removable"

    @property
    def display_name(self) -> str:
        return f"{self.drive_letter}  |  {self.label}"

    @property
    def destination_label(self) -> str:
        """Compact label stored in the audit trail for the destination device."""
        if self.is_mock:
            return f"{self.drive_letter} ({self.label})"
        return f"{self.drive_letter} {self.label}".strip()

    def to_dict(self) -> dict[str, Any]:
        return {
            "device_id": self.device_id,
            "label": self.label,
            "drive_letter": self.drive_letter,
            "path": self.path,
            "filesystem": self.filesystem,
            "total_bytes": self.total_bytes,
            "free_bytes": self.free_bytes,
            "is_mock": self.is_mock,
            "kind": self.kind,
        }


@dataclass
class FileInfo:
    name: str
    path: str
    size: int
    modified_utc: str | None = None


@dataclass
class Classification:
    level: str
    rule_ids: list[str] = field(default_factory=list)
    rule_names: list[str] = field(default_factory=list)
    explanation: str = ""


# ---------------------------------------------------------------------------
# Audit events
# ---------------------------------------------------------------------------
@dataclass
class AuditEvent:
    seq: int
    event_id: str
    timestamp_utc: str
    username: str
    file_name: str
    source_path: str
    destination_device: str
    device_id: str
    destination_path: str
    file_size: int
    classification: str
    classification_rules: list[str]
    reason: str
    transfer_status: str
    failure_reason: str | None
    prev_hash: str
    record_hash: str = ""

    @classmethod
    def from_row(cls, row: Any) -> "AuditEvent":
        rules_raw = row["classification_rules"]
        try:
            rules = json.loads(rules_raw) if rules_raw else []
        except (TypeError, ValueError):
            rules = [str(rules_raw)] if rules_raw else []
        if not isinstance(rules, list):
            rules = [str(rules)]
        return cls(
            seq=int(row["seq"]),
            event_id=row["event_id"],
            timestamp_utc=row["timestamp_utc"],
            username=row["username"],
            file_name=row["file_name"],
            source_path=row["source_path"],
            destination_device=row["destination_device"],
            device_id=row["device_id"],
            destination_path=row["destination_path"],
            file_size=int(row["file_size"]),
            classification=row["classification"],
            classification_rules=[str(r) for r in rules],
            reason=row["reason"],
            transfer_status=row["transfer_status"],
            failure_reason=row["failure_reason"],
            prev_hash=row["prev_hash"],
            record_hash=row["record_hash"],
        )


# Fields that are covered by the record hash (everything except the hash itself).
HASHED_EVENT_FIELDS = (
    "seq",
    "event_id",
    "timestamp_utc",
    "username",
    "file_name",
    "source_path",
    "destination_device",
    "device_id",
    "destination_path",
    "file_size",
    "classification",
    "classification_rules",
    "reason",
    "transfer_status",
    "failure_reason",
    "prev_hash",
)


def event_hash_payload(event: AuditEvent) -> dict[str, Any]:
    return {name: getattr(event, name) for name in HASHED_EVENT_FIELDS}


def compute_event_hash(event: AuditEvent) -> str:
    """Compute SHA-256(prev_hash + '|' + canonical_json(payload)).

    ``json.dumps(..., sort_keys=True, separators=(",", ":"))`` produces a
    deterministic byte representation regardless of dictionary ordering.
    """
    payload = event_hash_payload(event)
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    material = f"{event.prev_hash}|{body}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()


# ---------------------------------------------------------------------------
# Alerts
# ---------------------------------------------------------------------------
@dataclass
class Alert:
    alert_id: str
    event_id: str
    created_at: str
    alert_type: str
    severity: str
    message: str
    details: dict[str, Any] = field(default_factory=dict)
    # Joined / convenience fields (not persisted on the alert row itself)
    file_name: str = ""
    username: str = ""

    @classmethod
    def from_row(cls, row: Any) -> "Alert":
        keys = row.keys()
        try:
            details = json.loads(row["details"]) if row["details"] else {}
        except (TypeError, ValueError):
            details = {}
        if not isinstance(details, dict):
            details = {"value": details}
        return cls(
            alert_id=row["alert_id"],
            event_id=row["event_id"],
            created_at=row["created_at"],
            alert_type=row["alert_type"],
            severity=row["severity"],
            message=row["message"],
            details=details,
            file_name=row["file_name"] if "file_name" in keys and row["file_name"] is not None else "",
            username=row["username"] if "username" in keys and row["username"] is not None else "",
        )


# ---------------------------------------------------------------------------
# Verification reports
# ---------------------------------------------------------------------------
@dataclass
class VerificationIssue:
    seq: int | None
    code: str
    message: str


@dataclass
class RecordCheck:
    seq: int
    event_id: str
    timestamp_utc: str
    ok: bool
    codes: list[str] = field(default_factory=list)


@dataclass
class VerificationReport:
    valid: bool
    checked_at_utc: str
    events_checked: int
    issues: list[VerificationIssue] = field(default_factory=list)
    records: list[RecordCheck] = field(default_factory=list)
    anchor_seq: int | None = None
    anchor_hash: str | None = None
    anchor_count: int | None = None
    anchor_status: str = "missing"
    db_head_seq: int = 0
    db_head_hash: str = GENESIS_HASH
    anchor_path: str = ""

    def summary(self) -> str:
        if self.valid:
            return f"VALID - {self.events_checked} record(s) verified, hash chain and sealed anchor match."
        n = len(self.issues)
        return f"INVALID - {n} integrity issue(s) detected across {self.events_checked} record(s)."

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "checked_at_utc": self.checked_at_utc,
            "events_checked": self.events_checked,
            "issues": [vars(i) for i in self.issues],
            "anchor_status": self.anchor_status,
            "anchor_seq": self.anchor_seq,
            "anchor_count": self.anchor_count,
            "anchor_hash": self.anchor_hash,
            "db_head_seq": self.db_head_seq,
            "db_head_hash": self.db_head_hash,
            "anchor_path": self.anchor_path,
        }


def iter_classification_levels() -> Iterable[str]:
    return ("Public", "Internal", "Confidential", "Restricted")
