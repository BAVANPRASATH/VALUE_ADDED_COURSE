"""USB device discovery (Windows drive enumeration) and the mock USB folder."""

from __future__ import annotations

import os
import shutil

from .config import Settings
from .models import DeviceInfo

DRIVE_REMOVABLE = 2
MOCK_DEVICE_ID = "MOCK-USB-0001"


def _windows_removable_devices() -> list[DeviceInfo]:
    """Enumerate removable drives with media inserted using the Win32 API.

    Returns an empty list on non-Windows platforms or when the Win32 calls fail.
    Only drives whose type is DRIVE_REMOVABLE are reported; fixed disks and
    network shares are never included.
    """
    if os.name != "nt":
        return []
    try:
        import ctypes
        from ctypes import wintypes
    except Exception:
        return []

    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetLogicalDrives.restype = wintypes.DWORD
        k32.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
        k32.GetDriveTypeW.restype = wintypes.UINT
        k32.GetVolumeInformationW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.LPWSTR,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
            ctypes.POINTER(wintypes.DWORD),
            ctypes.POINTER(wintypes.DWORD),
            wintypes.LPWSTR,
            wintypes.DWORD,
        ]
        k32.GetVolumeInformationW.restype = wintypes.BOOL
        k32.GetDiskFreeSpaceExW.argtypes = [
            wintypes.LPCWSTR,
            ctypes.POINTER(ctypes.c_ulonglong),
            ctypes.POINTER(ctypes.c_ulonglong),
            ctypes.POINTER(ctypes.c_ulonglong),
        ]
        k32.GetDiskFreeSpaceExW.restype = wintypes.BOOL
    except Exception:
        return []

    devices: list[DeviceInfo] = []
    try:
        mask = int(k32.GetLogicalDrives())
    except Exception:
        return devices

    for index in range(26):
        if not (mask & (1 << index)):
            continue
        root = f"{chr(65 + index)}:\\"
        try:
            drive_type = int(k32.GetDriveTypeW(root))
            if drive_type != DRIVE_REMOVABLE:
                continue
            label_buf = ctypes.create_unicode_buffer(261)
            fs_buf = ctypes.create_unicode_buffer(261)
            serial = wintypes.DWORD(0)
            max_component = wintypes.DWORD(0)
            flags = wintypes.DWORD(0)
            ok = k32.GetVolumeInformationW(
                root,
                label_buf,
                len(label_buf),
                ctypes.byref(serial),
                ctypes.byref(max_component),
                ctypes.byref(flags),
                fs_buf,
                len(fs_buf),
            )
            if not ok:
                # Reader without media inserted or drive not ready.
                continue
            free = ctypes.c_ulonglong(0)
            total = ctypes.c_ulonglong(0)
            total_free = ctypes.c_ulonglong(0)
            size_ok = k32.GetDiskFreeSpaceExW(
                root, ctypes.byref(free), ctypes.byref(total), ctypes.byref(total_free)
            )
            label = label_buf.value.strip() or "Removable Disk"
            devices.append(
                DeviceInfo(
                    device_id=f"VOL-{int(serial.value) & 0xFFFFFFFF:08X}",
                    label=label,
                    drive_letter=root[:2],
                    path=root,
                    filesystem=fs_buf.value or "Unknown",
                    total_bytes=int(total.value) if size_ok else 0,
                    free_bytes=int(free.value) if size_ok else 0,
                    is_mock=False,
                    kind="Removable drive",
                )
            )
        except Exception:
            continue
    return devices


def make_mock_device(settings: Settings) -> DeviceInfo:
    """Return the deterministic mock USB destination backed by a local folder."""
    mock_dir = settings.mock_usb_dir
    mock_dir.mkdir(parents=True, exist_ok=True)
    try:
        usage = shutil.disk_usage(str(mock_dir))
        total, free = usage.total, usage.free
    except OSError:
        total, free = 0, 0
    return DeviceInfo(
        device_id=MOCK_DEVICE_ID,
        label="Mock USB (Demo)",
        drive_letter="MOCK",
        path=str(mock_dir),
        filesystem="Local folder",
        total_bytes=int(total),
        free_bytes=int(free),
        is_mock=True,
        kind="Mock folder",
    )


def is_device_available(device: DeviceInfo) -> bool:
    """Check that the destination still exists (drive/folder present)."""
    try:
        if device.is_mock:
            return os.path.isdir(device.path)
        if os.name != "nt":
            return False
        if not os.path.isdir(device.path):
            return False
        import ctypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetDriveTypeW.argtypes = [ctypes.c_wchar_p]
        k32.GetDriveTypeW.restype = ctypes.c_uint
        return int(k32.GetDriveTypeW(device.path)) == DRIVE_REMOVABLE
    except Exception:
        return False
