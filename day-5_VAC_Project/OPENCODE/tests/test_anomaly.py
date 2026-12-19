"""Agent 6 - Anomaly Detection tests."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from usb_sentinel.agents import AnomalyDetectionAgent, AuditAgent
from usb_sentinel.database import Database
from usb_sentinel.utils import format_utc, human_size
from tests.support import FixedClock, make_settings


class AnomalyTestBase(unittest.TestCase):
    def setUp(self):
        self.settings = make_settings(
            self,
            off_hours_enabled=False,
            large_transfer_bytes=100 * 1024 * 1024,
            repeat_threshold=3,
            repeat_window_minutes=10,
            burst_threshold=5,
            burst_window_minutes=5,
        )
        self.db = Database(self.settings.db_path)
        self.db.initialize()
        self.clock = FixedClock()
        self.audit = AuditAgent(self.db, self.settings.anchor_path, clock=self.clock)
        self.anomaly = AnomalyDetectionAgent(self.db, self.settings, clock=self.clock)
        self._n = 0

    def add_event(self, *, file_name="doc.pdf", size=1024, classification="Internal",
                  status="COMPLETED", user="alice", advance=None, timestamp=None) -> "object":
        if advance:
            self.clock.advance(**advance)
        self._n += 1
        ts = timestamp or format_utc(self.clock())
        return self.audit.record(
            timestamp_utc=ts,
            username=user,
            file_name=file_name,
            source_path=rf"C:\synthetic\{file_name}",
            destination_device="MOCK (Mock USB (Demo))",
            device_id="MOCK-USB-0001",
            destination_path=rf"C:\data\mock_usb\{file_name}",
            file_size=size,
            classification=classification,
            classification_rules=["R-TEST"],
            reason="Academic Work",
            transfer_status=status,
            failure_reason="Simulated failure" if status == "FAILED" else None,
        )

    def types(self, alerts):
        return [a.alert_type for a in alerts]


class LargeTransferTests(AnomalyTestBase):
    def test_transfer_at_threshold_is_flagged(self):
        event = self.add_event(file_name="huge.zip", size=100 * 1024 * 1024, classification="Confidential")
        alerts = self.anomaly.evaluate(event)
        self.assertEqual(self.types(alerts), ["LARGE_TRANSFER"])
        self.assertEqual(alerts[0].severity, "MEDIUM")
        self.assertEqual(alerts[0].event_id, event.event_id)
        self.assertIn("Large transfer", alerts[0].message)
        self.assertEqual(alerts[0].details["file_size"], 100 * 1024 * 1024)
        self.assertEqual(alerts[0].details["threshold_bytes"], 100 * 1024 * 1024)

    def test_transfer_below_threshold_is_not_flagged(self):
        event = self.add_event(file_name="medium.zip", size=100 * 1024 * 1024 - 1, classification="Confidential")
        self.assertEqual(self.anomaly.evaluate(event), [])

    def test_large_threshold_is_configurable(self):
        self.settings.anomaly.large_transfer_bytes = 2048
        event = self.add_event(file_name="small.pdf", size=2048)
        alerts = self.anomaly.evaluate(event)
        self.assertEqual(self.types(alerts), ["LARGE_TRANSFER"])
        self.assertIn(human_size(2048), alerts[0].message)


class RepeatedTransferTests(AnomalyTestBase):
    def test_third_transfer_of_same_file_by_same_user_is_flagged(self):
        first = self.anomaly.evaluate(self.add_event(file_name="exam.pdf"))
        second = self.anomaly.evaluate(self.add_event(file_name="exam.pdf", advance={"minutes": 1}))
        third_event = self.add_event(file_name="exam.pdf", advance={"minutes": 1})
        third = self.anomaly.evaluate(third_event)
        self.assertEqual(first, [])
        self.assertEqual(second, [])
        self.assertEqual(self.types(third), ["REPEATED_TRANSFER"])
        self.assertEqual(third[0].severity, "HIGH")
        self.assertEqual(third[0].details["count"], 3)
        self.assertEqual(third[0].details["threshold"], 3)
        self.assertEqual(third[0].details["window_minutes"], 10)
        self.assertIn("3 time(s)", third[0].message)

    def test_different_files_are_not_counted_together(self):
        for index in range(4):
            event = self.add_event(file_name=f"file{index}.pdf", advance={"minutes": 1})
            self.assertEqual(self.anomaly.evaluate(event), [])

    def test_different_users_are_not_counted_together(self):
        self.add_event(file_name="exam.pdf", user="alice")
        self.add_event(file_name="exam.pdf", user="alice", advance={"minutes": 1})
        bob_event = self.add_event(file_name="exam.pdf", user="bob", advance={"minutes": 1})
        self.assertEqual(self.anomaly.evaluate(bob_event), [])

    def test_transfers_outside_window_are_not_counted(self):
        self.anomaly.evaluate(self.add_event(file_name="exam.pdf"))
        self.anomaly.evaluate(self.add_event(file_name="exam.pdf", advance={"minutes": 6}))
        third = self.add_event(file_name="exam.pdf", advance={"minutes": 6})
        # Window is 10 minutes: only this event and the one 6 minutes ago count.
        self.assertEqual(self.anomaly.evaluate(third), [])

    def test_repeat_threshold_is_configurable(self):
        self.settings.anomaly.repeat_threshold = 2
        self.anomaly.evaluate(self.add_event(file_name="exam.pdf"))
        second = self.add_event(file_name="exam.pdf", advance={"minutes": 1})
        self.assertEqual(self.types(self.anomaly.evaluate(second)), ["REPEATED_TRANSFER"])


class BurstTests(AnomalyTestBase):
    def test_fifth_transfer_in_window_is_flagged_as_burst(self):
        for index in range(4):
            event = self.add_event(file_name=f"f{index}.txt", advance={"minutes": 1})
            self.assertEqual(self.anomaly.evaluate(event), [], f"unexpected alert on transfer {index + 1}")
        fifth_event = self.add_event(file_name="f4.txt", advance={"minutes": 1})
        alerts = self.anomaly.evaluate(fifth_event)
        self.assertEqual(self.types(alerts), ["RAPID_BURST"])
        self.assertEqual(alerts[0].severity, "HIGH")
        self.assertEqual(alerts[0].details["count"], 5)
        self.assertIn("Unusual transfer volume", alerts[0].message)

    def test_burst_does_not_count_other_users(self):
        for index in range(4):
            event = self.add_event(file_name=f"f{index}.txt", user=f"other{index}", advance={"minutes": 1})
            self.assertEqual(self.anomaly.evaluate(event), [])

    def test_burst_threshold_is_configurable(self):
        self.settings.anomaly.burst_threshold = 2
        self.anomaly.evaluate(self.add_event(file_name="a.txt"))
        second = self.add_event(file_name="b.txt", advance={"minutes": 1})
        self.assertEqual(self.types(self.anomaly.evaluate(second)), ["RAPID_BURST"])


class CombinedAndOffHoursTests(AnomalyTestBase):
    def test_one_event_can_raise_multiple_alerts(self):
        self.settings.anomaly.repeat_threshold = 2
        self.settings.anomaly.burst_threshold = 2
        self.settings.anomaly.large_transfer_bytes = 5000
        self.anomaly.evaluate(self.add_event(file_name="dump.bin", size=10000))
        second = self.add_event(file_name="dump.bin", size=10000, advance={"minutes": 1})
        alerts = self.anomaly.evaluate(second)
        self.assertEqual(
            sorted(self.types(alerts)),
            ["LARGE_TRANSFER", "RAPID_BURST", "REPEATED_TRANSFER"],
        )

    def test_failed_transfer_is_not_evaluated(self):
        event = self.add_event(file_name="huge.zip", size=500 * 1024 * 1024, status="FAILED")
        self.assertEqual(self.anomaly.evaluate(event), [])
        self.assertEqual(self.anomaly.summary()["total"], 0)

    def _local_moment(self, hour: int, minute: int = 0) -> datetime:
        """Return a UTC instant whose *machine-local* wall-clock time is hour:minute."""
        local_aware = datetime(2026, 3, 10, hour, minute).astimezone()
        return local_aware.astimezone(timezone.utc)

    def test_confidential_transfer_at_night_is_flagged(self):
        self.settings.anomaly.off_hours_enabled = True
        moment = self._local_moment(23, 30)
        self.clock.moment = moment
        event = self.add_event(file_name="exam.pdf", classification="Confidential", timestamp=format_utc(moment))
        alerts = self.anomaly.evaluate(event, now=moment)
        self.assertEqual(self.types(alerts), ["OFF_HOURS_SENSITIVE"])
        self.assertEqual(alerts[0].severity, "LOW")
        self.assertIn("outside working hours", alerts[0].message)
        self.assertEqual(alerts[0].details["hour_local"], 23)

    def test_restricted_transfer_early_morning_is_flagged(self):
        self.settings.anomaly.off_hours_enabled = True
        moment = self._local_moment(3, 15)
        self.clock.moment = moment
        event = self.add_event(file_name="keys.pdf", classification="Restricted", timestamp=format_utc(moment))
        self.assertEqual(self.types(self.anomaly.evaluate(event, now=moment)), ["OFF_HOURS_SENSITIVE"])

    def test_in_hours_confidential_transfer_is_not_flagged(self):
        self.settings.anomaly.off_hours_enabled = True
        moment = self._local_moment(10, 0)
        self.clock.moment = moment
        event = self.add_event(file_name="exam.pdf", classification="Confidential", timestamp=format_utc(moment))
        self.assertEqual(self.anomaly.evaluate(event, now=moment), [])

    def test_public_transfer_at_night_is_not_flagged(self):
        self.settings.anomaly.off_hours_enabled = True
        moment = self._local_moment(23, 30)
        self.clock.moment = moment
        event = self.add_event(file_name="holiday.jpg", classification="Public", timestamp=format_utc(moment))
        self.assertEqual(self.anomaly.evaluate(event, now=moment), [])

    def test_off_hours_detection_can_be_disabled(self):
        self.settings.anomaly.off_hours_enabled = False
        moment = self._local_moment(23, 30)
        self.clock.moment = moment
        event = self.add_event(file_name="exam.pdf", classification="Restricted", timestamp=format_utc(moment))
        self.assertEqual(self.anomaly.evaluate(event, now=moment), [])

    def test_off_hours_levels_are_configurable(self):
        self.settings.anomaly.off_hours_enabled = True
        self.settings.anomaly.off_hours_levels = ["Restricted"]
        moment = self._local_moment(23, 30)
        self.clock.moment = moment
        confidential = self.add_event(file_name="exam.pdf", classification="Confidential", timestamp=format_utc(moment))
        self.assertEqual(self.anomaly.evaluate(confidential, now=moment), [])
        restricted = self.add_event(file_name="keys.pdf", classification="Restricted", timestamp=format_utc(moment))
        self.assertEqual(self.types(self.anomaly.evaluate(restricted, now=moment)), ["OFF_HOURS_SENSITIVE"])


class AlertPersistenceTests(AnomalyTestBase):
    def test_alerts_are_persisted_and_joined_with_event_metadata(self):
        event = self.add_event(file_name="huge.zip", size=200 * 1024 * 1024, classification="Confidential", user="bob")
        created = self.anomaly.evaluate(event)
        self.assertEqual(len(created), 1)
        listed = self.anomaly.list_alerts()
        self.assertEqual(len(listed), 1)
        alert = listed[0]
        self.assertEqual(alert.alert_id, created[0].alert_id)
        self.assertEqual(alert.event_id, event.event_id)
        self.assertEqual(alert.file_name, "huge.zip")
        self.assertEqual(alert.username, "bob")
        self.assertEqual(alert.alert_type, "LARGE_TRANSFER")
        self.assertEqual(alert.details["threshold_bytes"], 100 * 1024 * 1024)

    def test_reevaluating_same_event_does_not_duplicate_alerts(self):
        event = self.add_event(file_name="huge.zip", size=200 * 1024 * 1024)
        first = self.anomaly.evaluate(event)
        second = self.anomaly.evaluate(event)
        self.assertEqual(len(first), 1)
        self.assertEqual(second, [])
        self.assertEqual(self.anomaly.summary()["total"], 1)

    def test_alerts_for_event(self):
        event = self.add_event(file_name="huge.zip", size=200 * 1024 * 1024)
        self.anomaly.evaluate(event)
        linked = self.anomaly.alerts_for_event(event.event_id)
        self.assertEqual([a.alert_type for a in linked], ["LARGE_TRANSFER"])

    def test_anomaly_summary(self):
        self.settings.anomaly.repeat_threshold = 2
        self.settings.anomaly.large_transfer_bytes = 5000
        self.settings.anomaly.burst_threshold = 10
        ev1 = self.add_event(file_name="big.bin", size=10000)
        ev2 = self.add_event(file_name="big.bin", size=10000, advance={"minutes": 1})
        self.anomaly.evaluate(ev1)
        self.anomaly.evaluate(ev2)
        summary = self.anomaly.summary()
        self.assertEqual(summary["total"], 3)  # first: large; second: large + repeated
        self.assertEqual(summary["medium"], 2)
        self.assertEqual(summary["high"], 1)
        self.assertEqual(summary["low"], 0)
        self.assertEqual(summary["flagged_events"], 2)
        self.assertEqual(len(self.anomaly.list_alerts(limit=3)), 3)


if __name__ == "__main__":
    unittest.main()
