"""Audit Logs page: searchable, filterable history with record detail."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Any

from ...models import AuditEvent
from ...utils import human_size, local_time
from ..theme import COLORS, font, px
from ..widgets import card, make_button, make_entry, make_text, make_tree, set_text


def format_event_detail(event: AuditEvent) -> str:
    lines = [
        f"Event ID        : {event.event_id}",
        f"Sequence        : #{event.seq}",
        f"Timestamp       : {local_time(event.timestamp_utc)}  (UTC {event.timestamp_utc})",
        f"Windows user    : {event.username}",
        f"File name       : {event.file_name}",
        f"File size       : {human_size(event.file_size)}  ({event.file_size} bytes)",
        f"Classification  : {event.classification}   rules: {', '.join(event.classification_rules)}",
        f"Reason          : {event.reason}",
        f"Transfer status : {event.transfer_status}"
        + (f"   failure: {event.failure_reason}" if event.failure_reason else ""),
        f"Source path     : {event.source_path}",
        f"Destination     : {event.destination_device}   [{event.device_id}]",
        f"Copied to       : {event.destination_path or '(no file copied)'}",
        "",
        f"Previous hash   : {event.prev_hash}",
        f"Record hash     : {event.record_hash}",
    ]
    return "\n".join(lines)


class AuditLogsPage(tk.Frame):
    def __init__(self, parent: tk.Misc, app: Any):
        super().__init__(parent, bg=COLORS["bg"])
        self.app = app
        self._events: list[AuditEvent] = []
        self._by_iid: dict[str, AuditEvent] = {}
        self._loading = False
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        self.rowconfigure(2, weight=0)

        # ---- toolbar -----------------------------------------------------------
        self.search_var = tk.StringVar()
        self.status_var = tk.StringVar(value="All statuses")
        self.search_var.trace_add("write", lambda *_: self._apply_filter())

        outer, body = card(self, None, pad=px(12))
        outer.grid(row=0, column=0, sticky="ew")
        tk.Label(body, text="SEARCH", bg=COLORS["surface"], fg=COLORS["muted"], font=font(8, "bold")).pack(
            side="left", padx=(px(4), px(8))
        )
        self.search_entry = make_entry(body, textvariable=self.search_var, width=34)
        self.search_entry.pack(side="left")
        tk.Label(body, text="STATUS", bg=COLORS["surface"], fg=COLORS["muted"], font=font(8, "bold")).pack(
            side="left", padx=(px(16), px(8))
        )
        self.status_combo = ttk.Combobox(
            body,
            textvariable=self.status_var,
            values=["All statuses", "COMPLETED", "FAILED"],
            state="readonly",
            width=14,
            font=font(9),
        )
        self.status_combo.pack(side="left")
        self.status_combo.bind("<<ComboboxSelected>>", lambda _e: self._apply_filter())
        self.refresh_btn = make_button(body, "Refresh", self.refresh, kind="secondary")
        self.refresh_btn.pack(side="right")
        self.count_label = tk.Label(body, text="", bg=COLORS["surface"], fg=COLORS["muted"], font=font(9))
        self.count_label.pack(side="right", padx=(0, px(14)))

        # ---- events table ------------------------------------------------------
        table_outer, table_body = card(
            self,
            "Transfer history",
            "Append-only metadata records. File contents are never stored in this database.",
        )
        table_outer.grid(row=1, column=0, sticky="nsew", pady=(px(14), 0))
        tree_frame, self.tree = make_tree(
            table_body,
            [
                ("seq", "SEQ", 40, "center", False),
                ("time", "TIMESTAMP", 138, "w", False),
                ("user", "USER", 78, "w", False),
                ("file", "FILE", 170, "w", True),
                ("cls", "CLASS", 88, "center", False),
                ("size", "SIZE", 68, "e", False),
                ("device", "DEVICE", 176, "w", False),
                ("reason", "REASON", 110, "w", False),
                ("status", "STATUS", 88, "center", False),
            ],
            height=8,
        )
        tree_frame.pack(fill="both", expand=True)
        self.tree.tag_configure("completed", foreground=COLORS["text"])
        self.tree.tag_configure("failed", foreground="#fda4af")
        self.tree.tag_configure("empty", foreground=COLORS["faint"])
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        # ---- detail panel ------------------------------------------------------
        detail_outer, detail_body = card(
            self, "Record detail", "Select a row above to inspect every recorded metadata field and hash."
        )
        detail_outer.grid(row=2, column=0, sticky="ew", pady=(px(14), 0))
        text_frame, self.detail_text = make_text(detail_body, height=12, mono=True)
        text_frame.pack(fill="both", expand=True)
        set_text(
            self.detail_text,
            "Select a record to view its full metadata.\n\n"
            "Windows user, file name, source path, destination device and identifier,\n"
            "file size, classification, reason, status and SHA-256 hash-chain links.",
        )

    # ------------------------------------------------------------------ lifecycle
    def on_show(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        self._events = self.app.harness.audit_agent.list_events()
        self._apply_filter()

    def _apply_filter(self) -> None:
        query = self.search_var.get().strip().lower()
        status_filter = self.status_var.get()
        events = self._events
        if status_filter in ("COMPLETED", "FAILED"):
            events = [e for e in events if e.transfer_status == status_filter]
        if query:
            events = [e for e in events if query in self._search_blob(e)]

        previous = self.tree.selection()[0] if self.tree.selection() else None
        self._loading = True
        try:
            self.tree.delete(*self.tree.get_children())
            self._by_iid = {}
            if not events:
                self.tree.insert(
                    "",
                    "end",
                    iid="__empty__",
                    values=("-", "No matching records", "", "Controlled transfers will appear here.", "", "", "", "", ""),
                    tags=("empty",),
                )
                set_text(self.detail_text, "No audit records match the current search or status filter.")
            for event in events:
                iid = f"ev-{event.seq}"
                self._by_iid[iid] = event
                self.tree.insert(
                    "",
                    "end",
                    iid=iid,
                    values=(
                        event.seq,
                        local_time(event.timestamp_utc, "%d %b %Y, %H:%M:%S"),
                        event.username,
                        event.file_name,
                        event.classification,
                        human_size(event.file_size),
                        event.destination_device,
                        event.reason,
                        event.transfer_status,
                    ),
                    tags=("completed" if event.transfer_status == "COMPLETED" else "failed",),
                )
            self.count_label.configure(text=f"Showing {len(events)} of {len(self._events)} event(s)")
            if previous in self._by_iid:
                self.tree.selection_set(previous)
                self.tree.focus(previous)
                set_text(self.detail_text, format_event_detail(self._by_iid[previous]))
            elif self._by_iid:
                first = next(iter(self._by_iid))
                self.tree.selection_set(first)
                self.tree.focus(first)
                set_text(self.detail_text, format_event_detail(self._by_iid[first]))
        finally:
            self._loading = False

    @staticmethod
    def _search_blob(event: AuditEvent) -> str:
        return " ".join(
            [
                event.event_id,
                str(event.seq),
                event.timestamp_utc,
                local_time(event.timestamp_utc),
                event.username,
                event.file_name,
                event.source_path,
                event.destination_device,
                event.device_id,
                event.destination_path,
                event.classification,
                " ".join(event.classification_rules),
                event.reason,
                event.transfer_status,
                event.failure_reason or "",
            ]
        ).lower()

    def _on_select(self, _event: Any = None) -> None:
        if self._loading:
            return
        selection = self.tree.selection()
        if not selection:
            return
        event = self._by_iid.get(selection[0])
        if event is not None:
            set_text(self.detail_text, format_event_detail(event))
