"""Application configuration and data-directory resolution."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

APP_NAME = "USB Sentinel"
VERSION = "1.0.0"
ENV_HOME = "USB_SENTINEL_HOME"

CONFIG_FILENAME = "config.json"
DB_FILENAME = "audit.db"
ANCHOR_FILENAME = "audit.anchor.json"
RULES_FILENAME = "rules.json"

DEFAULT_ALLOWED_REASONS: list[str] = ["Academic Work", "Official Work", "Approved Sharing"]
DEFAULT_OFF_HOURS_LEVELS: list[str] = ["Confidential", "Restricted"]


class ConfigError(ValueError):
    """Raised when the configuration file is invalid."""


def default_home() -> Path:
    """Resolve the data directory (env override, OS default)."""
    env = os.environ.get(ENV_HOME)
    if env:
        return Path(env).expanduser().resolve()
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return (Path(base) / "USBSentinel").resolve()
    return (Path.home() / ".usb_sentinel").resolve()


@dataclass
class AnomalyConfig:
    large_transfer_bytes: int = 100 * 1024 * 1024
    repeat_threshold: int = 3
    repeat_window_minutes: int = 10
    burst_threshold: int = 5
    burst_window_minutes: int = 5
    off_hours_enabled: bool = True
    off_hours_start: int = 22
    off_hours_end: int = 6
    off_hours_levels: list[str] = field(default_factory=lambda: list(DEFAULT_OFF_HOURS_LEVELS))


def default_config_document() -> dict[str, Any]:
    return {
        "_comment": (
            "USB Sentinel configuration. Edit thresholds and allowed reasons here, "
            "then restart the application."
        ),
        "allowed_reasons": list(DEFAULT_ALLOWED_REASONS),
        "mock_usb_folder": "mock_usb",
        "anomaly": {
            "large_transfer_mb": 100,
            "repeat_threshold": 3,
            "repeat_window_minutes": 10,
            "burst_threshold": 5,
            "burst_window_minutes": 5,
            "off_hours_enabled": True,
            "off_hours_start": 22,
            "off_hours_end": 6,
            "off_hours_levels": list(DEFAULT_OFF_HOURS_LEVELS),
        },
    }


@dataclass
class Settings:
    home: Path
    db_path: Path
    anchor_path: Path
    rules_path: Path
    config_path: Path
    mock_usb_dir: Path
    allowed_reasons: list[str]
    anomaly: AnomalyConfig

    @classmethod
    def load(cls, home: str | Path | None = None) -> "Settings":
        base = Path(home).expanduser().resolve() if home else default_home()
        base.mkdir(parents=True, exist_ok=True)
        config_path = base / CONFIG_FILENAME

        if not config_path.exists():
            config_path.write_text(json.dumps(default_config_document(), indent=2), encoding="utf-8")
        try:
            raw = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ConfigError(f"Could not read configuration from {config_path}: {exc}") from exc
        if not isinstance(raw, dict):
            raise ConfigError(f"Configuration file {config_path} must contain a JSON object.")

        reasons_raw = raw.get("allowed_reasons", DEFAULT_ALLOWED_REASONS)
        if not isinstance(reasons_raw, list) or not reasons_raw:
            raise ConfigError(f"'allowed_reasons' in {config_path} must be a non-empty list.")
        allowed_reasons: list[str] = []
        for item in reasons_raw:
            text = str(item).strip()
            if text and text.lower() not in {r.lower() for r in allowed_reasons}:
                allowed_reasons.append(text)
        if not allowed_reasons:
            raise ConfigError(f"'allowed_reasons' in {config_path} must contain at least one reason.")

        mock_folder = str(raw.get("mock_usb_folder", "mock_usb")).strip() or "mock_usb"
        mock_dir = (base / mock_folder).resolve()
        # Keep the mock folder inside the application data directory.
        try:
            mock_dir.relative_to(base)
        except ValueError as exc:
            raise ConfigError("'mock_usb_folder' must stay inside the application data directory.") from exc

        anomaly_raw = raw.get("anomaly", {})
        if not isinstance(anomaly_raw, dict):
            raise ConfigError(f"'anomaly' in {config_path} must be a JSON object.")
        anomaly = _parse_anomaly(anomaly_raw, config_path)

        return cls(
            home=base,
            db_path=base / DB_FILENAME,
            anchor_path=base / ANCHOR_FILENAME,
            rules_path=base / RULES_FILENAME,
            config_path=config_path,
            mock_usb_dir=mock_dir,
            allowed_reasons=allowed_reasons,
            anomaly=anomaly,
        )

    def reload_from_disk(self) -> None:
        """Re-read mutable settings (throttle thresholds, reasons) in place."""
        fresh = Settings.load(self.home)
        self.allowed_reasons = fresh.allowed_reasons
        self.anomaly = fresh.anomaly
        self.mock_usb_dir = fresh.mock_usb_dir


def _as_int(mapping: dict[str, Any], key: str, default: int, minimum: int = 0) -> int:
    value = mapping.get(key, default)
    try:
        ivalue = int(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"Anomaly setting '{key}' must be an integer.") from exc
    if ivalue < minimum:
        raise ConfigError(f"Anomaly setting '{key}' must be >= {minimum}.")
    return ivalue


def _parse_anomaly(raw: dict[str, Any], config_path: Path) -> AnomalyConfig:
    defaults = AnomalyConfig()
    try:
        large_mb = float(raw.get("large_transfer_mb", defaults.large_transfer_bytes / (1024 * 1024)))
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"Anomaly setting 'large_transfer_mb' in {config_path} must be a number.") from exc
    if large_mb <= 0:
        raise ConfigError("Anomaly setting 'large_transfer_mb' must be greater than 0.")

    repeat_threshold = _as_int(raw, "repeat_threshold", defaults.repeat_threshold, 2)
    repeat_window = _as_int(raw, "repeat_window_minutes", defaults.repeat_window_minutes, 1)
    burst_threshold = _as_int(raw, "burst_threshold", defaults.burst_threshold, 2)
    burst_window = _as_int(raw, "burst_window_minutes", defaults.burst_window_minutes, 1)
    off_start = _as_int(raw, "off_hours_start", defaults.off_hours_start, 0)
    off_end = _as_int(raw, "off_hours_end", defaults.off_hours_end, 0)
    if off_start > 23 or off_end > 24:
        raise ConfigError("Off-hours start must be 0-23 and end must be 0-23.")

    levels_raw = raw.get("off_hours_levels", DEFAULT_OFF_HOURS_LEVELS)
    if not isinstance(levels_raw, list):
        raise ConfigError("Anomaly setting 'off_hours_levels' must be a list.")
    valid_levels = {"Public", "Internal", "Confidential", "Restricted"}
    levels = [str(l).strip().capitalize() for l in levels_raw if str(l).strip().capitalize() in valid_levels]

    return AnomalyConfig(
        large_transfer_bytes=int(large_mb * 1024 * 1024),
        repeat_threshold=repeat_threshold,
        repeat_window_minutes=repeat_window,
        burst_threshold=burst_threshold,
        burst_window_minutes=burst_window,
        off_hours_enabled=bool(raw.get("off_hours_enabled", defaults.off_hours_enabled)),
        off_hours_start=off_start,
        off_hours_end=off_end,
        off_hours_levels=levels,
    )
