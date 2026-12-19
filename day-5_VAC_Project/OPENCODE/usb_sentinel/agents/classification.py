"""Agent 3 - Classification Agent."""

from __future__ import annotations

from pathlib import Path

from ..classifier import DEFAULT_RULES, ClassificationAgentRules
from ..models import Classification, FileInfo
from .base import BaseAgent


class ClassificationAgent(BaseAgent):
    key = "classify"
    name = "Classification Agent"
    role = "Assigns a transparent, rule-based sensitivity level from file name and extension."

    def __init__(self, rules: ClassificationAgentRules | None = None, rules_path: str | Path | None = None):
        if rules is not None:
            self.rules = rules
        elif rules_path is not None:
            self.rules = ClassificationAgentRules.from_file(rules_path)
        else:
            self.rules = ClassificationAgentRules([dict(r) for r in DEFAULT_RULES])

    def classify(self, file_name: str) -> Classification:
        return self.rules.classify(file_name)

    def classify_file(self, file: FileInfo) -> Classification:
        return self.classify(file.name)

    def rule_count(self) -> int:
        return len(self.rules.rules)
