"""End-to-end tests for the Agent Harness and the six-agent workflow."""

from __future__ import annotations

import unittest
from pathlib import Path

from usb_sentinel.agents import AuditAgent, FileActivityAgent
from usb_sentinel.database import Database
from usb_sentinel.fileops import DEFAULT_CHUNK_SIZE, TransferError
from usb_sentinel.harness import STAGE_ORDER, AgentHarness, TransferRequest, TransferResult
from usb_sentinel.models import DeviceInfo
from tests.support import FixedClock, make_harness, write_synthetic

SENSITIVE_NAME = "Internal_Exam_Schedule.pdf"


def files_in(directory: Path) -> list[str]:
    if not directory.exists():
        return []
    return sorted(p.name for p in directory.iterdir())


class FullWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.harness, self.settings, self.clock = make_harness(self)
        self.src_dir = self.settings.home / "synthetic"
        self.source = write_synthetic(self.src_dir, SENSITIVE_NAME, size=4096)
        self.device = self.harness.device_agent.mock_device()

    def test_demonstration_scenario_end_to_end(self):
        # 1-4: mock USB destination + synthetic Internal_Exam_Schedule.pdf
        # 5: classification, 6: reason "Academic Work", 7: copy, 8: audit, 9: anomaly
        steps: list[tuple[str, str, str]] = []
        result = self.harness.execute_transfer(
            TransferRequest(source_path=str(self.source), device=self.device, reason="Academic Work"),
            progress=lambda stage, state, detail="": steps.append((stage, state, detail)),
        )

        # 10: transfer completed and displayed via the returned record
        self.assertIsInstance(result, TransferResult)
        self.assertTrue(result.ok, result.message)
        self.assertEqual(result.stage, "completed")
        self.assertEqual(result.alerts, [])
        self.assertEqual(result.classification.level, "Confidential")
        self.assertIn("R-EXAM", result.classification.rule_ids)

        # 7: file really copied to the mock USB folder, byte-for-byte
        self.assertIsNotNone(result.destination_path)
        destination = Path(result.destination_path)
        self.assertEqual(destination.parent, self.settings.mock_usb_dir)
        self.assertEqual(destination.name, SENSITIVE_NAME)
        self.assertEqual(destination.read_bytes(), self.source.read_bytes())

        # 8: metadata recorded in the audit database
        event = result.event
        self.assertIsNotNone(event)
        self.assertEqual(event.seq, 1)
        self.assertEqual(event.username, "tester")
        self.assertEqual(event.file_name, SENSITIVE_NAME)
        self.assertEqual(event.source_path, str(self.source.resolve()))
        self.assertEqual(event.destination_device, "MOCK (Mock USB (Demo))")
        self.assertEqual(event.device_id, "MOCK-USB-0001")
        self.assertEqual(event.destination_path, str(destination))
        self.assertEqual(event.file_size, 4096)
        self.assertEqual(event.classification, "Confidential")
        self.assertEqual(event.classification_rules, ["R-EXAM"])
        self.assertEqual(event.reason, "Academic Work")
        self.assertEqual(event.transfer_status, "COMPLETED")
        self.assertIsNone(event.failure_reason)
        self.assertEqual(event.prev_hash, "0" * 64)
        self.assertEqual(len(event.record_hash), 64)
        self.assertEqual(event.timestamp_utc, "2026-03-10T10:00:00.000000Z")

        # Every stage ran, in order, and reported done.
        done_stages = [stage for stage, state, _ in steps if state == "done"]
        self.assertEqual(done_stages, list(STAGE_ORDER))
        self.assertFalse(any(state in ("failed", "skipped") for _, state, _ in steps))
        self.assertTrue(all(detail for stage, state, detail in steps if state == "done"))

        # 11: administrator verifies the audit log integrity
        report = self.harness.audit_agent.verify_chain()
        self.assertTrue(report.valid)
        self.assertEqual(report.events_checked, 1)
        self.assertEqual(report.db_head_hash, event.record_hash)

        summary = self.harness.audit_agent.summary()
        self.assertEqual(summary["total"], 1)
        self.assertEqual(summary["completed"], 1)
        self.assertEqual(summary["failed"], 0)
        self.assertEqual(summary["alerts"], 0)
        self.assertEqual(summary["flagged_events"], 0)

    def test_file_contents_are_never_stored_in_the_audit_database(self):
        marker = b"SYNTHETIC-CONTENT-MARKER-3d9f1a-DO-NOT-LOG"
        source = write_synthetic(self.src_dir, "Confidential_payroll_notes.txt", size=8192, fill=marker + b"X" * 80)
        result = self.harness.execute_transfer(
            TransferRequest(source_path=str(source), device=self.device, reason="Official Work")
        )
        self.assertTrue(result.ok)
        db_bytes = self.settings.db_path.read_bytes()
        self.assertNotIn(marker, db_bytes)
        self.assertNotIn(b"SYNTHETIC-CONTENT-MARKER", db_bytes)
        anchor_text = self.settings.anchor_path.read_text(encoding="utf-8")
        self.assertNotIn("SYNTHETIC-CONTENT-MARKER", anchor_text)
        # Only metadata is present in the record.
        event = result.event
        self.assertEqual(event.file_name, "Confidential_payroll_notes.txt")
        self.assertEqual(event.file_size, 8192)
        self.assertEqual(event.classification, "Confidential")
        for field_name in ("content", "data", "bytes", "file_content"):
            self.assertFalse(hasattr(event, field_name))

    def test_database_columns_contain_no_content_blob(self):
        import sqlite3

        conn = sqlite3.connect(str(self.settings.db_path))
        try:
            columns = [row[1] for row in conn.execute("PRAGMA table_info(events)").fetchall()]
        finally:
            conn.close()
        for expected in (
            "event_id", "timestamp_utc", "username", "file_name", "source_path",
            "destination_device", "device_id", "destination_path", "file_size",
            "classification", "reason", "transfer_status", "prev_hash", "record_hash",
        ):
            self.assertIn(expected, columns)
        for forbidden in ("content", "data", "blob", "file_content", "file_bytes"):
            self.assertNotIn(forbidden, columns)


