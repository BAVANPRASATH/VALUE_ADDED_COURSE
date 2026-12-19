"""Agent 4 - Reason Capture Agent."""

from __future__ import annotations

from typing import Iterable

from .base import BaseAgent


class ReasonError(ValueError):
    """Base error for missing or invalid transfer reasons."""


class ReasonRequiredError(ReasonError):
    """No reason was supplied."""


class InvalidReasonError(ReasonError):
    """The supplied reason is not one of the allowed predefined reasons."""


class ReasonCaptureAgent(BaseAgent):
    key = "reason"
    name = "Reason Capture Agent"
    role = "Requires a valid predefined reason before any controlled transfer proceeds."

    def __init__(self, allowed_reasons: Iterable[str]):
        self.allowed_reasons = [str(r).strip() for r in allowed_reasons if str(r).strip()]

    def predefined_reasons(self) -> list[str]:
        return list(self.allowed_reasons)

    def validate(self, reason: str | None) -> str:
        """Return the canonical predefined reason or raise a ReasonError."""
        if reason is None or not str(reason).strip():
            raise ReasonRequiredError("A transfer reason is required before the transfer can proceed.")
        cleaned = str(reason).strip()
        for allowed in self.allowed_reasons:
            if cleaned.casefold() == allowed.casefold():
                return allowed
        options = ", ".join(self.allowed_reasons)
        raise InvalidReasonError(f"Transfer reason must be one of the predefined reasons: {options}.")
