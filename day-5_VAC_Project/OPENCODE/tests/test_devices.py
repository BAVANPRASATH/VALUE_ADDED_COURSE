"""Agent 1 - Device Monitor tests."""

from __future__ import annotations

import os
import re
import shutil
import unittest

from usb_sentinel.agents import DeviceMonitorAgent
from usb_sentinel.devices import MOCK_DEVICE_ID, _windows_removable_devices, is_device_available
from usb_sentinel.models import DeviceInfo
from tests.support import make_settings


class DeviceMonitorTests(unittest.TestCase):
    def setUp(self):
        self.settings = make_settings(self)
        self.agent = DeviceMonitorAgent(self.settings)

    def test_mock_device_is_always_available(self):
        devices = self.agent.scan()
        mock = [d for d in devices if d.is_mock]
        self.assertEqual(len(mock), 1)
        self.assertEqual(mock[0].device_id, MOCK_DEVICE_ID)
        self.assertEqual(mock[0].kind, "Mock folder")
        self.assertTrue(os.path.isdir(mock[0].path))
        self.assertEqual(mock[0].path, str(self.settings.mock_usb_dir))
        self.assertTrue(self.agent.is_available(mock[0]))

    def test_mock_folder_is_recreated_when_missing(self):
        shutil.rmtree(self.settings.mock_usb_dir, ignore_errors=True)
        self.assertFalse(self.settings.mock_usb_dir.exists())
        mock = self.agent.mock_device()
        self.assertTrue(self.settings.mock_usb_dir.is_dir())
        self.assertEqual(mock.drive_letter, "MOCK")

    def test_find_by_id(self):
        found = self.agent.find(MOCK_DEVICE_ID)
        self.assertIsNotNone(found)
        self.assertTrue(found.is_mock)
        self.assertIsNone(self.agent.find("VOL-00000000-NOPE"))
        self.assertIsNone(self.agent.find(None))

    def test_unknown_or_missing_device_is_unavailable(self):
        fake = DeviceInfo(
            device_id="VOL-DEADBEEF",
            label="Ghost Drive",
            drive_letter="Z:",
            path="Z:\\",
            filesystem="FAT32",
            total_bytes=0,
            free_bytes=0,
            is_mock=False,
        )
        self.assertFalse(is_device_available(fake))
        self.assertFalse(is_device_available(DeviceInfo(**{**fake.to_dict(), "path": "Q:\\definitely-not-here"})))

    def test_windows_enumeration_is_safe_and_filtered(self):
        devices = _windows_removable_devices()
        self.assertIsInstance(devices, list)
        for device in devices:
            self.assertFalse(device.is_mock)
            self.assertEqual(device.kind, "Removable drive")
            self.assertRegex(device.drive_letter, r"^[A-Z]:$")
            self.assertTrue(re.match(r"^VOL-[0-9A-F]{8}$", device.device_id) or device.device_id.startswith("VOL-"))
            self.assertTrue(os.path.isdir(device.path))

    def test_scan_puts_real_devices_before_mock(self):
        devices = self.agent.scan()
        self.assertTrue(devices[-1].is_mock)
        self.assertTrue(all(not d.is_mock for d in devices[:-1]))


if __name__ == "__main__":
    unittest.main()
