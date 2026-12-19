"""Controlled file inspection and copying.

Only metadata (name, path, size, modification time) is returned to callers.
File contents are streamed from source to destination in chunks and are never
retained, logged, hashed into the audit database or sent anywhere.
"""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .models import FileInfo
from .utils import format_utc

DEFAULT_CHUNK_SIZE = 1024 * 1024  # 1 MiB


class TransferError(Exception):
    """Raised when a file cannot be inspected or copied."""


@dataclass
class TransferOutcome:
    destination_path: str
    bytes_written: int


def inspect_file(source_path: str | os.PathLike[str] | None) -> FileInfo:
    """Validate that ``source_path`` is a readable regular file and return metadata."""
    if not source_path or not str(source_path).strip():
        raise TransferError("No source file selected.")
    try:
        path = Path(source_path).expanduser().resolve(strict=True)
    except FileNotFoundError as exc:
        raise TransferError(f"Source file does not exist: {source_path}") from exc
    except OSError as exc:
        raise TransferError(f"Source file cannot be accessed: {exc}") from exc
    if not path.is_file():
        raise TransferError("Source must be a regular file, not a folder or device.")
    try:
        stat = path.stat()
        with open(path, "rb") as handle:
            handle.read(0)
    except OSError as exc:
        raise TransferError(f"Source file is not readable: {exc}") from exc
    modified = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
    return FileInfo(
        name=path.name,
        path=str(path),
        size=int(stat.st_size),
        modified_utc=format_utc(modified),
    )


def _unique_target(directory: Path, name: str) -> Path:
    """Return a non-existing target path; never overwrite an existing file."""
    candidate = directory / name
    if not candidate.exists():
        return candidate
    stem, suffix = Path(name).stem, Path(name).suffix
    for counter in range(1, 10000):
        candidate = directory / f"{stem} ({counter}){suffix}"
        if not candidate.exists():
            return candidate
    raise TransferError("Could not find a free destination file name.")


def controlled_copy(
    source_path: str,
    destination_dir: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> TransferOutcome:
    """Copy ``source_path`` into ``destination_dir`` via a temporary ``.part`` file.

    The destination file only appears (atomic rename) after the full copy has
    been written and its size verified. A partial copy is removed on failure.
    """
    try:
        source = Path(source_path).expanduser().resolve(strict=True)
    except FileNotFoundError as exc:
        raise TransferError(f"Source file does not exist: {source_path}") from exc
    except OSError as exc:
        raise TransferError(f"Source file cannot be accessed: {exc}") from exc
    if not source.is_file():
        raise TransferError("Source must be a regular file.")

    destination = Path(destination_dir)
    try:
        destination.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise TransferError(f"Destination is not available: {exc}") from exc
    if not destination.is_dir():
        raise TransferError(f"Destination is not a folder: {destination}")
    try:
        destination = destination.resolve(strict=True)
    except OSError as exc:
        raise TransferError(f"Destination cannot be resolved: {exc}") from exc

    if source.parent == destination:
        raise TransferError("Source file is already inside the destination folder.")

    try:
        expected_size = source.stat().st_size
    except OSError as exc:
        raise TransferError(f"Source file cannot be read: {exc}") from exc

    try:
        target = _unique_target(destination, source.name)
    except OSError as exc:
        raise TransferError(f"Destination is not writable: {exc}") from exc

    part = destination / f".{target.name}.{uuid.uuid4().hex[:8]}.part"
    written = 0
    try:
        with open(source, "rb") as fin, open(part, "wb") as fout:
            while True:
                chunk = fin.read(chunk_size)
                if not chunk:
                    break
                fout.write(chunk)
                written += len(chunk)
            fout.flush()
            os.fsync(fout.fileno())
        if written != expected_size:
            raise TransferError(
                f"Size mismatch after copy ({written} of {expected_size} bytes); "
                "the source file may have changed during transfer."
            )
        os.replace(part, target)
    except TransferError:
        _remove_quietly(part)
        raise
    except OSError as exc:
        _remove_quietly(part)
        raise TransferError(f"Transfer failed: {exc}") from exc
    return TransferOutcome(destination_path=str(target), bytes_written=written)


def _remove_quietly(path: Path) -> None:
    try:
        if path.exists():
            path.unlink()
    except OSError:
        pass
