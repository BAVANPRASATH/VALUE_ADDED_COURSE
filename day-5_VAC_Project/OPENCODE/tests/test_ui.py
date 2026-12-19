"""GUI smoke and workflow tests using a real Tk window."""

from __future__ import annotations

import unittest
from unittest import mock

from usb_sentinel.config import Settings
from usb_sentinel.ui.app import PAGES, SentinelApp
from tests.support import FixedClock, make_home, write_synthetic

PATCH = "usb_sentinel.ui.pages"


class UiTestBase(unittest.TestCase):
    def make_app(self, **anomaly_overrides) -> SentinelApp:
        settings = Settings.load(make_home(self))
        settings.anomaly.off_hours_enabled = False
        for key, value in anomaly_overrides.items():
            setattr(settings.anomaly, key, value)
        app = SentinelApp(settings)
        app.update()
        self.addCleanup(self._destroy, app)
        return app

    @staticmethod
    def _destroy(app: SentinelApp) -> None:
        try:
            app.destroy()
        except Exception:
            pass

    def patch_dialogs(self):
        """Make any unexpected message box fail the test instead of blocking it."""
        return (
            mock.patch(f"{PATCH}.transfer.messagebox.showwarning"),
            mock.patch(f"{PATCH}.transfer.messagebox.showerror"),
            mock.patch(f"{PATCH}.transfer.messagebox.showinfo"),
            mock.patch(f"{PATCH}.devices.messagebox.showinfo"),
            mock.patch(f"{PATCH}.devices.messagebox.showerror"),
        )


class NavigationTests(UiTestBase):
    def test_every_page_renders_and_navigates(self):
        app = self.make_app()
        self.assertEqual(app.current_page, "dashboard")
        for key, title, _glyph, _subtitle in PAGES:
            app.show_page(key)
            app.update()
            self.assertEqual(app.current_page, key)
            self.assertEqual(app.title_label.cget("text"), title)
            self.assertTrue(app._pages[key].winfo_ismapped(), f"page {key} is not mapped")
            self.assertTrue(app._nav_buttons[key].active)
        self.assertEqual(app._pages["integrity"].last_report is not None, True)
        self.assertTrue(app._pages["integrity"].last_report.valid)

    def test_devices_page_lists_mock_and_sets_destination(self):
        app = self.make_app()
        app.show_page("devices")
        app.update()
        devices_page = app._pages["devices"]
        rows = devices_page.tree.get_children()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0], "MOCK-USB-0001")
        devices_page._use_selected()
        app.update()
        self.assertEqual(app.current_page, "transfer")
        transfer_page = app._pages["transfer"]
        self.assertIn("Mock USB", transfer_page.device_var.get())
        self.assertEqual(transfer_page.device_combo.get(), transfer_page.device_var.get())


