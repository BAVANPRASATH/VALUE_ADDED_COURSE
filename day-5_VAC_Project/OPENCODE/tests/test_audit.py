"""Agent 5 - Audit Agent tests: append-only storage, hash chain, tamper evidence."""

from __future__ import annotations

import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path

from usb_sentinel.agents import AuditAgent
from usb_sentinel.database import Database
from usb_sentinel.models import compute_event_hash
from usb_sentinel.utils import GENESIS_HASH, format_utc
from tests.support import FixedClock, make_settings


class AuditTestBase(unittest.TestCase):
    def setUp(self):
        self.settings = make_settings(self)
        self.db = Database(self.settings.db_path)
        self.db.initialize()
        self.clock = FixedClock()
        self.agent = AuditAgent(self.db, self.settings.anchor_path, clock=self.clock)

    def record(self, **overrides):
        values = dict(
            timestamp_utc=format_utc(self.clock()),
            username="alice",
            file_name="notes.txt",
            source_path=r"C:\synthetic\notes.txt",
            destination_device="MOCK (Mock USB (Demo))",
            device_id="MOCK-USB-0001",
            destination_path=r"C:\data\mock_usb\notes.txt",
            file_size=1234,
            classification="Internal",
            classification_rules=["R-INTERNAL"],
            reason="Academic Work",
            transfer_status="COMPLETED",
            failure_reason=None,
        )
        values.update(overrides)
        return self.agent.record(**values)

    def tamper(self, sql: str) -> None:
        """Simulate an out-of-band attacker with raw access to the SQLite file."""
        conn = sqlite3.connect(str(self.settings.db_path))
        try:
            conn.executescript(sql)
            conn.commit()
        finally:
            conn.close()


class AuditAppendTests(AuditTestBase):
    def test_empty_log_verifies_and_has_genesis_anchor(self):
        report = self.agent.verify_chain()
        self.assertTrue(report.valid)
        self.assertEqual(report.events_checked, 0)
        self.assertEqual(report.anchor_status, "ok")
        self.assertEqual(report.anchor_seq, 0)
        self.assertEqual(report.anchor_hash, GENESIS_HASH)
        anchor = json.loads(self.settings.anchor_path.read_text(encoding="utf-8"))
        self.assertEqual(anchor["head_hash"], GENESIS_HASH)

    def test_first_record_uses_genesis_hash(self):
        event = self.record()
        self.assertEqual(event.seq, 1)
        self.assertEqual(event.prev_hash, GENESIS_HASH)
        self.assertRegex(event.record_hash, r"^[0-9a-f]{64}$")
        self.assertEqual(event.record_hash, compute_event_hash(event))
        self.assertNotEqual(event.record_hash, GENESIS_HASH)

    def test_chain_links_prev_hash_to_previous_record_hash(self):
        events = [self.record(file_name=f"file{i}.txt") for i in range(1, 6)]
        self.assertEqual([e.seq for e in events], [1, 2, 3, 4, 5])
        self.assertEqual(events[0].prev_hash, GENESIS_HASH)
        for previous, current in zip(events, events[1:]):
            self.assertEqual(current.prev_hash, previous.record_hash)
        report = self.agent.verify_chain()
        self.assertTrue(report.valid)
        self.assertEqual(report.events_checked, 5)
        self.assertEqual(report.db_head_hash, events[-1].record_hash)
        self.assertEqual(report.anchor_hash, events[-1].record_hash)
        self.assertEqual(report.anchor_seq, 5)
        self.assertTrue(all(r.ok for r in report.records))

    def test_anchor_is_rewritten_on_each_append(self):
        first = self.record()
        anchor = json.loads(self.settings.anchor_path.read_text(encoding="utf-8"))
        self.assertEqual(anchor["seq"], 1)
        self.assertEqual(anchor["count"], 1)
        self.assertEqual(anchor["head_hash"], first.record_hash)
        second = self.record()
        anchor = json.loads(self.settings.anchor_path.read_text(encoding="utf-8"))
        self.assertEqual(anchor["seq"], 2)
        self.assertEqual(anchor["head_hash"], second.record_hash)

    def test_failed_transfer_is_recorded_with_failure_reason(self):
        event = self.record(transfer_status="FAILED", failure_reason="Device removed", destination_path="")
        self.assertEqual(event.transfer_status, "FAILED")
        self.assertEqual(event.failure_reason, "Device removed")
        reloaded = self.agent.get_event(event.event_id)
        self.assertEqual(reloaded.failure_reason, "Device removed")
        self.assertTrue(self.agent.verify_chain().valid)

    def test_reopening_database_continues_chain(self):
        events = [self.record() for _ in range(3)]
        db2 = Database(self.settings.db_path)
        agent2 = AuditAgent(db2, self.settings.anchor_path, clock=self.clock)
        fourth = agent2.record(
            timestamp_utc=format_utc(self.clock()),
            username="alice",
            file_name="notes.txt",
            source_path=r"C:\synthetic\notes.txt",
            destination_device="MOCK (Mock USB (Demo))",
            device_id="MOCK-USB-0001",
            destination_path=r"C:\data\mock_usb\notes (1).txt",
            file_size=1234,
            classification="Internal",
            classification_rules=["R-INTERNAL"],
            reason="Official Work",
            transfer_status="COMPLETED",
            failure_reason=None,
        )
        self.assertEqual(fourth.seq, 4)
        self.assertEqual(fourth.prev_hash, events[-1].record_hash)
        self.assertTrue(agent2.verify_chain().valid)

    def test_audit_agent_exposes_no_edit_or_delete_workflow(self):
        for forbidden in ("update", "delete", "edit", "remove", "update_event", "delete_event", "rewrite"):
            self.assertFalse(hasattr(self.agent, forbidden), forbidden)

    def test_list_events_returns_newest_first(self):
        self.record(file_name="a.txt")
        self.record(file_name="b.txt")
        self.record(file_name="c.txt")
        listed = self.agent.list_events()
        self.assertEqual([e.file_name for e in listed], ["c.txt", "b.txt", "a.txt"])
        self.assertEqual(len(self.agent.list_events(limit=2)), 2)

    def test_summary_counts(self):
        self.record()
        self.record(transfer_status="FAILED", failure_reason="boom")
        self.record()
        summary = self.agent.summary()
        self.assertEqual(summary["total"], 3)
        self.assertEqual(summary["completed"], 2)
        self.assertEqual(summary["failed"], 1)
        self.assertEqual(summary["last_seq"], 3)
        self.assertEqual(summary["alerts"], 0)
        self.assertEqual(summary["flagged_events"], 0)


