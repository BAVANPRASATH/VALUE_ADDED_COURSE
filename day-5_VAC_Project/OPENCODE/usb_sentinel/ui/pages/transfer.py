"""File Transfer page: explicit source selection, classification preview, reason and run."""

from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any

from ...fileops import TransferError
from ...harness import STAGE_ORDER, TransferRequest, TransferResult
from ...models import Classification, DeviceInfo, FileInfo
from ...utils import human_size, local_time
from ..theme import COLORS, LEVEL_COLORS, font, px
from ..widgets import (
    autowrap,
    badge,
    card,
    form_label,
    hline,
    make_button,
    make_entry,
    make_text,
    set_text,
)

_STATE_SYMBOL = {
    "pending": "○",
    "running": "●",
    "done": "●",
    "failed": "×",
    "skipped": "–",
}
_STATE_COLOR = {
    "pending": COLORS["faint"],
    "running": COLORS["accent"],
    "done": COLORS["green"],
    "failed": COLORS["red"],
    "skipped": COLORS["faint"],
}


class TransferPage(tk.Frame):
    def __init__(self, parent: tk.Misc, app: Any):
        super().__init__(parent, bg=COLORS["bg"])
        self.app = app
        self.running = False
        self.file_info: FileInfo | None = None
        self.classification: Classification | None = None
        self._device_map: dict[str, DeviceInfo] = {}
        self._stage_rows: dict[str, tuple[tk.Label, tk.Label, tk.Label, str]] = {}

        self.columnconfigure(0, weight=11, uniform="transfercols")
        self.columnconfigure(1, weight=10, uniform="transfercols")
        self.rowconfigure(0, weight=1)

        self._build_left()
        self._build_right()
        self._reset_checklist()
        self._reset_file_ui()

    # ------------------------------------------------------------------ left side
    def _build_left(self) -> None:
        left = tk.Frame(self, bg=COLORS["bg"])
        left.grid(row=0, column=0, sticky="nsew", padx=(0, px(8)))
        left.columnconfigure(0, weight=1)
        left.rowconfigure(0, weight=1)

        outer, body = card(
            left,
            "Controlled file transfer",
            "Every copy is explicit, reasoned, recorded in the audit log and auditable.",
        )
        outer.grid(row=0, column=0, sticky="nsew")
        body.columnconfigure(0, weight=1)
        body.rowconfigure(20, weight=1)

        # Step 1 - destination ---------------------------------------------------
        form_label(body, "Step 1  -  Destination USB device").grid(row=0, column=0, sticky="ew")
        dest_row = tk.Frame(body, bg=COLORS["surface"])
        dest_row.grid(row=1, column=0, sticky="ew", pady=(px(5), 0))
        self.device_var = tk.StringVar()
        self.device_combo = ttk.Combobox(
            dest_row,
            textvariable=self.device_var,
            state="readonly",
            values=[],
            font=font(10),
        )
        self.device_combo.pack(side="left", fill="x", expand=True)
        self.refresh_btn = make_button(dest_row, "Refresh", lambda: self.refresh_devices(None), kind="secondary")
        self.refresh_btn.pack(side="left", padx=(px(8), 0))
        dest_hint = tk.Label(
            body,
            text="Removable drives appear when connected. The Mock USB folder is always available for demos.",
            bg=COLORS["surface"],
            fg=COLORS["faint"],
            font=font(8),
            anchor="w",
            justify="left",
        )
        dest_hint.grid(row=2, column=0, sticky="ew", pady=(px(4), 0))
        autowrap(dest_hint)

        hline(body).grid(row=3, column=0, sticky="ew", pady=(px(12), px(10)))

        # Step 2 - source file ---------------------------------------------------
        form_label(body, "Step 2  -  Source file (explicit selection)").grid(row=4, column=0, sticky="ew")
        file_row = tk.Frame(body, bg=COLORS["surface"])
        file_row.grid(row=5, column=0, sticky="ew", pady=(px(5), 0))
        self.file_var = tk.StringVar()
        self.file_entry = make_entry(file_row, textvariable=self.file_var, state="readonly", width=20)
        self.file_entry.pack(side="left", fill="x", expand=True)
        self.browse_btn = make_button(file_row, "Browse...", self._browse, kind="secondary")
        self.browse_btn.pack(side="left", padx=(px(8), 0))

        self.meta_label = tk.Label(
            body,
            text="",
            bg=COLORS["surface"],
            fg=COLORS["faint"],
            font=font(8),
            anchor="w",
        )
        self.meta_label.grid(row=6, column=0, sticky="ew", pady=(px(4), 0))

        preview = tk.Frame(body, bg=COLORS["surface_alt"], highlightbackground=COLORS["border_soft"], highlightthickness=1)
        preview.grid(row=7, column=0, sticky="ew", pady=(px(10), 0))
        preview.columnconfigure(1, weight=1)
        tk.Label(
            preview,
            text="CLASSIFICATION PREVIEW",
            bg=COLORS["surface_alt"],
            fg=COLORS["muted"],
            font=font(8, "bold"),
        ).grid(row=0, column=0, sticky="w", padx=(px(12), px(8)), pady=(px(9), 0))
        self.class_badge = tk.Label(
            preview,
            text="  Not classified yet  ",
            bg=COLORS["surface_high"],
            fg=COLORS["muted"],
            font=font(8, "bold"),
        )
        self.class_badge.grid(row=0, column=1, sticky="w", pady=(px(9), 0))
        self.rule_label = tk.Label(
            preview,
            text="",
            bg=COLORS["surface_alt"],
            fg=COLORS["faint"],
            font=font(8),
            anchor="e",
        )
        self.rule_label.grid(row=0, column=2, sticky="e", padx=(px(8), px(12)), pady=(px(9), 0))
        self.explain_label = tk.Label(
            preview,
            text="",
            bg=COLORS["surface_alt"],
            fg=COLORS["muted"],
            font=font(9),
            anchor="w",
            justify="left",
        )
        self.explain_label.grid(row=1, column=0, columnspan=3, sticky="ew", padx=px(12), pady=(px(4), px(10)))
        autowrap(self.explain_label)

        hline(body).grid(row=8, column=0, sticky="ew", pady=(px(12), px(10)))

        # Step 3 - reason --------------------------------------------------------
        form_label(body, "Step 3  -  Transfer reason (required)").grid(row=9, column=0, sticky="ew")
        self.reason_var = tk.StringVar()
        self.reason_combo = ttk.Combobox(
            body,
            textvariable=self.reason_var,
            state="readonly",
            values=[],
            font=font(10),
        )
        self.reason_combo.grid(row=10, column=0, sticky="ew", pady=(px(5), 0))
        reason_hint = tk.Label(
            body,
            text="A predefined reason is mandatory. The transfer is rejected before any copy if it is missing.",
            bg=COLORS["surface"],
            fg=COLORS["faint"],
            font=font(8),
            anchor="w",
            justify="left",
        )
        reason_hint.grid(row=11, column=0, sticky="ew", pady=(px(4), 0))
        autowrap(reason_hint)

        # Execute ----------------------------------------------------------------
        self.run_btn = make_button(body, "Transfer to USB", self._on_run, kind="primary", pady=px(10))
        self.run_btn.grid(row=12, column=0, sticky="ew", pady=(px(14), 0))

        self.status_label = tk.Label(
            body,
            text="Select a destination, choose a file and pick a reason to begin.",
            bg=COLORS["surface"],
            fg=COLORS["muted"],
            font=font(9),
            anchor="w",
            justify="left",
        )
        self.status_label.grid(row=13, column=0, sticky="ew", pady=(px(10), 0))
        autowrap(self.status_label)

        metadata_note = tk.Label(
            body,
            text="Metadata only: file contents are streamed to the destination and are never stored in the audit database.",
            bg=COLORS["surface"],
            fg=COLORS["faint"],
            font=font(8),
            anchor="w",
            justify="left",
        )
        metadata_note.grid(row=14, column=0, sticky="ew", pady=(px(12), 0))
        autowrap(metadata_note)

    # ----------------------------------------------------------------- right side
    def _build_right(self) -> None:
        right = tk.Frame(self, bg=COLORS["bg"])
        right.grid(row=0, column=1, sticky="nsew", padx=(px(8), 0))
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)

        wf_outer, wf_body = card(
            right,
            "Agent harness workflow",
            "Six agents coordinated in a deterministic sequence - no AI decisions.",
        )
        wf_outer.grid(row=0, column=0, sticky="nsew")

        for stage, label in self.app.harness.workflow_steps():
            if " - " in label:
                agent_name, desc = label.split(" - ", 1)
            else:
                agent_name, desc = label, ""
            row = tk.Frame(wf_body, bg=COLORS["surface"])
            row.pack(fill="x", pady=px(3))
            dot = tk.Label(
                row,
                text="○",
                bg=COLORS["surface"],
                fg=COLORS["faint"],
                font=font(11, "bold"),
                width=2,
            )
            dot.pack(side="left", anchor="n")
            text_col = tk.Frame(row, bg=COLORS["surface"])
            text_col.pack(side="left", fill="x", expand=True)
            title = tk.Label(
                text_col,
                text=agent_name,
                bg=COLORS["surface"],
                fg=COLORS["muted"],
                font=font(9, "bold"),
                anchor="w",
            )
            title.pack(fill="x")
            detail = tk.Label(
                text_col,
                text=desc,
                bg=COLORS["surface"],
                fg=COLORS["faint"],
                font=font(8),
                anchor="w",
                justify="left",
            )
            detail.pack(fill="x")
            autowrap(detail)
            self._stage_rows[stage] = (dot, title, detail, desc)

        res_outer, res_body = card(
            right,
            "Last transfer result",
            "What the Audit Agent recorded, including hash-chain links.",
        )
        res_outer.grid(row=1, column=0, sticky="nsew", pady=(px(14), 0))
        res_body.columnconfigure(0, weight=1)
        res_body.rowconfigure(1, weight=1)
        self.result_head = tk.Label(
            res_body,
            text="No transfer attempted yet.",
            bg=COLORS["surface"],
            fg=COLORS["muted"],
            font=font(10, "bold"),
            anchor="w",
            justify="left",
        )
        self.result_head.grid(row=0, column=0, sticky="ew")
        autowrap(self.result_head)
        text_frame, self.result_text = make_text(res_body, height=7, mono=True)
        text_frame.grid(row=1, column=0, sticky="nsew", pady=(px(8), 0))
        set_text(
            self.result_text,
            "The result of the next controlled transfer will appear here:\n"
            "  event ID, sequence number, classification rules, destination path,\n"
            "  transfer status, hash-chain links and any anomaly alerts.",
        )

    # -------------------------------------------------------------------- helpers
    def _set_status(self, text: str, color: str | None = None) -> None:
        self.status_label.configure(text=text, fg=color or COLORS["muted"])

    def _set_result_head(self, text: str, color: str | None = None) -> None:
        self.result_head.configure(text=text, fg=color or COLORS["muted"])

    def _reset_file_ui(self) -> None:
        self.file_info = None
        self.classification = None
        self.file_var.set("")
        self.meta_label.configure(text="No file selected. Use Browse to explicitly choose one file.")
        self.class_badge.configure(
            text="  Not classified yet  ", bg=COLORS["surface_high"], fg=COLORS["muted"]
        )
        self.rule_label.configure(text="")
        self.explain_label.configure(
            text="The Classification Agent assigns a level from the file name and extension using transparent rules."
        )

    def _reset_checklist(self) -> None:
        for stage, (dot, title, detail, desc) in self._stage_rows.items():
            dot.configure(text=_STATE_SYMBOL["pending"], fg=_STATE_COLOR["pending"])
            title.configure(fg=COLORS["muted"])
            detail.configure(text=desc, fg=COLORS["faint"])

    # --------------------------------------------------------------------- events
    def on_show(self) -> None:
        preferred = self.app.state.pop("destination_device_id", None)
        self.refresh_devices(preferred)
        self.reason_combo["values"] = self.app.harness.reason_agent.predefined_reasons()
        if self.reason_var.get() and self.reason_var.get() not in self.reason_combo["values"]:
            self.reason_var.set("")

    def refresh_devices(self, preferred_id: str | None) -> None:
        devices = self.app.harness.list_devices()
        self._device_map = {d.display_name: d for d in devices}
        self.device_combo["values"] = list(self._device_map.keys())

        target: DeviceInfo | None = None
        if preferred_id:
            target = next((d for d in devices if d.device_id == preferred_id), None)
        current = self.device_var.get()
        if target is None and current in self._device_map:
            target = self._device_map[current]
        if target is None:
            target = next((d for d in devices if d.is_mock), devices[0] if devices else None)
        self.device_var.set(target.display_name if target is not None else "")

    def _browse(self) -> None:
        if self.running:
            return
        path = filedialog.askopenfilename(
            parent=self,
            title="Select a file to transfer",
            filetypes=[("All files", "*.*")],
        )
        if path:
            self._load_file(path)

    def _load_file(self, path: str) -> None:
        try:
            info, classification = self.app.harness.preview_classification(path)
        except TransferError as exc:
            messagebox.showerror("File cannot be used", str(exc), parent=self)
            return
        self.file_info = info
        self.classification = classification
        self.file_var.set(info.path)
        modified = local_time(info.modified_utc, "%d %b %Y, %H:%M") if info.modified_utc else "-"
        self.meta_label.configure(text=f"{human_size(info.size)}  |  modified {modified}")
        fg, bg = LEVEL_COLORS.get(classification.level, (COLORS["text"], COLORS["surface_alt"]))
        badge(self.class_badge, classification.level, fg, bg)
        self.rule_label.configure(text="Rules: " + ", ".join(classification.rule_ids))
        self.explain_label.configure(text=classification.explanation)
        self._set_status(
            f"Classified as {classification.level}. Choose a transfer reason, then start the transfer.",
            COLORS["muted"],
        )

    # -------------------------------------------------------------------- workflow
    def _on_progress(self, stage: str, state: str, detail: str = "") -> None:
        row = self._stage_rows.get(stage)
        if row is None:
            return
        dot, title, detail_label, static_desc = row
        color = _STATE_COLOR.get(state, COLORS["faint"])
        dot.configure(text=_STATE_SYMBOL.get(state, "○"), fg=color)
        title_color = {
            "running": COLORS["accent"],
            "done": COLORS["text"],
            "failed": COLORS["red"],
            "skipped": COLORS["faint"],
        }.get(state, COLORS["muted"])
        title.configure(fg=title_color)
        if state == "pending":
            detail_label.configure(text=static_desc, fg=COLORS["faint"])
        elif state == "running":
            detail_label.configure(text="working...", fg=COLORS["accent"])
        elif state == "done":
            detail_label.configure(text=detail or "done", fg=COLORS["green"])
        elif state == "failed":
            detail_label.configure(text=detail or "failed", fg=COLORS["red"])
        else:  # skipped
            detail_label.configure(text=detail or "skipped", fg=COLORS["faint"])
        if state == "failed":
            later = False
            for key in STAGE_ORDER:
                if key == stage:
                    later = True
                    continue
                if later and key in self._stage_rows:
                    d_dot, d_title, d_detail, _ = self._stage_rows[key]
                    d_dot.configure(text=_STATE_SYMBOL["skipped"], fg=COLORS["faint"])
                    d_title.configure(fg=COLORS["faint"])
                    d_detail.configure(text="skipped", fg=COLORS["faint"])
        self.update_idletasks()

    def _on_run(self) -> None:
        if self.running:
            return
        device = self._device_map.get(self.device_var.get())
        if device is None:
            messagebox.showwarning(
                "Destination required",
                "Select a USB destination device first.",
                parent=self,
            )
            return
        if self.file_info is None or not self.file_var.get().strip():
            messagebox.showwarning(
                "Select a file",
                "Choose the file you want to transfer using the Browse button.",
                parent=self,
            )
            return
        reason = self.reason_var.get().strip()
        if not reason:
            messagebox.showwarning(
                "Reason required",
                "Select a transfer reason. A valid reason is required before a file can be copied.",
                parent=self,
            )
            return

        self.running = True
        self.run_btn.configure(state="disabled", text="Running agent workflow...")
        self.browse_btn.configure(state="disabled")
        self.refresh_btn.configure(state="disabled")
        self._reset_checklist()
        self._set_result_head("Transfer in progress...", COLORS["accent"])
        set_text(self.result_text, "Waiting for the Agent Harness to finish the controlled workflow...")
        self._set_status("Executing controlled workflow...", COLORS["accent"])
        self.update_idletasks()
        try:
            result = self.app.harness.execute_transfer(
                TransferRequest(source_path=self.file_var.get(), device=device, reason=reason),
                progress=self._on_progress,
            )
        finally:
            self.running = False
            for button, text in (
                (self.run_btn, "Transfer to USB"),
                (self.browse_btn, "Browse..."),
                (self.refresh_btn, "Refresh"),
            ):
                button.configure(state="normal", text=text)
                button.configure(bg=getattr(button, "_normal_bg", None) or button["bg"])
        self._show_result(result)

    def _show_result(self, result: TransferResult) -> None:
        event = result.event
        reasons = self.app.harness.reason_agent.predefined_reasons()
        chosen_reason = self.reason_var.get().strip() or "(none selected)"

        if result.ok:
            self._set_result_head(
                f"Transfer complete - audit event #{event.seq} recorded and hash-chained.",
                COLORS["green"],
            )
            if result.alerts:
                self._set_status(
                    f"Transfer complete. {len(result.alerts)} anomaly alert(s) raised for review (not blocked).",
                    COLORS["amber"],
                )
            else:
                self._set_status("Transfer complete. Audit event recorded; no anomalies detected.", COLORS["green"])
            outcome_line = "COMPLETED"
        elif event is not None:
            self._set_result_head(
                f"Transfer failed at the {result.stage} stage - event #{event.seq} recorded as FAILED.",
                COLORS["red"],
            )
            self._set_status(result.message, COLORS["red"])
            outcome_line = f"FAILED - {event.failure_reason or result.message}"
        else:
            self._set_result_head(
                f"Transfer rejected at the {result.stage} stage - nothing was copied or recorded.",
                COLORS["red"],
            )
            self._set_status(result.message, COLORS["red"])
            outcome_line = "REJECTED (no audit event)"

        lines: list[str] = []
        if result.file is not None:
            lines.append(f"File           : {result.file.name}  ({human_size(result.file.size)})")
        if result.classification is not None:
            lines.append(
                f"Classification : {result.classification.level}   rules: {', '.join(result.classification.rule_ids)}"
            )
        lines.append(f"Reason         : {chosen_reason if chosen_reason in reasons else chosen_reason}")
        lines.append(f"Status         : {outcome_line}")
        lines.append("")
        if event is not None:
            lines.append(f"Event ID       : {event.event_id}")
            lines.append(f"Sequence       : #{event.seq}")
            lines.append(
                f"Timestamp      : {local_time(event.timestamp_utc)}  (UTC {event.timestamp_utc})"
            )
            lines.append(f"Destination    : {event.destination_device}   [{event.device_id}]")
            lines.append(f"Copied to      : {event.destination_path or '-'}")
            lines.append(f"Previous hash  : {event.prev_hash}")
            lines.append(f"Record hash    : {event.record_hash}")
        else:
            lines.append(result.message)
        lines.append("")
        if result.ok:
            if result.alerts:
                lines.append("Anomaly alerts raised (for review, not blocking):")
                for alert in result.alerts:
                    lines.append(f"  - [{alert.severity}] {alert.alert_type}: {alert.message}")
            elif result.anomaly_error:
                lines.append(f"Anomaly evaluation error: {result.anomaly_error}")
            else:
                lines.append("Anomaly alerts  : none - transfer patterns within thresholds.")
        elif event is not None:
            lines.append("Anomaly evaluation skipped for failed transfers.")
        set_text(self.result_text, "\n".join(lines))
