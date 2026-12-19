"""Shared test helpers (temporary data directories, fixed clock)."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from usb_sentinel.config import Settings
from usb_sentinel.harness import AgentHarness


class FixedClock:
    """Deterministic UTC clock that can be advanced between operations."""

    def __init__(self, moment: datetime | None = None):
        self.moment = moment or datetime(2026, 3, 10, 10, 0, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.moment

    def advance(self, **kwargs) -> datetime:
        self.moment = self.moment + timedelta(**kwargs)
        return self.moment


def make_home(case: unittest.TestCase) -> Path:
    path = Path(tempfile.mkdtemp(prefix="usb-sentinel-test-")).resolve()
    case.addCleanup(shutil.rmtree, path, ignore_errors=True)
    return path


def make_settings(case: unittest.TestCase, **anomaly_overrides) -> Settings:
    settings = Settings.load(make_home(case))
    # Off-hours alerts depend on the machine's local timezone; tests that care
    # about them enable them explicitly with a locally constructed timestamp.
    defaults = dict(off_hours_enabled=False)
    defaults.update(anomaly_overrides)
    for key, value in defaults.items():
        setattr(settings.anomaly, key, value)
    return settings


def make_harness(
    case: unittest.TestCase,
    *,
    username: str = "tester",
    clock: FixedClock | None = None,
    **settings_overrides,
) -> tuple[AgentHarness, Settings, FixedClock]:
    settings = make_settings(case, **settings_overrides)
    fixed = clock or FixedClock()
    harness = AgentHarness(settings, username=username, clock=fixed)
    return harness, settings, fixed


def write_synthetic(directory: Path, name: str, size: int = 4096, fill: bytes | None = None) -> Path:
    """Create a synthetic test file of the given size (contents are not real data)."""
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / name
    pattern = fill if fill is not None else b"USB-SENTINEL-SYNTHETIC-TEST-DATA\n"
    with open(target, "wb") as handle:
        written = 0
        while written < size:
            chunk = pattern[: max(1, min(len(pattern), size - written))]
            handle.write(chunk)
            written += len(chunk)
    return target
