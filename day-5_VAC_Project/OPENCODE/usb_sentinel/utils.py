"""Shared timestamp, size and hashing helpers."""

from __future__ import annotations

from datetime import datetime, timezone

GENESIS_HASH = "0" * 64

_TS_FORMAT = "%Y-%m-%dT%H:%M:%S.%fZ"


def format_utc(dt: datetime) -> str:
    """Format an aware datetime as a fixed-width UTC ISO-8601 string."""
    return dt.astimezone(timezone.utc).strftime(_TS_FORMAT)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_utc(value: str) -> datetime:
    """Parse a timestamp produced by :func:`format_utc`."""
    return datetime.strptime(value, _TS_FORMAT).replace(tzinfo=timezone.utc)


def local_time(ts_utc: str, fmt: str = "%d %b %Y, %H:%M:%S") -> str:
    """Render a stored UTC timestamp in the machine's local timezone."""
    try:
        return parse_utc(ts_utc).astimezone().strftime(fmt)
    except (ValueError, TypeError):
        return ts_utc or ""


def human_size(num_bytes: int | None) -> str:
    """Human readable binary size (KiB/MiB/GiB)."""
    if num_bytes is None:
        return "-"
    value = float(num_bytes)
    if value < 1024:
        return f"{int(value)} B"
    for unit in ("KB", "MB", "GB", "TB"):
        value /= 1024.0
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}" if value < 100 else f"{value:.0f} {unit}"
    return f"{value:.0f} TB"


def short_hash(value: str | None, length: int = 12) -> str:
    if not value:
        return "-"
    return value if len(value) <= length else value[:length] + "..."


def short_id(value: str | None, length: int = 12) -> str:
    if not value:
        return "-"
    return value if len(value) <= length else value[:length] + "..."