class AppendOnlyDatabaseTests(AuditTestBase):
    def test_direct_update_is_rejected_by_trigger(self):
        self.record()
        with closing(self.db.connect()) as conn:
            with self.assertRaises(sqlite3.DatabaseError):
                conn.execute("UPDATE events SET reason = 'Hacked' WHERE seq = 1")
        self.assertTrue(self.agent.verify_chain().valid)

    def test_direct_delete_is_rejected_by_trigger(self):
        self.record()
        self.record()
        with closing(self.db.connect()) as conn:
            with self.assertRaises(sqlite3.DatabaseError):
                conn.execute("DELETE FROM events WHERE seq = 1")
        self.assertEqual(self.agent.event_count(), 2)
        self.assertTrue(self.agent.verify_chain().valid)


class TamperDetectionTests(AuditTestBase):
    def setUp(self):
        super().setUp()
        self.events = [self.record(file_name=f"doc{i}.pdf", file_size=1000 + i) for i in range(1, 4)]

    def codes(self, report):
        return [issue.code for issue in report.issues]

    def test_modified_reason_is_detected(self):
        self.tamper(
            "DROP TRIGGER events_no_update; "
            "UPDATE events SET reason = 'Personal Use' WHERE seq = 2;"
        )
        report = self.agent.verify_chain()
        self.assertFalse(report.valid)
        self.assertIn("MODIFIED_RECORD", self.codes(report))
        # seq 2 content no longer matches its stored hash.
        by_seq = {r.seq: r for r in report.records}
        self.assertFalse(by_seq[2].ok)
        self.assertIn("MODIFIED_RECORD", by_seq[2].codes)
        self.assertTrue(by_seq[1].ok)
        # The stored hash itself was untouched, so the following link still matches.
        self.assertTrue(by_seq[3].ok)

    def test_modified_file_size_in_last_record_is_detected(self):
        self.tamper(
            "DROP TRIGGER events_no_update; "
            "UPDATE events SET file_size = 999999 WHERE seq = 3;"
        )
        report = self.agent.verify_chain()
        self.assertFalse(report.valid)
        self.assertEqual(self.codes(report), ["MODIFIED_RECORD"])
        self.assertFalse(report.records[-1].ok)

    def test_forged_reason_without_rehash_is_detected(self):
        self.tamper(
            "DROP TRIGGER events_no_update; "
            "UPDATE events SET username = 'mallory' WHERE seq = 1;"
        )
        report = self.agent.verify_chain()
        self.assertFalse(report.valid)
        self.assertEqual(self.codes(report), ["MODIFIED_RECORD"])

    def test_rewritten_hash_breaks_the_next_link(self):
        self.tamper(
            "DROP TRIGGER events_no_update; "
            "UPDATE events SET record_hash = '" + "a" * 64 + "' WHERE seq = 2;"
        )
        report = self.agent.verify_chain()
        self.assertFalse(report.valid)
        by_seq = {r.seq: r for r in report.records}
        self.assertIn("MODIFIED_RECORD", by_seq[2].codes)
        self.assertIn("BROKEN_LINK", by_seq[3].codes)
        self.assertTrue(by_seq[1].ok)

    def test_tail_truncation_is_detected_by_sealed_anchor(self):
        self.tamper("DROP TRIGGER events_no_delete; DELETE FROM events WHERE seq = 3;")
        report = self.agent.verify_chain()
        self.assertFalse(report.valid)
        self.assertIn("ANCHOR_MISMATCH", self.codes(report))
        self.assertEqual(report.events_checked, 2)
        self.assertEqual(report.db_head_seq, 2)
        self.assertEqual(report.anchor_seq, 3)
        # The remaining two rows are still internally consistent.
        self.assertTrue(all(r.ok for r in report.records))

    def test_deleting_all_records_is_detected(self):
        self.tamper("DROP TRIGGER events_no_delete; DELETE FROM events;")
        report = self.agent.verify_chain()
        self.assertFalse(report.valid)
        self.assertIn("ANCHOR_MISMATCH", self.codes(report))
        self.assertEqual(report.events_checked, 0)

    def test_middle_record_deletion_is_detected(self):
        self.tamper("DROP TRIGGER events_no_delete; DELETE FROM events WHERE seq = 2;")
        report = self.agent.verify_chain()
        self.assertFalse(report.valid)
        codes = self.codes(report)
        self.assertIn("SEQUENCE_GAP", codes)
        self.assertIn("BROKEN_LINK", codes)
        self.assertIn("ANCHOR_MISMATCH", codes)

    def test_modified_anchor_hash_is_detected(self):
        anchor = json.loads(self.settings.anchor_path.read_text(encoding="utf-8"))
        anchor["head_hash"] = "f" * 64
        self.settings.anchor_path.write_text(json.dumps(anchor), encoding="utf-8")
        report = self.agent.verify_chain()
        self.assertFalse(report.valid)
        self.assertEqual(self.codes(report), ["ANCHOR_MISMATCH"])
        self.assertTrue(all(r.ok for r in report.records))

    def test_modified_anchor_sequence_is_detected(self):
        anchor = json.loads(self.settings.anchor_path.read_text(encoding="utf-8"))
        anchor["seq"] = 2
        anchor["count"] = 2
        self.settings.anchor_path.write_text(json.dumps(anchor), encoding="utf-8")
        report = self.agent.verify_chain()
        self.assertFalse(report.valid)
        self.assertIn("ANCHOR_MISMATCH", self.codes(report))

    def test_corrupt_anchor_is_detected(self):
        self.settings.anchor_path.write_text("{this is not json", encoding="utf-8")
        report = self.agent.verify_chain()
        self.assertFalse(report.valid)
        self.assertEqual(report.anchor_status, "corrupt")
        self.assertEqual(self.codes(report), ["ANCHOR_MISMATCH"])

    def test_missing_anchor_with_existing_records_is_detected(self):
        self.settings.anchor_path.unlink()
        report = self.agent.verify_chain()
        self.assertFalse(report.valid)
        self.assertEqual(report.anchor_status, "missing")
        self.assertEqual(self.codes(report), ["ANCHOR_MISMATCH"])

    def test_report_summary_text(self):
        self.assertIn("VALID", self.agent.verify_chain().summary())
        self.tamper("DROP TRIGGER events_no_delete; DELETE FROM events WHERE seq = 3;")
        summary = self.agent.verify_chain().summary()
        self.assertIn("INVALID", summary)
        self.assertIn("1 integrity issue", summary)