class RejectionTests(unittest.TestCase):
    def setUp(self):
        self.harness, self.settings, self.clock = make_harness(self)
        self.src_dir = self.settings.home / "synthetic"
        self.source = write_synthetic(self.src_dir, SENSITIVE_NAME, size=2048)
        self.device = self.harness.device_agent.mock_device()

    def assertNothingHappened(self):
        self.assertEqual(self.harness.audit_agent.event_count(), 0)
        self.assertEqual(files_in(self.settings.mock_usb_dir), [])

    def test_missing_reason_is_rejected_before_transfer(self):
        steps = []
        result = self.harness.execute_transfer(
            TransferRequest(source_path=str(self.source), device=self.device, reason=None),
            progress=lambda stage, state, detail="": steps.append((stage, state)),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.stage, "reason")
        self.assertIn("required", result.message.lower())
        self.assertIsNone(result.event)
        self.assertIsNone(result.destination_path)
        self.assertEqual(result.classification.level, "Confidential")
        self.assertIn(("reason", "failed"), steps)
        self.assertNotIn(("transfer", "running"), steps)
        self.assertNotIn(("audit", "running"), steps)
        self.assertNothingHappened()

    def test_blank_reason_is_rejected(self):
        for blank in ("", "   ", "\t"):
            result = self.harness.execute_transfer(
                TransferRequest(source_path=str(self.source), device=self.device, reason=blank)
            )
            self.assertFalse(result.ok)
            self.assertEqual(result.stage, "reason")
        self.assertNothingHappened()

    def test_non_predefined_reason_is_rejected(self):
        result = self.harness.execute_transfer(
            TransferRequest(source_path=str(self.source), device=self.device, reason="Because I want to")
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.stage, "reason")
        self.assertIn("predefined", result.message.lower())
        self.assertNothingHappened()

    def test_reason_matching_is_case_insensitive_and_canonicalised(self):
        result = self.harness.execute_transfer(
            TransferRequest(source_path=str(self.source), device=self.device, reason="  academic work  ")
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.event.reason, "Academic Work")

    def test_after_rejection_a_valid_attempt_succeeds_as_first_event(self):
        rejected = self.harness.execute_transfer(
            TransferRequest(source_path=str(self.source), device=self.device, reason="")
        )
        self.assertFalse(rejected.ok)
        accepted = self.harness.execute_transfer(
            TransferRequest(source_path=str(self.source), device=self.device, reason="Academic Work")
        )
        self.assertTrue(accepted.ok)
        self.assertEqual(accepted.event.seq, 1)
        self.assertEqual(self.harness.audit_agent.event_count(), 1)

    def test_missing_source_file_is_rejected(self):
        result = self.harness.execute_transfer(
            TransferRequest(source_path=str(self.src_dir / "does_not_exist.pdf"), device=self.device, reason="Academic Work")
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.stage, "file")
        self.assertIsNone(result.event)
        self.assertNothingHappened()

    def test_directory_as_source_is_rejected(self):
        result = self.harness.execute_transfer(
            TransferRequest(source_path=str(self.src_dir), device=self.device, reason="Academic Work")
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.stage, "file")
        self.assertNothingHappened()

    def test_no_device_is_rejected(self):
        result = self.harness.execute_transfer(
            TransferRequest(source_path=str(self.source), device=None, reason="Academic Work")
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.stage, "device")
        self.assertNothingHappened()

    def test_unavailable_device_is_rejected(self):
        ghost = DeviceInfo(
            device_id="VOL-DEADBEEF",
            label="Removed Drive",
            drive_letter="Z:",
            path="Z:\\",
            filesystem="FAT32",
            total_bytes=0,
            free_bytes=0,
            is_mock=False,
        )
        result = self.harness.execute_transfer(
            TransferRequest(source_path=str(self.source), device=ghost, reason="Academic Work")
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.stage, "device")
        self.assertIn("not available", result.message)
        self.assertNothingHappened()


