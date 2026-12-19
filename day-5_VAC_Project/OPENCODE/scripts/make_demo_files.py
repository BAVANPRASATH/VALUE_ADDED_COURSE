"""Create synthetic files for demonstrating and testing USB Sentinel.

No real documents are generated: every file contains clearly labelled fake
filler bytes, named to exercise the rule-based classifier.

Usage:
    python scripts/make_demo_files.py [--home DIR] [--size-mb N]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import make_synthetic_file  # noqa: E402

from usb_sentinel.config import Settings  # noqa: E402

DEMO_FILES: list[tuple[str, str]] = [
    ("Internal_Exam_Schedule.pdf", "Confidential (R-EXAM: examination keyword)"),
    ("Exam_Results_2026.xlsx", "Confidential (R-EXAM: examination keyword)"),
    ("Confidential_Payroll_2026.xlsx", "Confidential (R-FIN: payroll / confidential keywords)"),
    ("Hostel_Budget_Report.docx", "Confidential (R-FIN: budget keyword)"),
    ("private_key.pem", "Restricted (R-KEY: key file extension)"),
    ("aadhaar_scan.jpg", "Restricted (R-CRED: identity keyword overrides public extension)"),
    ("meeting_notes.txt", "Internal (R-INTERNAL: office document)"),
    ("holiday_photo.jpg", "Public (R-PUBLIC: media file)"),
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create synthetic demo files for USB Sentinel.")
    parser.add_argument("--home", help="USB Sentinel data directory (default: standard app data folder).")
    parser.add_argument("--size-mb", type=float, default=1.0, help="Approximate size of each demo file in MiB (default 1).")
    args = parser.parse_args(argv)

    settings = Settings.load(args.home)
    out_dir = settings.home / "synthetic"
    out_dir.mkdir(parents=True, exist_ok=True)
    size_bytes = max(1, int(args.size_mb * 1024 * 1024))

    print(f"Creating synthetic demo files in: {out_dir}")
    for name, expected in DEMO_FILES:
        target = make_synthetic_file(out_dir / name, size_bytes)
        print(f"  {target.name:<34} {size_bytes / (1024 * 1024):5.2f} MiB   expected: {expected}")
    print("\nThese files are 100% synthetic filler. Select them from the File Transfer page.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
