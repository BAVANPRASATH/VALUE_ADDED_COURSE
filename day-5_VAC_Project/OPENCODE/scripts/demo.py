"""Headless walkthrough of the USB Sentinel demonstration scenario.

Runs the complete record-and-deter workflow through the Agent Harness using
synthetic files and a temporary data directory (unless --home is given):

  1. Launch / show agents
  2. Select the mock USB destination
  3. Attempt a transfer without a reason -> rejected, nothing copied or logged
  4. Select synthetic Internal_Exam_Schedule.pdf -> classified Confidential
  5. Enter reason "Academic Work" -> controlled copy -> audit -> anomaly check
  6. Verify the audit log hash chain and sealed anchor
  7. Show classification examples and tamper detection (temp demo database)

Usage:
    python scripts/demo.py [--home DIR] [--keep]
"""

from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import make_synthetic_file  # noqa: E402

from usb_sentinel.agents import AuditAgent  # noqa: E402
from usb_sentinel.config import Settings  # noqa: E402
from usb_sentinel.database import Database  # noqa: E402
from usb_sentinel.harness import AgentHarness, TransferRequest  # noqa: E402
from usb_sentinel.utils import human_size, local_time  # noqa: E402


def rule(title: str) -> None:
    print(f"\n{'=' * 78}\n{title}\n{'=' * 78}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the USB Sentinel demo scenario headlessly.")
    parser.add_argument("--home", help="Data directory to use (default: a temporary directory).")
    parser.add_argument("--keep", action="store_true", help="Keep the temporary data directory.")
    args = parser.parse_args(argv)

    temp_dir: str | None = None
    if args.home:
        home = Path(args.home).expanduser().resolve()
    else:
        temp_dir = tempfile.mkdtemp(prefix="usb-sentinel-demo-")
        home = Path(temp_dir).resolve()

    try:
        settings = Settings.load(home)
        settings.anomaly.off_hours_enabled = False  # keep the demo output deterministic at any hour
        harness = AgentHarness(settings, username="demo.user")

        rule("1. Launch USB Sentinel and load the six agents")
        for index, agent in enumerate(harness.agents(), start=1):
            print(f"  Agent {index}: {agent.name:<26} {agent.role}")
        print(f"\n  Data folder : {settings.home}")
        print(f"  Audit DB    : {settings.db_path}")
        print(f"  Signed in as: {harness.username}")

        rule("2. Connect a USB drive / select the mock USB folder")
        devices = harness.list_devices()
        for d in devices:
            print(f"  - {d.display_name:<28} id={d.device_id:<14} type={d.kind:<16} path={d.path}")
        device = harness.device_agent.mock_device()
        print(f"\n  Selected destination: {device.display_name}  ({device.path})")

        rule("3. Create synthetic demonstration files (contents are fake)")
        synthetic_dir = settings.home / "synthetic"
        schedule = make_synthetic_file(synthetic_dir / "Internal_Exam_Schedule.pdf", 1024 * 1024)
        print(f"  Created {schedule}  ({human_size(schedule.stat().st_size)})")

        rule("4. Select Internal_Exam_Schedule.pdf - device + file agents identify it")
        steps: list[str] = []

        def progress(stage: str, state: str, detail: str = "") -> None:
            marker = {"running": "..", "done": "ok", "failed": "XX", "skipped": "--"}.get(state, "  ")
            steps.append(f"    [{marker}] {stage:<8} {state:<8} {detail}")

        rejected = harness.execute_transfer(
            TransferRequest(source_path=str(schedule), device=device, reason=None), progress=progress
        )
        print("\n  Attempt without a reason (Reason Capture Agent must reject it):")
        for line in steps:
            print(line)
        print(f"\n  Result: ok={rejected.ok} stage={rejected.stage} message={rejected.message}")
        print(f"  Audit events so far: {harness.audit_agent.event_count()} (rejected attempts are not transfers)")
        print(f"  Files in mock USB  : {[p.name for p in settings.mock_usb_dir.iterdir()]}")

        rule("5. Classification preview - transparent rule-based result")
        info, classification = harness.preview_classification(str(schedule))
        print(f"  File            : {info.name}  ({human_size(info.size)})")
        print(f"  Classification  : {classification.level}")
        print(f"  Matched rules   : {', '.join(classification.rule_ids)}  ({', '.join(classification.rule_names)})")
        print(f"  Explanation     : {classification.explanation}")

        rule("6. Provide reason 'Academic Work' - controlled copy, audit and anomaly check")
        steps.clear()
        result = harness.execute_transfer(
            TransferRequest(source_path=str(schedule), device=device, reason="Academic Work"),
            progress=progress,
        )
        for line in steps:
            print(line)
        event = result.event
        assert event is not None and result.ok
        print(f"\n  Result: ok={result.ok}  copied to: {result.destination_path}")
        print(f"  Anomaly alerts raised: {[a.alert_type for a in result.alerts] or 'none'}")
        print(f"  Destination file exists: {Path(result.destination_path).exists()}")

        rule("7. Audit record (metadata only - never file contents)")
        print(f"  Event ID         : {event.event_id}")
        print(f"  Sequence         : #{event.seq}")
        print(f"  Timestamp (local): {local_time(event.timestamp_utc)}   (UTC {event.timestamp_utc})")
        print(f"  Windows user     : {event.username}")
        print(f"  File name        : {event.file_name}   ({human_size(event.file_size)}, {event.file_size} bytes)")
        print(f"  Source path      : {event.source_path}")
        print(f"  Destination      : {event.destination_device}   [{event.device_id}]")
        print(f"  Copied to        : {event.destination_path}")
        print(f"  Classification   : {event.classification}   rules: {', '.join(event.classification_rules)}")
        print(f"  Reason           : {event.reason}")
        print(f"  Transfer status  : {event.transfer_status}")
        print(f"  prev_hash        : {event.prev_hash}")
        print(f"  record_hash      : {event.record_hash}")

        marker = b"SYNTHETIC TEST DATA"
        db_bytes = settings.db_path.read_bytes()
        print(f"  File content stored in DB? {'YES' if marker in db_bytes else 'NO - metadata only (verified)'}")

        rule("8. Administrator views the dashboard and verifies audit integrity")
        summary = harness.audit_agent.summary()
        print(f"  Total transfers: {summary['total']}   Successful: {summary['completed']}   Failed: {summary['failed']}")
        print(f"  Flagged events : {summary['flagged_events']}   Alerts: {summary['alerts']}")
        report = harness.audit_agent.verify_chain()
        print(f"  Verification   : {report.summary()}")
        print(f"  DB head        : seq #{report.db_head_seq}  {report.db_head_hash}")
        print(f"  Sealed anchor  : seq #{report.anchor_seq}  {report.anchor_hash}  [{report.anchor_status}]")

        rule("9. Classification examples (rule-based on file name only)")
        for name in [
            "Internal_Exam_Schedule.pdf", "Confidential_Payroll_2026.xlsx", "private.pem",
            "aadhaar_scan.jpg", "meeting_notes.txt", "holiday_photo.jpg", "archive.xyz",
        ]:
            c = harness.classification_agent.classify(name)
            print(f"  {name:<34} -> {c.level:<13} {c.rule_ids}")

        if temp_dir is not None:
            rule("10. Tamper-evidence demonstration (on this temporary demo database only)")
            conn = sqlite3.connect(str(settings.db_path))
            try:
                conn.executescript(
                    "DROP TRIGGER events_no_update; "
                    "UPDATE events SET reason = 'Edited Outside Application' WHERE seq = 1;"
                )
                conn.commit()
            finally:
                conn.close()
            tampered = harness.audit_agent.verify_chain()
            print(f"  After editing a recorded reason directly in SQLite:")
            print(f"  Verification   : {tampered.summary()}")
            for issue in tampered.issues:
                where = f"record #{issue.seq}" if issue.seq is not None else "anchor"
                print(f"    - [{issue.code}] {where}: {issue.message}")
            print("\n  Note: the hash chain is tamper-evident, not tamper-proof. Protect the data folder")
            print("  with OS permissions for stronger guarantees.")

        rule("Demo complete")
        if temp_dir is not None and not args.keep:
            print("  Temporary data directory will now be removed.")
        else:
            print(f"  Data retained in: {home}")
        return 0
    finally:
        if temp_dir is not None and not args.keep:
            shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
