"""Agent 1 - Device Monitor Agent."""

from __future__ import annotations

from ..config import Settings
from ..devices import _windows_removable_devices, is_device_available, make_mock_device
from ..models import DeviceInfo
from .base import BaseAgent


class DeviceMonitorAgent(BaseAgent):
    key = "device"
    name = "Device Monitor Agent"
    role = "Detects connected removable USB storage devices and provides a mock USB destination."

    def __init__(self, settings: Settings):
        self.settings = settings

    def scan(self) -> list[DeviceInfo]:
        """Return detected Windows removable drives followed by the mock USB folder."""
        devices: list[DeviceInfo] = []
        try:
            devices.extend(_windows_removable_devices())
        except Exception:
            # Enumeration failures must never prevent the mock demo path.
            pass
        devices.append(make_mock_device(self.settings))
        return devices

    def mock_device(self) -> DeviceInfo:
        return make_mock_device(self.settings)

    def find(self, device_id: str | None) -> DeviceInfo | None:
        if not device_id:
            return None
        for device in self.scan():
            if device.device_id == device_id:
                return device
        return None

    def is_available(self, device: DeviceInfo) -> bool:
        return is_device_available(device)
