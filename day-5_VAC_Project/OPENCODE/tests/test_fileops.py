"""Reusable helpers for file operations tests and others."""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

from usb_sentinel.fileops import TransferError, controlled_copy, inspect_file
from tests.support import write_synthetic


class InspectFileTests(unittest.TestCase):
    def setUp(self):
        import tempfile

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def test_inspect_returns_metadata_only(self):
        path = write_synthetic(self.dir, "report.pdf", size=2048)
        info = inspect_file(str(path))
        self.assertEqual(info.name, "report.pdf")
        self.assertEqual(info.path, str(path.resolve()))
        self.assertEqual(info.size, 2048)
        self.assertIsNotNone(info.modified_utc)
        self.assertFalse(hasattr(info, "content"))
        self.assertFalse(hasattr(info, "data"))

    def test_missing_file_is_rejected(self):
        with self.assertRaises(TransferError):
            inspect_file(str(self.dir / "nope.txt"))

    def test_empty_selection_is_rejected(self):
        with self.assertRaises(TransferError):
            inspect_file("")

    def test_directory_is_rejected(self):
        with self.assertRaises(TransferError):
            inspect_file(str(self.dir))


class ControlledCopyTests(unittest.TestCase):
    def setUp(self):
        import tempfile

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.src_dir = self.root / "src"
        self.dest_dir = self.root / "usb"
        self.src_dir.mkdir()
        self.dest_dir.mkdir()

    def test_copy_preserves_content_and_size(self):
        source = write_synthetic(self.src_dir, "data.bin", size=5000)
        outcome = controlled_copy(str(source), str(self.dest_dir), chunk_size=333)
        target = Path(outcome.destination_path)
        self.assertTrue(target.exists())
        self.assertEqual(target.name, "data.bin")
        self.assertEqual(outcome.bytes_written, 5000)
        self.assertEqual(target.read_bytes(), source.read_bytes())
        # No temporary part files remain.
        self.assertEqual([p.name for p in self.dest_dir.iterdir()], ["data.bin"])

    def test_empty_file_copies(self):
        source = self.src_dir / "empty.txt"
        source.write_bytes(b"")
        outcome = controlled_copy(str(source), str(self.dest_dir))
        self.assertEqual(outcome.bytes_written, 0)
        self.assertEqual(Path(outcome.destination_path).read_bytes(), b"")

    def test_existing_destination_is_never_overwritten(self):
        source = write_synthetic(self.src_dir, "report.txt", size=100)
        existing = self.dest_dir / "report.txt"
        existing.write_bytes(b"ORIGINAL-DESTINATION-FILE")
        outcome = controlled_copy(str(source), str(self.dest_dir))
        self.assertEqual(Path(outcome.destination_path).name, "report (1).txt")
        self.assertEqual(existing.read_bytes(), b"ORIGINAL-DESTINATION-FILE")
        self.assertEqual(Path(outcome.destination_path).read_bytes(), source.read_bytes())

    def test_second_copy_gets_numbered_suffix(self):
        source = write_synthetic(self.src_dir, "report.txt", size=100)
        first = controlled_copy(str(source), str(self.dest_dir))
        second = controlled_copy(str(source), str(self.dest_dir))
        third = controlled_copy(str(source), str(self.dest_dir))
        self.assertEqual(Path(first.destination_path).name, "report.txt")
        self.assertEqual(Path(second.destination_path).name, "report (1).txt")
        self.assertEqual(Path(third.destination_path).name, "report (2).txt")

    def test_source_already_in_destination_is_rejected(self):
        source = write_synthetic(self.dest_dir, "already_here.txt", size=10)
        with self.assertRaises(TransferError):
            controlled_copy(str(source), str(self.dest_dir))

    def test_missing_source_is_rejected(self):
        with self.assertRaises(TransferError):
            controlled_copy(str(self.src_dir / "missing.txt"), str(self.dest_dir))

    def test_destination_that_is_a_file_is_rejected(self):
        source = write_synthetic(self.src_dir, "a.txt", size=10)
        blocker = self.root / "not_a_folder"
        blocker.write_bytes(b"x")
        with self.assertRaises(TransferError):
            controlled_copy(str(source), str(blocker))

    def test_failed_copy_leaves_no_partial_or_temporary_file(self):
        source = write_synthetic(self.src_dir, "big.bin", size=4096)
        with mock.patch("usb_sentinel.fileops.os.replace", side_effect=OSError("simulated disk error")):
            with self.assertRaises(TransferError):
                controlled_copy(str(source), str(self.dest_dir))
        self.assertEqual(list(self.dest_dir.iterdir()), [])

    def test_size_mismatch_is_detected_and_cleaned_up(self):
        source = write_synthetic(self.src_dir, "changing.bin", size=100)
        real_stat = Path.stat
        resolved_source = str(source.resolve())
        calls = {"count": 0}
        real = None

        class FakeStat:
            st_size = 500  # claim more bytes than the read loop will produce

            def __getattr__(self, name):
                return getattr(real, name)

        def flaky_stat(path_self, *args, **kwargs):
            nonlocal real
            real = real_stat(path_self, *args, **kwargs)
            if str(path_self) == resolved_source:
                calls["count"] += 1
                if calls["count"] == 2:  # 1st call is is_file(), 2nd is size capture
                    return FakeStat()
            return real

        with mock.patch.object(Path, "stat", flaky_stat):
            with self.assertRaises(TransferError):
                controlled_copy(str(source), str(self.dest_dir))
        self.assertEqual(list(self.dest_dir.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
