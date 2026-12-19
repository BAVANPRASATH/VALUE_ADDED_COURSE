"""Agent 3 - rule-based classification tests."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from usb_sentinel.agents import ClassificationAgent
from usb_sentinel.classifier import (
    DEFAULT_RULES,
    ClassificationAgentRules,
    RuleConfigError,
    load_rules,
    write_default_rules,
)


class ClassificationTests(unittest.TestCase):
    def setUp(self):
        self.agent = ClassificationAgent()

    def test_exam_schedule_is_confidential_by_rule(self):
        result = self.agent.classify("Internal_Exam_Schedule.pdf")
        self.assertEqual(result.level, "Confidential")
        self.assertIn("R-EXAM", result.rule_ids)
        self.assertIn("Examination material", result.rule_names)
        self.assertIn("R-EXAM", result.explanation)

    def test_payroll_spreadsheet_is_confidential(self):
        result = self.agent.classify("payroll_2026.xlsx")
        self.assertEqual(result.level, "Confidential")
        self.assertEqual(result.rule_ids, ["R-FIN"])

    def test_identity_keyword_overrides_public_extension(self):
        result = self.agent.classify("aadhaar_scan.jpg")
        self.assertEqual(result.level, "Restricted")
        self.assertEqual(result.rule_ids, ["R-CRED"])

    def test_confidentiality_keyword(self):
        result = self.agent.classify("confidential_budget.docx")
        self.assertEqual(result.level, "Confidential")
        self.assertIn("R-FIN", result.rule_ids)

    def test_plain_document_is_internal(self):
        result = self.agent.classify("meeting_notes.txt")
        self.assertEqual(result.level, "Internal")
        self.assertEqual(result.rule_ids, ["R-INTERNAL"])

    def test_photo_is_public(self):
        result = self.agent.classify("holiday_photo.jpg")
        self.assertEqual(result.level, "Public")
        self.assertEqual(result.rule_ids, ["R-PUBLIC"])

    def test_source_code_and_config_are_confidential(self):
        self.assertEqual(self.agent.classify("main.py").level, "Confidential")
        self.assertEqual(self.agent.classify("main.py").rule_ids, ["R-SRC"])
        self.assertEqual(self.agent.classify("server.env").level, "Confidential")

    def test_key_file_is_restricted(self):
        result = self.agent.classify("private.pem")
        self.assertEqual(result.level, "Restricted")
        self.assertEqual(result.rule_ids, ["R-KEY"])

    def test_archive_is_confidential(self):
        result = self.agent.classify("backup.zip")
        self.assertEqual(result.level, "Confidential")
        self.assertEqual(result.rule_ids, ["R-ARCHIVE"])

    def test_unknown_extension_gets_default_level(self):
        result = self.agent.classify("archive.xyz")
        self.assertEqual(result.level, "Internal")
        self.assertEqual(result.rule_ids, ["R-DEFAULT"])
        self.assertIn("No rule matched", result.explanation)

    def test_matching_is_case_insensitive(self):
        result = self.agent.classify("EXAM_PAPER.PDF")
        self.assertEqual(result.level, "Confidential")
        self.assertIn("R-EXAM", result.rule_ids)

    def test_only_basename_is_classified(self):
        # A sensitive-looking directory name must not change the classification
        # of a harmless public file.
        result = self.agent.classify(r"C:\Users\student\exam\payroll\holiday_photo.jpg")
        self.assertEqual(result.level, "Public")
        self.assertEqual(result.rule_ids, ["R-PUBLIC"])

    def test_highest_level_wins_when_multiple_rules_match(self):
        # .pdf matches R-INTERNAL, keyword "exam" matches R-EXAM (Confidential).
        result = self.agent.classify("exam_guidelines.pdf")
        self.assertEqual(result.level, "Confidential")
        self.assertEqual(result.rule_ids, ["R-EXAM"])
        self.assertIn("Lower-level matches ignored", result.explanation)

    def test_mark_sheet_keyword_matches_exam_rule(self):
        result = self.agent.classify("marksheet_sem5.xlsx")
        self.assertEqual(result.level, "Confidential")
        self.assertIn("R-EXAM", result.rule_ids)

    def test_rule_count(self):
        self.assertEqual(self.agent.rule_count(), len(DEFAULT_RULES))


class RuleFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def test_missing_rules_file_is_created_with_defaults(self):
        path = self.dir / "rules.json"
        self.assertFalse(path.exists())
        write_default_rules(path)
        self.assertTrue(path.exists())
        rules, default = load_rules(path)
        self.assertEqual(len(rules), len(DEFAULT_RULES))
        self.assertEqual(default, "Internal")

    def test_custom_rules_file_is_honoured(self):
        path = self.dir / "rules.json"
        path.write_text(
            json.dumps(
                {
                    "default_level": "Public",
                    "rules": [
                        {
                            "id": "C-1",
                            "name": "Blueprints",
                            "level": "Restricted",
                            "extensions": [".dwg", ".dxf"],
                            "keywords": [],
                            "description": "CAD drawings",
                        },
                        {
                            "id": "C-2",
                            "name": "Draft notes",
                            "level": "Confidential",
                            "extensions": [".txt"],
                            "keywords": ["draft"],
                            "description": "Draft text files",
                        },
                    ],
                }
            ),
            encoding="utf-8",
        )
        rules = ClassificationAgentRules.from_file(path)
        self.assertEqual(rules.classify("tower.dwg").level, "Restricted")
        self.assertEqual(rules.classify("tower.dwg").rule_ids, ["C-1"])
        self.assertEqual(rules.classify("my_draft_notes.txt").level, "Confidential")
        self.assertEqual(rules.classify("shopping_list.txt").level, "Public")
        self.assertEqual(rules.classify("shopping_list.txt").rule_ids, ["R-DEFAULT"])

    def test_invalid_level_is_rejected(self):
        path = self.dir / "rules.json"
        path.write_text(
            json.dumps({"rules": [{"id": "X", "level": "TopSecret", "extensions": ["*"], "keywords": []}]}),
            encoding="utf-8",
        )
        with self.assertRaises(RuleConfigError):
            load_rules(path)

    def test_duplicate_rule_ids_are_rejected(self):
        path = self.dir / "rules.json"
        path.write_text(
            json.dumps(
                {
                    "rules": [
                        {"id": "X", "level": "Public", "extensions": [".a"], "keywords": []},
                        {"id": "X", "level": "Public", "extensions": [".b"], "keywords": []},
                    ]
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaises(RuleConfigError):
            load_rules(path)

    def test_malformed_json_is_rejected(self):
        path = self.dir / "rules.json"
        path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(RuleConfigError):
            load_rules(path)

    def test_harness_creates_rules_file_on_first_run(self):
        from tests.support import make_harness

        harness, settings, _ = make_harness(self)
        self.assertTrue(settings.rules_path.exists())
        self.assertEqual(harness.classification_agent.rule_count(), len(DEFAULT_RULES))


if __name__ == "__main__":
    unittest.main()
