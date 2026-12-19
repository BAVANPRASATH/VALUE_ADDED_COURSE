"""The Agent Harness - central orchestration layer.

Coordinates the six specialised agents in a deterministic sequence for every
controlled file transfer:

    Device Monitor -> File Activity (identify) -> Classification -> Reason Capture
        -> Controlled File Transfer -> Audit (append + hash chain) -> Anomaly Detection

Security-critical steps are plain deterministic code paths, not AI decisions.
Agents cannot suppress, rewrite or falsify audit events: the harness always
calls the Audit Agent after a transfer attempt, and the Audit Agent exposes no
update or delete operations.
"""

from __future__ import annotations

import getpass
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable

from .agents import (
    AnomalyDetectionAgent,
    AuditAgent,
    ClassificationAgent,
    DeviceMonitorAgent,
    FileActivityAgent,
    ReasonCaptureAgent,
    ReasonError,
)
from .config import Settings
from .database import Database
from .fileops import TransferError
from .models import Alert, AuditEvent, Classification, DeviceInfo, FileInfo
from .utils import format_utc, human_size, now_utc

ProgressCallback = Callable[[str, str, str], None]


@dataclass
class TransferRequest:
    source_path: str = ""
    device: DeviceInfo | None = None
    reason: str | None = None


@dataclass
class TransferResult:
    ok: bool
    stage: str
    message: str
    event: AuditEvent | None = None
    alerts: list[Alert] = field(default_factory=list)
    classification: Classification | None = None
    file: FileInfo | None = None
    destination_path: str | None = None
    anomaly_error: str | None = None


# Ordered stages shown in the UI workflow checklist.
STAGE_ORDER: tuple[str, ...] = (
    "device",
    "file",
    "classify",
    "reason",
    "transfer",
    "audit",
    "anomaly",
)


