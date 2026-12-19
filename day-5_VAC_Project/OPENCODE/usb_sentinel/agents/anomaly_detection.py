"""Agent 6 - Anomaly Detection Agent.

Evaluates each *completed* transfer against configurable rules and raises
alerts for administrator review.  It runs after the controlled copy and audit
record, and it never blocks or reverts a transfer.
"""

from __future__ import annotations

import json
import threading
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from ..config import Settings
from ..database import Database
from ..models import Alert, AuditEvent
from ..utils import format_utc, human_size, now_utc, parse_utc
from .base import BaseAgent

SEVERITIES = ("HIGH", "MEDIUM", "LOW")


class AnomalyDetectionAgent(BaseAgent):
    key = "anomaly"
    name = "Anomaly Detection Agent"
    role = "Flags repeated, large, high-volume or off-hours transfers for review without blocking them."

    def __init__(
        self,
        db: Database,
        settings: Settings,
        clock: Callable[[], datetime] | None = None,
    ):
        self.db = db
        self.settings = settings
        self._clock = clock or now_utc
        self._lock = threading.RLock()

    # ----------------------------------------------------------------- evaluate
    def evaluate(self, event: AuditEvent, now: datetime | None = None) -> list[Alert]:
        """Evaluate ``event`` and return newly raised alerts (possibly empty)."""
        if event.transfer_status != "COMPLETED":
            return []
        moment = (now or self._clock()).astimezone(timezone.utc)
        cfg = self.settings.anomaly

        candidates: list[tuple[str, str, str, dict[str, Any]]] = []

        # 1) Unusually large transfer -------------------------------------------------
        if event.file_size >= cfg.large_transfer_bytes:
            candidates.append(
                (
                    "LARGE_TRANSFER",
                    "MEDIUM",
                    f"Large transfer: '{event.file_name}' ({human_size(event.file_size)}) by "
                    f"{event.username} meets or exceeds the {human_size(cfg.large_transfer_bytes)} threshold.",
                    {
                        "file_size": event.file_size,
                        "threshold_bytes": cfg.large_transfer_bytes,
                    },
                )
            )

        with closing(self.db.connect()) as conn:
            # 2) Repeated transfer of the same file by the same user ------------------
            repeat_since = format_utc(moment - timedelta(minutes=cfg.repeat_window_minutes))
            repeat_count = self._count_events(
                conn,
                username=event.username,
                since_utc=repeat_since,
                upto_seq=event.seq,
                file_name=event.file_name,
            )
            if repeat_count >= cfg.repeat_threshold:
                candidates.append(
                    (
                        "REPEATED_TRANSFER",
                        "HIGH",
                        f"Repeated transfer: '{event.file_name}' has been transferred {repeat_count} "
                        f"time(s) by {event.username} within {cfg.repeat_window_minutes} minute(s).",
                        {
                            "count": repeat_count,
                            "threshold": cfg.repeat_threshold,
                            "window_minutes": cfg.repeat_window_minutes,
                            "file_name": event.file_name,
                        },
                    )
                )

            # 3) Unusual transfer volume (rapid burst) by the same user ---------------
            burst_since = format_utc(moment - timedelta(minutes=cfg.burst_window_minutes))
            burst_count = self._count_events(
                conn,
                username=event.username,
                since_utc=burst_since,
                upto_seq=event.seq,
            )
            if burst_count >= cfg.burst_threshold:
                candidates.append(
                    (
                        "RAPID_BURST",
                        "HIGH",
                        f"Unusual transfer volume: {burst_count} transfers by {event.username} "
                        f"within {cfg.burst_window_minutes} minute(s) "
                        f"(threshold {cfg.burst_threshold}).",
                        {
                            "count": burst_count,
                            "threshold": cfg.burst_threshold,
                            "window_minutes": cfg.burst_window_minutes,
                        },
                    )
                )

            # 4) Sensitive classification moved outside working hours -----------------
            if cfg.off_hours_enabled and event.classification in cfg.off_hours_levels:
                local_dt = parse_utc(event.timestamp_utc).astimezone()
                start, end = cfg.off_hours_start, cfg.off_hours_end
                if start == end:
                    in_off_hours = False
                elif start < end:
                    in_off_hours = start <= local_dt.hour < end
                else:
                    in_off_hours = local_dt.hour >= start or local_dt.hour < end
                if in_off_hours:
                    candidates.append(
                        (
                            "OFF_HOURS_SENSITIVE",
                            "LOW",
                            f"Sensitive transfer outside working hours: '{event.file_name}' "
                            f"({event.classification}) was transferred at {local_dt.strftime('%H:%M')} "
                            f"local time by {event.username}.",
                            {
                                "hour_local": local_dt.hour,
                                "local_time": local_dt.isoformat(timespec="minutes"),
                                "off_hours_start": start,
                                "off_hours_end": end,
                                "classification": event.classification,
                            },
                        )
                    )

            created: list[Alert] = []
            if not candidates:
                return created
            for alert_type, severity, message, details in candidates:
                alert = Alert(
                    alert_id=uuid.uuid4().hex,
                    event_id=event.event_id,
                    created_at=format_utc(moment),
                    alert_type=alert_type,
                    severity=severity,
                    message=message,
                    details=details,
                )
                cur = conn.execute(
                    "INSERT OR IGNORE INTO alerts (alert_id, event_id, created_at, alert_type, severity, message, details) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        alert.alert_id,
                        alert.event_id,
                        alert.created_at,
                        alert.alert_type,
                        alert.severity,
                        alert.message,
                        json.dumps(alert.details, sort_keys=True),
                    ),
                )
                if cur.rowcount > 0:
                    created.append(alert)
            conn.commit()
        return created

    def _count_events(
        self,
        conn: Any,
        *,
        username: str,
        since_utc: str,
        upto_seq: int,
        file_name: str | None = None,
    ) -> int:
        sql = (
            "SELECT COUNT(*) AS c FROM events "
            "WHERE username = ? AND transfer_status = 'COMPLETED' "
            "AND timestamp_utc >= ? AND seq <= ?"
        )
        params: list[Any] = [username, since_utc, int(upto_seq)]
        if file_name is not None:
            sql += " AND file_name = ?"
            params.append(file_name)
        row = conn.execute(sql, params).fetchone()
        return int(row["c"]) if row is not None else 0

    # ------------------------------------------------------------------ queries
    def list_alerts(self, limit: int | None = None) -> list[Alert]:
        sql = (
            "SELECT a.*, e.file_name AS file_name, e.username AS username "
            "FROM alerts a LEFT JOIN events e ON e.event_id = a.event_id "
            "ORDER BY a.created_at DESC, a.rowid DESC"
        )
        params: tuple[Any, ...] = ()
        if limit is not None:
            sql += " LIMIT ?"
            params = (int(limit),)
        with closing(self.db.connect()) as conn:
            rows = conn.execute(sql, params).fetchall()
        return [Alert.from_row(r) for r in rows]

    def alerts_for_event(self, event_id: str) -> list[Alert]:
        with closing(self.db.connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM alerts WHERE event_id = ? ORDER BY created_at ASC, rowid ASC",
                (event_id,),
            ).fetchall()
        return [Alert.from_row(r) for r in rows]

    def summary(self) -> dict[str, Any]:
        with closing(self.db.connect()) as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS total,
                       COALESCE(SUM(CASE WHEN severity = 'HIGH' THEN 1 ELSE 0 END), 0) AS high,
                       COALESCE(SUM(CASE WHEN severity = 'MEDIUM' THEN 1 ELSE 0 END), 0) AS medium,
                       COALESCE(SUM(CASE WHEN severity = 'LOW' THEN 1 ELSE 0 END), 0) AS low,
                       COUNT(DISTINCT event_id) AS flagged_events
                FROM alerts
                """
            ).fetchone()
        return {
            "total": int(row["total"]),
            "high": int(row["high"]),
            "medium": int(row["medium"]),
            "low": int(row["low"]),
            "flagged_events": int(row["flagged_events"]),
        }