class FailingTransferFileAgent(FileActivityAgent):
    """Test double: inspection works, but the controlled copy fails."""

    def transfer(self, source_path, destination_dir, chunk_size=DEFAULT_CHUNK_SIZE):
        raise TransferError("Simulated USB removal during copy")


class BrokenAuditAgent(AuditAgent):
    def record(self, **kwargs):
        raise RuntimeError("simulated audit storage failure")


class FailurePathTests(unittest.TestCase):
    def test_failed_copy_is_audited_and_not_evaluated_for_anomalies(self):
        settings = make_harness(self)[1]
        clock = FixedClock()
        harness = AgentHarness(
            settings, username="tester", clock=clock, file_agent=FailingTransferFileAgent()
        )
        source = write_synthetic(settings.home / "synthetic", SENSITIVE_NAME, size=2048)
        device = harness.device_agent.mock_device()
        steps = []
        result = harness.execute_transfer(
            TransferRequest(source_path=str(source), device=device, reason="Academic Work"),
            progress=lambda stage, state, detail="": steps.append((stage, state)),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.stage, "transfer")
        self.assertIn("Simulated USB removal", result.message)
        self.assertEqual(result.alerts, [])
        self.assertIsNone(result.destination_path)
        event = result.event
        self.assertIsNotNone(event)
        self.assertEqual(event.transfer_status, "FAILED")
        self.assertEqual(event.failure_reason, "Simulated USB removal during copy")
        self.assertEqual(event.destination_path, "")
        self.assertEqual(event.reason, "Academic Work")
        self.assertEqual(event.classification, "Confidential")
        self.assertIn(("transfer", "failed"), steps)
        self.assertIn(("audit", "done"), steps)
        self.assertIn(("anomaly", "skipped"), steps)
        self.assertEqual(files_in(settings.mock_usb_dir), [])
        report = harness.audit_agent.verify_chain()
        self.assertTrue(report.valid)
        self.assertEqual(report.events_checked, 1)
        summary = harness.audit_agent.summary()
        self.assertEqual(summary["failed"], 1)
        self.assertEqual(summary["completed"], 0)

    def test_audit_failure_is_reported_truthfully(self):
        settings = make_harness(self)[1]
        clock = FixedClock()
        harness = AgentHarness(
            settings,
            username="tester",
            clock=clock,
            audit_agent=BrokenAuditAgent(Database(settings.db_path), settings.anchor_path, clock=clock),
        )
        source = write_synthetic(settings.home / "synthetic", SENSITIVE_NAME, size=1024)
        device = harness.device_agent.mock_device()
        result = harness.execute_transfer(
            TransferRequest(source_path=str(source), device=device, reason="Academic Work")
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.stage, "audit")
        self.assertIn("Audit recording failed", result.message)
        self.assertIn("simulated audit storage failure", result.message)
        # The file was already copied before the audit failure; say so honestly.
        self.assertEqual(files_in(settings.mock_usb_dir), [SENSITIVE_NAME])
        self.assertEqual(harness.audit_agent.event_count(), 0)


class AnomalyIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.harness, self.settings, self.clock = make_harness(
            self,
            large_transfer_bytes=1024,
            repeat_threshold=2,
            repeat_window_minutes=10,
            burst_threshold=50,
            burst_window_minutes=5,
        )
        self.source = write_synthetic(self.settings.home / "synthetic", SENSITIVE_NAME, size=4096)
        self.device = self.harness.device_agent.mock_device()

    def test_alerts_are_raised_but_never_block_the_transfer(self):
        first = self.harness.execute_transfer(
            TransferRequest(source_path=str(self.source), device=self.device, reason="Academic Work")
        )
        self.assertTrue(first.ok)
        self.assertEqual([a.alert_type for a in first.alerts], ["LARGE_TRANSFER"])
        self.assertEqual(files_in(self.settings.mock_usb_dir), [SENSITIVE_NAME])

        self.clock.advance(minutes=1)
        second = self.harness.execute_transfer(
            TransferRequest(source_path=str(self.source), device=self.device, reason="Official Work")
        )
        self.assertTrue(second.ok)
        self.assertEqual(
            sorted(a.alert_type for a in second.alerts),
            ["LARGE_TRANSFER", "REPEATED_TRANSFER"],
        )
        # Non-blocking: both copies exist under unique names.
        self.assertEqual(
            files_in(self.settings.mock_usb_dir),
            ["Internal_Exam_Schedule (1).pdf", SENSITIVE_NAME],
        )
        self.assertTrue(self.harness.audit_agent.verify_chain().valid)

        summary = self.harness.audit_agent.summary()
        self.assertEqual(summary["total"], 2)
        self.assertEqual(summary["completed"], 2)
        self.assertEqual(summary["flagged_events"], 2)
        self.assertEqual(summary["alerts"], 3)
        listed = self.harness.anomaly_agent.list_alerts()
        self.assertEqual(len(listed), 3)
        self.assertEqual({a.event_id for a in listed}, {first.event.event_id, second.event.event_id})
        self.assertTrue(all(a.file_name == SENSITIVE_NAME for a in listed))
        self.assertTrue(all(a.username == "tester" for a in listed))

    def test_repeated_transfers_keep_unique_files_and_single_valid_chain(self):
        results = []
        for index in range(3):
            if index:
                self.clock.advance(minutes=1)
            results.append(
                self.harness.execute_transfer(
                    TransferRequest(source_path=str(self.source), device=self.device, reason="Academic Work")
                )
            )
        self.assertTrue(all(r.ok for r in results))
        self.assertEqual([r.event.seq for r in results], [1, 2, 3])
        self.assertEqual(len(results[-1].alerts), 2)
        report = self.harness.audit_agent.verify_chain()
        self.assertTrue(report.valid)
        self.assertEqual(report.events_checked, 3)
        for previous, current in zip(results, results[1:]):
            self.assertEqual(current.event.prev_hash, previous.event.record_hash)

    def test_six_agents_and_workflow_steps_are_described(self):
        agents = self.harness.agents()
        self.assertEqual(len(agents), 6)
        self.assertEqual(
            [a.name for a in agents],
            [
                "Device Monitor Agent",
                "File Activity Agent",
                "Classification Agent",
                "Reason Capture Agent",
                "Audit Agent",
                "Anomaly Detection Agent",
            ],
        )
        self.assertEqual(
            [stage for stage, _ in self.harness.workflow_steps()],
            list(STAGE_ORDER),
        )


if __name__ == "__main__":
    unittest.main()