class AgentHarness:
    """Orchestrates all agents for one USB Sentinel data directory."""

    STAGE_ORDER = STAGE_ORDER

    def __init__(
        self,
        settings: Settings,
        *,
        db: Database | None = None,
        username: str | None = None,
        clock: Callable[[], datetime] | None = None,
        device_agent: Any = None,
        file_agent: Any = None,
        classification_agent: Any = None,
        reason_agent: Any = None,
        audit_agent: Any = None,
        anomaly_agent: Any = None,
    ):
        self.settings = settings
        self.clock = clock or now_utc
        self.username = username or getpass.getuser()
        self.db = db or Database(settings.db_path)
        self.db.initialize()

        self.device_agent = device_agent or DeviceMonitorAgent(settings)
        self.file_agent = file_agent or FileActivityAgent()
        self.classification_agent = classification_agent or ClassificationAgent(
            rules_path=settings.rules_path
        )
        self.reason_agent = reason_agent or ReasonCaptureAgent(settings.allowed_reasons)
        self.audit_agent = audit_agent or AuditAgent(self.db, settings.anchor_path, clock=self.clock)
        self.anomaly_agent = anomaly_agent or AnomalyDetectionAgent(self.db, settings, clock=self.clock)

    # ------------------------------------------------------------------ agents
    def agents(self) -> list[Any]:
        """Return the six agents in workflow order."""
        return [
            self.device_agent,
            self.file_agent,
            self.classification_agent,
            self.reason_agent,
            self.audit_agent,
            self.anomaly_agent,
        ]

    def workflow_steps(self) -> list[tuple[str, str]]:
        """Human-readable (stage key, label) pairs for the UI checklist."""
        return [
            ("device", "Device Monitor Agent - identify destination USB"),
            ("file", "File Activity Agent - identify selected file"),
            ("classify", "Classification Agent - rule-based sensitivity"),
            ("reason", "Reason Capture Agent - require valid reason"),
            ("transfer", "Controlled file transfer - streamed copy"),
            ("audit", "Audit Agent - metadata record + SHA-256 hash chain"),
            ("anomaly", "Anomaly Detection Agent - flags for review (non-blocking)"),
        ]

    # ------------------------------------------------------------------ devices
    def list_devices(self) -> list[DeviceInfo]:
        return self.device_agent.scan()

    def inspect_file(self, source_path: str) -> FileInfo:
        """Identify and classify a file for the UI preview (no transfer, no audit)."""
        return self.file_agent.inspect(source_path)

    def preview_classification(self, source_path: str) -> tuple[FileInfo, Classification]:
        info = self.file_agent.inspect(source_path)
        return info, self.classification_agent.classify_file(info)

    def reload_config(self) -> None:
        """Re-read config.json (thresholds / reasons) and refresh dependent agents."""
        self.settings.reload_from_disk()
        self.reason_agent = ReasonCaptureAgent(self.settings.allowed_reasons)

    # ---------------------------------------------------------------- transfers
    def execute_transfer(
        self,
        request: TransferRequest,
        progress: ProgressCallback | None = None,
    ) -> TransferResult:
        def notify(stage: str, state: str, detail: str = "") -> None:
            if progress is not None:
                try:
                    progress(stage, state, detail)
                except Exception:
                    # A UI/progress callback problem must never alter the workflow.
                    pass

        # ---- Agent 1: Device Monitor -----------------------------------------
        notify("device", "running")
        if request.device is None:
            notify("device", "failed", "no destination selected")
            return TransferResult(False, "device", "No destination device selected. Connect a USB drive or choose the mock USB destination.")
        device = self.device_agent.find(request.device.device_id)
        if device is None or not self.device_agent.is_available(device):
            msg = f"Destination device is not available: {request.device.display_name}"
            notify("device", "failed", "device unavailable")
            return TransferResult(False, "device", msg)
        notify("device", "done", device.display_name)

        # ---- Agent 2a: File Activity (identify the selected file) -------------
        notify("file", "running")
        try:
            file_info = self.file_agent.inspect(request.source_path)
        except TransferError as exc:
            notify("file", "failed", str(exc))
            return TransferResult(False, "file", str(exc))
        notify("file", "done", f"{file_info.name} ({human_size(file_info.size)})")

        # ---- Agent 3: Classification ------------------------------------------
        notify("classify", "running")
        try:
            classification = self.classification_agent.classify_file(file_info)
        except Exception as exc:
            msg = f"Classification failed: {exc}"
            notify("classify", "failed", msg)
            return TransferResult(False, "classification", msg, file=file_info)
        notify("classify", "done", f"{classification.level} [{', '.join(classification.rule_ids)}]")

        # ---- Agent 4: Reason Capture ------------------------------------------
        notify("reason", "running")
        try:
            reason = self.reason_agent.validate(request.reason)
        except ReasonError as exc:
            notify("reason", "failed", "reason rejected")
            return TransferResult(
                False, "reason", str(exc), classification=classification, file=file_info
            )
        notify("reason", "done", reason)

        # ---- Agent 2b: Controlled file transfer -------------------------------
        notify("transfer", "running")
        moment = self.clock()
        timestamp_utc = format_utc(moment)
        status = "COMPLETED"
        ok = True
        failure_reason: str | None = None
        destination_path = ""
        transfer_message = ""
        try:
            outcome = self.file_agent.transfer(file_info.path, device.path)
            destination_path = outcome.destination_path
            transfer_message = f"Copied '{file_info.name}' to {destination_path}"
            notify("transfer", "done", f"{human_size(outcome.bytes_written)} written")
        except TransferError as exc:
            ok = False
            status = "FAILED"
            failure_reason = str(exc)
            transfer_message = str(exc)
            notify("transfer", "failed", failure_reason)
        except Exception as exc:  # unexpected errors are still recorded as FAILED
            ok = False
            status = "FAILED"
            failure_reason = f"Unexpected transfer error: {exc}"
            transfer_message = failure_reason
            notify("transfer", "failed", failure_reason)

        # ---- Agent 5: Audit (always runs for a transfer attempt) --------------
        notify("audit", "running")
        try:
            event = self.audit_agent.record(
                timestamp_utc=timestamp_utc,
                username=self.username,
                file_name=file_info.name,
                source_path=file_info.path,
                destination_device=device.destination_label,
                device_id=device.device_id,
                destination_path=destination_path,
                file_size=file_info.size,
                classification=classification.level,
                classification_rules=classification.rule_ids,
                reason=reason,
                transfer_status=status,
                failure_reason=failure_reason,
            )
        except Exception as exc:
            msg = (
                f"Audit recording failed after the transfer attempt: {exc}"
                if ok
                else f"Transfer failed ({failure_reason}) and audit recording also failed: {exc}"
            )
            notify("audit", "failed", str(exc))
            return TransferResult(
                False,
                "audit",
                msg,
                classification=classification,
                file=file_info,
                destination_path=destination_path or None,
            )
        notify("audit", "done", f"event #{event.seq} appended to hash chain")

        # ---- Agent 6: Anomaly Detection (non-blocking) ------------------------
        alerts: list[Alert] = []
        anomaly_error: str | None = None
        if ok:
            notify("anomaly", "running")
            try:
                alerts = self.anomaly_agent.evaluate(event, now=moment)
                detail = f"{len(alerts)} alert(s) raised" if alerts else "no anomalies detected"
                notify("anomaly", "done", detail)
            except Exception as exc:
                anomaly_error = str(exc)
                notify("anomaly", "failed", f"evaluation error: {exc}")
        else:
            notify("anomaly", "skipped", "not evaluated for failed transfers")

        if ok:
            return TransferResult(
                ok=True,
                stage="completed",
                message=transfer_message,
                event=event,
                alerts=alerts,
                classification=classification,
                file=file_info,
                destination_path=destination_path,
                anomaly_error=anomaly_error,
            )
        return TransferResult(
            ok=False,
            stage="transfer",
            message=f"Transfer failed: {failure_reason}",
            event=event,
            alerts=alerts,
            classification=classification,
            file=file_info,
            destination_path=None,
            anomaly_error=anomaly_error,
        )