class TransferUiTests(UiTestBase):
    def _prepare_transfer(self, app, size=4096, name="Internal_Exam_Schedule.pdf"):
        source = write_synthetic(app.settings.home / "synthetic", name, size=size)
        app.show_page("devices")
        app.update()
        app._pages["devices"]._use_selected()
        app.update()
        page = app._pages["transfer"]
        page._load_file(str(source))
        app.update()
        return source, page

    def test_full_transfer_updates_classification_checklist_dashboard_and_integrity(self):
        app = self.make_app(large_transfer_bytes=1024)
        patches = self.patch_dialogs()
        mocks = [p.start() for p in patches]
        self.addCleanup(lambda: [p.stop() for p in patches])

        _source, page = self._prepare_transfer(app)
        self.assertEqual(page.class_badge.cget("text").strip(), "Confidential")
        self.assertIn("R-EXAM", page.rule_label.cget("text"))
        self.assertIn("Examination material", page.explain_label.cget("text"))

        page.reason_var.set("Academic Work")
        page._on_run()
        app.update()

        for dialog in mocks:
            dialog.assert_not_called()

        self.assertIn("Transfer complete", page.result_head.cget("text"))
        self.assertIn("#1", page.result_head.cget("text"))
        self.assertIn("COMPLETED", page.result_text.get("1.0", "end"))
        self.assertIn("LARGE_TRANSFER", page.result_text.get("1.0", "end"))
        self.assertIn("Hash", page.result_text.get("1.0", "end") + "Hash")
        self.assertIn("Record hash", page.result_text.get("1.0", "end"))
        for stage, (dot, _title, detail, _desc) in page._stage_rows.items():
            self.assertEqual(dot.cget("text"), "●", f"{stage} not marked done")
            self.assertTrue(detail.cget("text"), f"{stage} has no detail")
        self.assertEqual(app.harness.audit_agent.event_count(), 1)
        event = app.harness.audit_agent.list_events()[0]
        self.assertEqual(event.classification, "Confidential")
        self.assertEqual(event.reason, "Academic Work")
        self.assertEqual(event.transfer_status, "COMPLETED")
        self.assertTrue((app.settings.mock_usb_dir / "Internal_Exam_Schedule.pdf").exists())

        # Dashboard reflects the transfer and the alert.
        app.show_page("dashboard")
        app.update()
        dash = app._pages["dashboard"]
        self.assertEqual(dash.card_total.value_label.cget("text"), "1")
        self.assertEqual(dash.card_ok.value_label.cget("text"), "1")
        self.assertEqual(dash.card_flagged.value_label.cget("text"), "1")
        self.assertEqual(dash.card_devices.value_label.cget("text"), "1")
        self.assertEqual(dash.tree.get_children(), ("ev-1",))
        self.assertIn("LARGE_TRANSFER", dash.alert_text.get("1.0", "end"))

        # Audit logs page lists the event and filters work.
        app.show_page("audit")
        app.update()
        logs = app._pages["audit"]
        self.assertEqual(logs.tree.get_children(), ("ev-1",))
        self.assertIn(event.event_id, logs.detail_text.get("1.0", "end"))
        logs.search_var.set("no-such-file-xyz")
        app.update()
        self.assertEqual(logs.tree.get_children(), ("__empty__",))
        logs.search_var.set("exam_schedule")
        app.update()
        self.assertEqual(logs.tree.get_children(), ("ev-1",))
        logs.search_var.set("")
        logs.status_var.set("FAILED")
        logs._apply_filter()
        self.assertEqual(logs.tree.get_children(), ("__empty__",))
        logs.status_var.set("All statuses")
        logs._apply_filter()
        self.assertEqual(logs.tree.get_children(), ("ev-1",))

        # Security monitoring page shows the alert.
        app.show_page("monitoring")
        app.update()
        monitor = app._pages["monitoring"]
        self.assertEqual(monitor.card_total.value_label.cget("text"), "1")
        self.assertEqual(monitor.card_medium.value_label.cget("text"), "1")
        rows = monitor.tree.get_children()
        self.assertEqual(len(rows), 1)
        self.assertIn("LARGE_TRANSFER", monitor.detail_text.get("1.0", "end"))
        self.assertIn("Large transfer", monitor.config_text.get("1.0", "end"))

        # Integrity page verifies the chain.
        app.show_page("integrity")
        app.update()
        integrity = app._pages["integrity"]
        self.assertTrue(integrity.last_report.valid)
        self.assertEqual(integrity.last_report.events_checked, 1)
        self.assertEqual(integrity.status_label.cget("text"), "AUDIT LOG INTACT")
        self.assertEqual(integrity.tree.get_children(), ("seq-1",))
        self.assertIn("OK", integrity.tree.item("seq-1", "values"))

    def test_missing_reason_shows_warning_and_records_nothing(self):
        app = self.make_app()
        with mock.patch(f"{PATCH}.transfer.messagebox.showwarning") as warn, \
             mock.patch(f"{PATCH}.transfer.messagebox.showerror") as err, \
             mock.patch(f"{PATCH}.transfer.messagebox.showinfo"):
            _source, page = self._prepare_transfer(app)
            page.reason_var.set("")
            page._on_run()
            app.update()
            warn.assert_called_once()
            self.assertIn("Reason required", warn.call_args.args[0])
            err.assert_not_called()
        self.assertEqual(app.harness.audit_agent.event_count(), 0)
        self.assertEqual(list(app.settings.mock_usb_dir.iterdir()), [])
        self.assertNotIn("Transfer complete", page.result_head.cget("text"))
        self.assertTrue(str(page.run_btn["state"]) == "normal")

    def test_missing_file_selection_shows_warning(self):
        app = self.make_app()
        with mock.patch(f"{PATCH}.transfer.messagebox.showwarning") as warn:
            app.show_page("transfer")
            app.update()
            page = app._pages["transfer"]
            page.reason_var.set("Academic Work")
            page._on_run()
            app.update()
            warn.assert_called_once()
            self.assertIn("Select a file", warn.call_args.args[0])
        self.assertEqual(app.harness.audit_agent.event_count(), 0)

    def test_invalid_scanned_file_is_rejected_with_error_dialog(self):
        app = self.make_app()
        with mock.patch(f"{PATCH}.transfer.messagebox.showerror") as err:
            app.show_page("transfer")
            app.update()
            page = app._pages["transfer"]
            page._load_file(str(app.settings.home / "does-not-exist.pdf"))
            app.update()
            err.assert_called_once()
            self.assertIn("cannot be used", err.call_args.args[0].lower())
        self.assertIsNone(page.file_info)

    def test_second_transfer_is_recorded_as_sequence_two(self):
        app = self.make_app()
        with mock.patch(f"{PATCH}.transfer.messagebox.showwarning") as warn:
            _source, page = self._prepare_transfer(app)
            page.reason_var.set("Academic Work")
            page._on_run()
            app.update()
            page._on_run()
            app.update()
            warn.assert_not_called()
        self.assertEqual(app.harness.audit_agent.event_count(), 2)
        self.assertIn("#2", page.result_head.cget("text"))
        files = sorted(p.name for p in app.settings.mock_usb_dir.iterdir())
        self.assertEqual(files, ["Internal_Exam_Schedule (1).pdf", "Internal_Exam_Schedule.pdf"])
        app.show_page("integrity")
        app.update()
        self.assertTrue(app._pages["integrity"].last_report.valid)
        self.assertEqual(app._pages["integrity"].last_report.events_checked, 2)

    def test_integrity_page_detects_out_of_band_tampering(self):
        app = self.make_app()
        with mock.patch(f"{PATCH}.transfer.messagebox.showwarning"):
            _source, page = self._prepare_transfer(app)
            page.reason_var.set("Official Work")
            page._on_run()
            app.update()
        import sqlite3

        conn = sqlite3.connect(str(app.settings.db_path))
        try:
            conn.executescript(
                "DROP TRIGGER events_no_update; "
                "UPDATE events SET reason = 'Tampered Reason' WHERE seq = 1;"
            )
            conn.commit()
        finally:
            conn.close()
        app.show_page("integrity")
        app.update()
        integrity = app._pages["integrity"]
        self.assertFalse(integrity.last_report.valid)
        self.assertEqual(integrity.status_label.cget("text"), "INTEGRITY ISSUE DETECTED")
        self.assertIn("MODIFIED_RECORD", integrity.issues_text.get("1.0", "end"))
        values = integrity.tree.item("seq-1", "values")
        self.assertIn("MODIFIED_RECORD", values[-1])


