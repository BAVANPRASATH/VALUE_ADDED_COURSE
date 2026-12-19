"""USB Devices page: detected removable drives and the mock USB destination."""

from __future__ import annotations

import os
import subprocess
import tkinter as tk
from tkinter import messagebox
from typing import Any

from ...models import DeviceInfo
from ...utils import human_size
from ..theme import COLORS, font, px
from ..widgets import autowrap, card, make_button, make_tree


def open_folder(path: str) -> None:
    try:
        if os.name == "nt":
            os.startfile(path)  # type: ignore[attr-defined]
        elif os.name == "posix":
            subprocess.Popen(["xdg-open", path])
        else:  # pragma: no cover
            raise OSError("Opening folders is not supported on this platform.")
    except Exception as exc:
        messagebox.showerror("Cannot open folder", str(exc))


class DevicesPage(tk.Frame):
    def __init__(self, parent: tk.Misc, app: Any):
        super().__init__(parent, bg=COLORS["bg"])
        self.app = app
        self._devices: dict[str, DeviceInfo] = {}
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        # ---- explanatory banner ------------------------------------------------
        banner = tk.Frame(
            self,
            bg=COLORS["accent_soft"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        banner.grid(row=0, column=0, sticky="ew")
        strip = tk.Frame(banner, bg=COLORS["accent"], width=px(4))
        strip.pack(side="left", fill="y")
        inner = tk.Frame(banner, bg=COLORS["accent_soft"])
        inner.pack(side="left", fill="both", expand=True, padx=px(16), pady=px(12))
        tk.Label(
            inner,
            text="REMOVABLE DRIVE DETECTION",
            bg=COLORS["accent_soft"],
            fg=COLORS["accent"],
            font=font(8, "bold"),
            anchor="w",
        ).pack(fill="x")
        note = tk.Label(
            inner,
            text=(
                "Windows removable drives are enumerated through drive-type detection and listed below "
                "when media is inserted. The Mock USB destination is a local folder that is always "
                "available for safe demonstrations. Only a drive you explicitly select here and on the "
                "File Transfer page is used - no folder is scanned automatically."
            ),
            bg=COLORS["accent_soft"],
            fg=COLORS["text"],
            font=font(9),
            justify="left",
            anchor="w",
        )
        note.pack(fill="x", pady=(3, 0))
        autowrap(note)

        # ---- toolbar -----------------------------------------------------------
        toolbar = tk.Frame(self, bg=COLORS["bg"])
        toolbar.grid(row=1, column=0, sticky="ew", pady=(px(14), px(10)))
        self.refresh_btn = make_button(toolbar, "Refresh devices", self.refresh, kind="secondary")
        self.refresh_btn.pack(side="left")
        self.folder_btn = make_button(toolbar, "Open mock USB folder", self._open_mock, kind="secondary")
        self.folder_btn.pack(side="left", padx=(px(8), 0))
        self.use_btn = make_button(toolbar, "Use selected as destination", self._use_selected, kind="primary")
        self.use_btn.pack(side="right")
        self.count_label = tk.Label(
            toolbar, text="", bg=COLORS["bg"], fg=COLORS["muted"], font=font(9)
        )
        self.count_label.pack(side="right", padx=(0, px(12)))

        # ---- device table ------------------------------------------------------
        outer, body = card(self, "Available destinations", "Real removable drives are shown when detected; the mock folder is always listed.")
        outer.grid(row=2, column=0, sticky="nsew")
        tree_frame, self.tree = make_tree(
            body,
            [
                ("device", "DEVICE", 172, "w", True),
                ("drive", "DRIVE", 56, "center", False),
                ("kind", "TYPE", 112, "center", False),
                ("device_id", "DEVICE IDENTIFIER", 132, "center", False),
                ("fs", "FILE SYSTEM", 88, "center", False),
                ("total", "CAPACITY", 84, "e", False),
                ("free", "FREE", 82, "e", False),
                ("path", "PATH", 190, "w", True),
            ],
            height=8,
        )
        tree_frame.pack(fill="both", expand=True)
        self.tree.tag_configure("mock", foreground="#c4b5fd")
        self.tree.tag_configure("real", foreground="#a7f3d0")
        self.tree.tag_configure("empty", foreground=COLORS["faint"])
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Double-1>", lambda _e: self._use_selected())

        self.detail_label = tk.Label(
            self,
            text="Select a destination to see its details.",
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=font(9),
            anchor="w",
            justify="left",
        )
        self.detail_label.grid(row=3, column=0, sticky="ew", pady=(px(10), 0))
        autowrap(self.detail_label)

    # ------------------------------------------------------------------ actions
    def on_show(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        previous = self.tree.selection()[0] if self.tree.selection() else None
        devices = self.app.harness.list_devices()
        self._devices = {d.device_id: d for d in devices}

        self.tree.delete(*self.tree.get_children())
        for device in devices:
            self.tree.insert(
                "",
                "end",
                iid=device.device_id,
                values=(
                    device.label,
                    device.drive_letter,
                    device.kind,
                    device.device_id,
                    device.filesystem,
                    human_size(device.total_bytes) if device.total_bytes else "-",
                    human_size(device.free_bytes) if device.free_bytes else "-",
                    device.path,
                ),
                tags=("mock" if device.is_mock else "real",),
            )

        real = sum(1 for d in devices if not d.is_mock)
        self.count_label.configure(text=f"{real} removable drive(s) + {len(devices) - real} mock destination")
        self._set_detail(None)

        if not devices:
            return
        target = previous if previous in self._devices else None
        if target is None:
            mock = next((d for d in devices if d.is_mock), None)
            target = mock.device_id if mock else devices[0].device_id
        self.tree.selection_set(target)
        self.tree.focus(target)
        self._set_detail(self._devices.get(target))

    def _on_select(self, _event: Any = None) -> None:
        selection = self.tree.selection()
        self._set_detail(self._devices.get(selection[0]) if selection else None)

    def _set_detail(self, device: DeviceInfo | None) -> None:
        if device is None:
            self.detail_label.configure(text="Select a destination to see its details.")
            return
        kind = "Mock USB folder (demo destination)" if device.is_mock else "Removable drive"
        self.detail_label.configure(
            text=(
                f"{device.label}  |  {kind}  |  {device.drive_letter}  |  {device.device_id}  |  "
                f"{device.filesystem}  |  {device.path}"
            )
        )

    def _open_mock(self) -> None:
        mock = self.app.harness.device_agent.mock_device()
        open_folder(mock.path)

    def _use_selected(self) -> None:
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo(
                "No destination selected",
                "Select a USB destination in the list first.",
                parent=self,
            )
            return
        device_id = selection[0]
        if device_id not in self._devices:
            self.refresh()
            return
        self.app.state["destination_device_id"] = device_id
        self.app.show_page("transfer")
