"""Transparent, rule-based file classification.

The classifier only looks at the file *name*: its extension and keywords in
the name.  It never opens, reads or pretends to understand file contents.
Rules are stored in a human-editable JSON file (``rules.json`` in the app's
data directory) so an administrator can tune them.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .models import Classification

LEVELS: tuple[str, ...] = ("Public", "Internal", "Confidential", "Restricted")
LEVEL_RANK: dict[str, int] = {name: idx for idx, name in enumerate(LEVELS)}
DEFAULT_LEVEL = "Internal"
DEFAULT_RULE_ID = "R-DEFAULT"


class RuleConfigError(ValueError):
    """Raised when a classification rules file is malformed."""


DEFAULT_RULES: list[dict[str, Any]] = [
    {
        "id": "R-EXAM",
        "name": "Examination material",
        "level": "Confidential",
        "extensions": ["*"],
        "keywords": [
            "exam", "question_paper", "questionpaper", "answer_key", "answerkey",
            "admit_card", "admitcard", "marksheet", "marks_sheet", "result_sheet",
            "evaluation_scheme",
        ],
        "description": "File name contains examination-related keywords.",
    },
    {
        "id": "R-CRED",
        "name": "Credentials and identity records",
        "level": "Restricted",
        "extensions": ["*"],
        "keywords": [
            "password", "passwd", "credential", "private_key", "privatekey",
            "secret", "aadhaar", "aadhar", "pan_card", "pancard", "passport",
            "bank_statement", "medical_record", "id_card",
        ],
        "description": "File name contains credential, identity or banking keywords.",
    },
    {
        "id": "R-FIN",
        "name": "HR, finance and confidential business records",
        "level": "Confidential",
        "extensions": ["*"],
        "keywords": [
            "payroll", "salary", "invoice", "budget", "financial", "contract",
            "tender", "confidential", "appraisal", "audit_report", "board_notes",
        ],
        "description": "File name contains HR, finance or confidentiality keywords.",
    },
    {
        "id": "R-KEY",
        "name": "Cryptographic keys and certificates",
        "level": "Restricted",
        "extensions": [".pem", ".key", ".pfx", ".p12", ".keystore", ".jks", ".ppk"],
        "keywords": [],
        "description": "Key or certificate file extensions.",
    },
    {
        "id": "R-SRC",
        "name": "Source code, scripts and configuration",
        "level": "Confidential",
        "extensions": [
            ".py", ".js", ".ts", ".java", ".cs", ".cpp", ".c", ".go", ".rb",
            ".php", ".sql", ".env", ".ini", ".cfg", ".conf", ".ps1", ".sh", ".bat",
        ],
        "keywords": [],
        "description": "Source code, scripts or configuration file extensions.",
    },
    {
        "id": "R-ARCHIVE",
        "name": "Archives and databases",
        "level": "Confidential",
        "extensions": [
            ".zip", ".rar", ".7z", ".tar", ".gz", ".db", ".sqlite", ".sqlite3",
            ".bak", ".mdb",
        ],
        "keywords": [],
        "description": "Archives and databases may bundle sensitive data.",
    },
    {
        "id": "R-INTERNAL",
        "name": "Internal office documents",
        "level": "Internal",
        "extensions": [
            ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".pdf", ".txt",
            ".csv", ".md", ".rtf", ".odt", ".ods", ".odp",
        ],
        "keywords": [],
        "description": "Common office document formats.",
    },
    {
        "id": "R-PUBLIC",
        "name": "Public media",
        "level": "Public",
        "extensions": [
            ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".svg", ".webp", ".mp3",
            ".mp4", ".wav", ".avi", ".mkv", ".flac", ".ogg",
        ],
        "keywords": [],
        "description": "Common image, audio and video formats.",
    },
]


def rules_document() -> dict[str, Any]:
    return {
        "_comment": (
            "USB Sentinel classification rules. Rules are matched on FILE NAME only "
            "(extension and keywords), never on file contents. The highest matching "
            "sensitivity level wins. Extensions use '*' to match any extension."
        ),
        "default_level": DEFAULT_LEVEL,
        "rules": DEFAULT_RULES,
    }


def write_default_rules(path: str | Path) -> Path:
    """Create the rules file with defaults if it does not exist yet."""
    target = Path(path)
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(rules_document(), indent=2), encoding="utf-8")
    return target


def load_rules(path: str | Path) -> tuple[list[dict[str, Any]], str]:
    """Load and validate rules from JSON.

    Returns ``(rules, default_level)``. Raises :class:`RuleConfigError` when the
    document is malformed so configuration mistakes are visible.
    """
    target = Path(path)
    if not target.exists():
        write_default_rules(target)
    try:
        doc = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RuleConfigError(f"Could not read classification rules from {target}: {exc}") from exc
    if not isinstance(doc, dict) or not isinstance(doc.get("rules"), list):
        raise RuleConfigError(f"Classification rules file {target} must contain a 'rules' list.")

    default_level = doc.get("default_level", DEFAULT_LEVEL)
    if default_level not in LEVEL_RANK:
        raise RuleConfigError(f"Invalid default_level '{default_level}' in {target}. Use one of {LEVELS}.")

    parsed: list[dict[str, Any]] = []
    seen: set[str] = set()
    for idx, raw in enumerate(doc["rules"]):
        if not isinstance(raw, dict):
            raise RuleConfigError(f"Rule #{idx + 1} in {target} is not an object.")
        rule_id = str(raw.get("id", "")).strip()
        if not rule_id:
            raise RuleConfigError(f"Rule #{idx + 1} in {target} is missing an 'id'.")
        if rule_id in seen:
            raise RuleConfigError(f"Duplicate rule id '{rule_id}' in {target}.")
        seen.add(rule_id)
        level = raw.get("level")
        if level not in LEVEL_RANK:
            raise RuleConfigError(f"Rule '{rule_id}' has invalid level '{level}'. Use one of {LEVELS}.")
        extensions = raw.get("extensions", [])
        keywords = raw.get("keywords", [])
        if not isinstance(extensions, list) or not isinstance(keywords, list):
            raise RuleConfigError(f"Rule '{rule_id}' must have 'extensions' and 'keywords' lists.")
        parsed.append(
            {
                "id": rule_id,
                "name": str(raw.get("name", rule_id)),
                "level": level,
                "extensions": [str(e).strip().lower() for e in extensions if str(e).strip()],
                "keywords": [str(k).strip().lower() for k in keywords if str(k).strip()],
                "description": str(raw.get("description", "")),
            }
        )
    return parsed, default_level


class ClassificationAgentRules:
    """Holds parsed rules and performs deterministic name-based matching."""

    def __init__(self, rules: list[dict[str, Any]], default_level: str = DEFAULT_LEVEL):
        self.rules = rules
        self.default_level = default_level

    @classmethod
    def from_file(cls, path: str | Path) -> "ClassificationAgentRules":
        rules, default = load_rules(path)
        return cls(rules, default)

    def classify(self, file_name: str) -> Classification:
        name = os.path.basename(str(file_name)).lower()
        ext = os.path.splitext(name)[1].lower()

        matches: list[dict[str, Any]] = []
        for rule in self.rules:
            ext_ok = "*" in rule["extensions"] or ext in rule["extensions"]
            if not ext_ok:
                continue
            keywords = rule["keywords"]
            if keywords and not any(k in name for k in keywords):
                continue
            matches.append(rule)

        if not matches:
            return Classification(
                level=self.default_level,
                rule_ids=[DEFAULT_RULE_ID],
                rule_names=["Default classification"],
                explanation=f"No rule matched the file name; default level '{self.default_level}' applied.",
            )

        top_rank = max(LEVEL_RANK[m["level"]] for m in matches)
        top = [m for m in matches if LEVEL_RANK[m["level"]] == top_rank]
        level = LEVELS[top_rank]
        ids = [m["id"] for m in top]
        names = [m["name"] for m in top]
        details = " ".join(f"{m['name']} ({m['id']}): {m['description']}" for m in top)
        lower = sorted({m["level"] for m in matches if LEVEL_RANK[m["level"]] < top_rank})
        extra = f" Lower-level matches ignored: {', '.join(lower)}." if lower else ""
        return Classification(
            level=level,
            rule_ids=ids,
            rule_names=names,
            explanation=f"Classified as {level}. {details}{extra}",
        )


def describe_rules(path: str | Path) -> list[dict[str, Any]]:
    return load_rules(path)[0]