class ScalingTests(unittest.TestCase):
    """Display-scale selection for the fixed-pixel layout."""

    class _FakeInterpreter:
        def __init__(self, scale: float):
            self.scale = scale
            self.calls: list[tuple[object, ...]] = []

        def call(self, *args: object) -> object:
            self.calls.append(args)
            if len(args) == 2:  # query: ("tk", "scaling")
                return self.scale
            if len(args) == 3:  # set: ("tk", "scaling", value)
                self.scale = float(args[2])  # type: ignore[arg-type]
                return ""
            return ""

    class _FakeRoot:
        def __init__(self, raw_scale: float, width: int, height: int):
            # Tk reports pixels-per-point; 96 dpi = 1.3333 px per point.
            self.tk = ScalingTests._FakeInterpreter(raw_scale * 96.0 / 72.0)
            self._width = width
            self._height = height

        def winfo_screenwidth(self) -> int:
            return self._width

        def winfo_screenheight(self) -> int:
            return self._height

    def setUp(self) -> None:
        from usb_sentinel.ui import theme

        self.theme = theme
        self._saved_scale = theme.SCALE
        self.addCleanup(setattr, theme, "SCALE", self._saved_scale)

    def test_high_dpi_is_used_when_design_window_fits(self) -> None:
        root = self._FakeRoot(raw_scale=1.5, width=3000, height=2000)
        scale = self.theme.configure_scaling(root)  # type: ignore[arg-type]
        self.assertEqual(scale, 1.5)
        self.assertEqual(self.theme.SCALE, 1.5)
        self.assertEqual(self.theme.px(100), 150)
        # Tk point scaling is set to 1.5 x 96 dpi.
        self.assertAlmostEqual(root.tk.scale, 2.0)

    def test_limited_resolution_falls_back_to_100_percent(self) -> None:
        # 16:10 laptop at 150 %: the 1340x870 design window cannot fit at 1.5x.
        root = self._FakeRoot(raw_scale=1.5, width=1920, height=1200)
        scale = self.theme.configure_scaling(root)  # type: ignore[arg-type]
        self.assertEqual(scale, 1.0)
        self.assertEqual(self.theme.SCALE, 1.0)
        self.assertEqual(self.theme.px(100), 100)
        self.assertAlmostEqual(root.tk.scale, 96.0 / 72.0)

    def test_low_dpi_never_scales_below_100_percent(self) -> None:
        root = self._FakeRoot(raw_scale=0.8, width=1280, height=800)
        scale = self.theme.configure_scaling(root)  # type: ignore[arg-type]
        self.assertEqual(scale, 1.0)

    def test_very_large_display_scale_is_capped(self) -> None:
        root = self._FakeRoot(raw_scale=3.0, width=8000, height=6000)
        scale = self.theme.configure_scaling(root)  # type: ignore[arg-type]
        self.assertEqual(scale, 2.0)
        self.assertEqual(self.theme.px(10), 20)


if __name__ == "__main__":
    unittest.main()
