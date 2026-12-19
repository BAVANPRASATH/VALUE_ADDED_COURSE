"""Performance tests for the audit recording step.

Target from the project brief: less than 50 ms of additional delay per
operation for the recording step. These tests measure real timings on this
machine and fail if the target is missed.
"""

from __future__ import annotations

import statistics
import time
import unittest

from usb_sentinel.agents import AnomalyDetectionAgent, AuditAgent
from usb_sentinel.database import Database
from usb_sentinel.utils import format_utc
from tests.support import FixedClock, make_settings

TARGET_MS = 50.0
ITERATIONS = 30


class RecordingPerformanceTests(unittest.TestCase):
    def test_record_and_evaluate_median_under_50ms(self):
        settings = make_settings(
            self,
            off_hours_enabled=False,
            large_transfer_bytes=10 * 1024 * 1024 * 1024,  # avoid alerts in this test
            burst_threshold=1000,
            repeat_threshold=1000,
        )
        db = Database(settings.db_path)
        db.initialize()
        clock = FixedClock()
        audit = AuditAgent(db, settings.anchor_path, clock=clock)
        anomaly = AnomalyDetectionAgent(db, settings, clock=clock)

        record_ms: list[float] = []
        evaluate_ms: list[float] = []
        for index in range(ITERATIONS):
            clock.advance(seconds=1)
            t0 = time.perf_counter()
            event = audit.record(
                timestamp_utc=format_utc(clock()),
                username=f"user{index % 3}",
                file_name=f"synthetic_{index}.pdf",
                source_path=rf"C:\synthetic\synthetic_{index}.pdf",
                destination_device="MOCK (Mock USB (Demo))",
                device_id="MOCK-USB-0001",
                destination_path=rf"C:\data\mock_usb\synthetic_{index}.pdf",
                file_size=(index + 1) * 1024 * 1024,
                classification="Internal",
                classification_rules=["R-INTERNAL"],
                reason="Academic Work",
                transfer_status="COMPLETED",
                failure_reason=None,
            )
            t1 = time.perf_counter()
            alerts = anomaly.evaluate(event, now=clock())
            t2 = time.perf_counter()
            self.assertEqual(alerts, [])
            record_ms.append((t1 - t0) * 1000.0)
            evaluate_ms.append((t2 - t1) * 1000.0)

        total_ms = [r + e for r, e in zip(record_ms, evaluate_ms)]
        mean_record = statistics.mean(record_ms)
        median_record = statistics.median(record_ms)
        p95_record = sorted(record_ms)[int(0.95 * (len(record_ms) - 1))]
        mean_total = statistics.mean(total_ms)
        median_total = statistics.median(total_ms)
        print(
            "\n[performance] audit.record: "
            f"mean={mean_record:.2f} ms, median={median_record:.2f} ms, "
            f"p95={p95_record:.2f} ms, max={max(record_ms):.2f} ms over {ITERATIONS} events\n"
            "[performance] record + anomaly evaluate: "
            f"mean={mean_total:.2f} ms, median={median_total:.2f} ms, max={max(total_ms):.2f} ms"
        )

        report = audit.verify_chain()
        self.assertTrue(report.valid)
        self.assertEqual(report.events_checked, ITERATIONS)

        # The stated target applies to the recording step (audit.record).
        self.assertLess(mean_record, TARGET_MS, f"mean record time {mean_record:.2f} ms exceeds {TARGET_MS} ms")
        self.assertLess(median_record, TARGET_MS, f"median record time {median_record:.2f} ms exceeds {TARGET_MS} ms")
        self.assertLess(median_total, TARGET_MS, f"median recording step {median_total:.2f} ms exceeds {TARGET_MS} ms")


class VerificationPerformanceTests(unittest.TestCase):
    def test_verification_of_200_records_is_fast(self):
        settings = make_settings(self, off_hours_enabled=False)
        db = Database(settings.db_path)
        db.initialize()
        clock = FixedClock()
        audit = AuditAgent(db, settings.anchor_path, clock=clock)
        for index in range(200):
            clock.advance(seconds=1)
            audit.record(
                timestamp_utc=format_utc(clock()),
                username="tester",
                file_name=f"file_{index}.txt",
                source_path=rf"C:\synthetic\file_{index}.txt",
                destination_device="MOCK (Mock USB (Demo))",
                device_id="MOCK-USB-0001",
                destination_path=rf"C:\data\mock_usb\file_{index}.txt",
                file_size=100 + index,
                classification="Internal",
                classification_rules=["R-INTERNAL"],
                reason="Academic Work",
                transfer_status="COMPLETED",
                failure_reason=None,
            )
        t0 = time.perf_counter()
        report = audit.verify_chain()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        print(f"\n[performance] verify_chain over 200 records: {elapsed_ms:.2f} ms")
        self.assertTrue(report.valid)
        self.assertEqual(report.events_checked, 200)
        self.assertLess(elapsed_ms, 2000.0)


if __name__ == "__main__":
    unittest.main()
