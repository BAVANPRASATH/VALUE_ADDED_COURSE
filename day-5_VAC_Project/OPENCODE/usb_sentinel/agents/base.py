"""Base class shared by all USB Sentinel agents."""

from __future__ import annotations


class BaseAgent:
    key: str = "agent"
    name: str = "Base Agent"
    role: str = ""

    def describe(self) -> dict[str, str]:
        return {"key": self.key, "name": self.name, "role": self.role}

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<{type(self).__name__} name={self.name!r}>"
