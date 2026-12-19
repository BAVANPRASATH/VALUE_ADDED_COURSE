"""Agent 2 - File Activity Agent."""

from __future__ import annotations

from ..fileops import DEFAULT_CHUNK_SIZE, TransferError, TransferOutcome, controlled_copy, inspect_file
from ..models import FileInfo
from .base import BaseAgent


class FileActivityAgent(BaseAgent):
    key = "file"
    name = "File Activity Agent"
    role = "Validates the selected source file and performs the controlled file transfer."

    def inspect(self, source_path: str) -> FileInfo:
        """Identify the selected file (metadata only)."""
        return inspect_file(source_path)

    def transfer(self, source_path: str, destination_dir: str, chunk_size: int = DEFAULT_CHUNK_SIZE) -> TransferOutcome:
        """Perform the controlled copy and report success or raise TransferError."""
        return controlled_copy(source_path, destination_dir, chunk_size=chunk_size)


__all__ = ["FileActivityAgent", "TransferError", "TransferOutcome"]
