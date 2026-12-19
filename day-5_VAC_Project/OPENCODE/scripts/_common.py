"""Shared helpers for the command-line scripts in this folder."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

BLOCK_SIZE = 1024 * 1024
_FILL_LINE = (
    b"USB SENTINEL SYNTHETIC TEST DATA - not real institutional or personal information. "
    b"Synthetic file generated only for safe controlled-transfer testing.\n"
)


def fill_block() -> bytes:
    """Return a 1 MiB block of synthetic filler bytes."""
    repeats = (BLOCK_SIZE // len(_FILL_LINE)) + 1
    return (_FILL_LINE * repeats)[:BLOCK_SIZE]


def make_synthetic_file(path: Path, size_bytes: int, header: bytes | None = None) -> Path:
    """Create a synthetic file of exactly ``size_bytes`` bytes (contents are fake)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    block = fill_block()
    written = 0
    with open(path, "wb") as handle:
        if header and size_bytes > 0:
            first = header[:size_bytes]
            handle.write(first)
            written += len(first)
        while written < size_bytes:
            remaining = size_bytes - written
            if remaining >= len(block):
                handle.write(block)
                written += len(block)
            else:
                handle.write(block[:remaining])
                written += remaining
    return path


def repo_root() -> Path:
    return ROOT