class AnchorReplaceRetryTests(unittest.TestCase):
    """Transient Windows sharing violations while replacing the anchor file."""

    def test_transient_permission_errors_are_retried(self):
        from unittest import mock

        calls = {"n": 0}

        def flaky_replace(_src, _dst):
            calls["n"] += 1
            if calls["n"] < 3:
                raise PermissionError(13, "Access is denied (simulated scanner lock)")
            return None

        with mock.patch("usb_sentinel.agents.audit.os.replace", side_effect=flaky_replace), \
             mock.patch("usb_sentinel.agents.audit.time.sleep") as sleep:
            AuditAgent._replace_file(Path("a.tmp"), Path("a.json"))
        self.assertEqual(calls["n"], 3)
        self.assertEqual(sleep.call_count, 2)

    def test_persistent_permission_error_is_raised(self):
        from unittest import mock

        with mock.patch(
            "usb_sentinel.agents.audit.os.replace",
            side_effect=PermissionError(13, "Access is denied"),
        ) as replace, mock.patch("usb_sentinel.agents.audit.time.sleep"):
            with self.assertRaises(PermissionError):
                AuditAgent._replace_file(Path("a.tmp"), Path("a.json"), attempts=4)
        self.assertEqual(replace.call_count, 4)


if __name__ == "__main__":
    unittest.main()
