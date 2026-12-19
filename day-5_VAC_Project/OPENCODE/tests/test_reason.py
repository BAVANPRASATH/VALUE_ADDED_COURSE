"""Agent 4 - Reason Capture tests."""

from __future__ import annotations

import unittest

from usb_sentinel.agents import InvalidReasonError, ReasonCaptureAgent, ReasonRequiredError


class ReasonCaptureTests(unittest.TestCase):
    def setUp(self):
        self.agent = ReasonCaptureAgent(["Academic Work", "Official Work", "Approved Sharing"])

    def test_predefined_reasons_are_accepted(self):
        for reason in ("Academic Work", "Official Work", "Approved Sharing"):
            self.assertEqual(self.agent.validate(reason), reason)

    def test_matching_is_case_insensitive_and_trimmed(self):
        self.assertEqual(self.agent.validate("  academic work "), "Academic Work")
        self.assertEqual(self.agent.validate("OFFICIAL WORK"), "Official Work")

    def test_missing_reason_is_rejected(self):
        with self.assertRaises(ReasonRequiredError):
            self.agent.validate(None)

    def test_empty_reason_is_rejected(self):
        for value in ("", "   ", "\t\n"):
            with self.assertRaises(ReasonRequiredError):
                self.agent.validate(value)

    def test_unknown_reason_is_rejected(self):
        with self.assertRaises(InvalidReasonError) as ctx:
            self.agent.validate("Because I felt like it")
        self.assertIn("Academic Work", str(ctx.exception))

    def test_predefined_reasons_list_is_a_copy(self):
        reasons = self.agent.predefined_reasons()
        reasons.append("Hacked In")
        self.assertNotIn("Hacked In", self.agent.predefined_reasons())

    def test_custom_allowed_reasons(self):
        agent = ReasonCaptureAgent(["Research", "Demo"])
        self.assertEqual(agent.validate("demo"), "Demo")
        with self.assertRaises(InvalidReasonError):
            agent.validate("Academic Work")


if __name__ == "__main__":
    unittest.main()
