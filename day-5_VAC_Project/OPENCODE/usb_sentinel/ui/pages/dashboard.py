"""Dashboard page: summary cards, recent transfers and recent alerts."""

from __future__ import annotations

import tkinter as tk
from typing import Any

from ...utils import human_size, local_time
from ..theme import COLORS, FONT, font, px
from ..widgets import StatCard, card, make_text, make_tree, set_text


class DashboardPage(tk.Frame):
    def __init__(self, parent: tk.Misc, app: Any):
        super().__init__(parent, bg=COLORS["bg"])
        self.app = app
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        cards = tk.Frame(self, bg=COLORS["bg"])
        cards.grid(row=0, column=0, sticky="ew")
        for col in range(4):
            cards.columnconfigure(col, weight=1, uniform="dashcards")

        self.card_total = StatCard(cards, "Total transfers", COLORS["accent"], "0", "No events recorded yet")
        self.card_total.grid(row=0, column=0, sticky="nsew", padx=(0, px(8)))
        self.card_ok = StatCard(cards, "Successful transfers", COLORS["green"], "0", "0 failed")
        self.card_ok.grid(row=0, column=1, sticky="nsew", padx=px(8))
        self.card_flagged = StatCard(cards, "Flagged activities", COLORS["amber"], "0", "0 anomaly alerts")
        self.card_flagged.grid(row=0, column=2, sticky="nsew", padx=px(8))
        self.card_devices = StatCard(cards, "Connected USB devices", COLORS["purple"], "0", "0 removable + mock")
        self.card_devices.grid(row=0, column=3, sticky="nsew", padx=(px(8), 0))

        bottom = tk.Frame(self, bg=COLORS["bg"])
        bottom.grid(row=1, column=0, sticky="nsew", pady=(px(16), 0))
        bottom.columnconfigure(0, weight=3, uniform="dashcols")
        bottom.columnconfigure(1, weight=2, uniform="dashcols")
        bottom.rowconfigure(0, weight=1)

        recent_outer, recent_body = card(
            bottom,
            "Recent transfers",
            "Latest controlled transfer attempts recorded in the audit log.",
        )
        recent_outer.grid(row=0, column=0, sticky="nsew", padx=(0, px(8)))
        tree_frame, self.tree = make_tree(
            recent_body,
            [
                ("seq", "#", 44, "center", False),
                ("time", "TIME", 138, "w", False),
                ("file", "FILE", 200, "w", True),
                ("cls", "CLASS", 96, "center", False),
                ("size", "SIZE", 76, "e", False),
                ("status", "STATUS", 98, "center", False),
            ],
            height=8,
        )
        tree_frame.pack(fill="both", expand=True)
        self.tree.tag_configure("completed", foreground="#a7f3d0")
        self.tree.tag_configure("failed", foreground="#fda4af")
        self.tree.tag_configure("empty", foreground=COLORS["faint"])

        alerts_outer, alerts_body = card(
            bottom,
            "Recent anomaly alerts",
            "Flags for administrator review. Alerts never block a transfer.",
        )
        alerts_outer.grid(row=0, column=1, sticky="nsew", padx=(px(8), 0))
        text_frame, self.alert_text = make_text(alerts_body, height=8, mono=False)
        text_frame.pack(fill="both", expand=True)
        self.alert_text.tag_configure("head", foreground=COLORS["text"], font=font(9, "bold"))
        self.alert_text.tag_configure("HIGH", foreground=COLORS["red"], font=font(9, "bold"))
        self.alert_text.tag_configure("MEDIUM", foreground=COLORS["amber"], font=font(9, "bold"))
        self.alert_text.tag_configure("LOW", foreground=COLORS["blue"], font=font(9, "bold"))
        self.alert_text.tag_configure("muted", foreground=COLORS["muted"], font=font(8))
        self.alert_text.tag_configure("body", foreground=COLORS["text"], font=font(9))
        self.alert_text.tag_configure("faint", foreground=COLORS["faint"], font=font(9))

    def on_show(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        harness = self.app.harness
        summary = harness.audit_agent.summary()
        anomalies = harness.anomaly_agent.summary()
        devices = harness.list_devices()
        real_devices = sum(1 for d in devices if not d.is_mock)
        mock_devices = len(devices) - real_devices

        self.card_total.set(
            summary["total"],
            f"Last event: #{summary['last_seq']}" if summary["last_seq"] else "No events recorded yet",
        )
        self.card_ok.set(
            summary["completed"],
            f"{summary['failed']} failed attempt(s)",
            COLORS["green"] if summary["completed"] else None,
        )
        flagged = summary["flagged_events"]
        self.card_flagged.set(
            flagged,
            f"{summary['alerts']} alert(s) raised",
            COLORS["amber"] if flagged else None,
        )
        self.card_devices.set(
            len(devices),
            f"{real_devices} removable + {mock_devices} mock",
        )

        # ---- recent transfers -------------------------------------------------
        self.tree.delete(*self.tree.get_children())
        events = harness.audit_agent.list_events(limit=8)
        if not events:
            self.tree.insert(
                "", "end", values=("-", "No transfers yet", "Use File Transfer to record the first controlled copy.", "", "", ""),
                tags=("empty",),
            )
        for event in events:
            tag = "completed" if event.transfer_status == "COMPLETED" else "failed"
            self.tree.insert(
                "",
                "end",
                iid=f"ev-{event.seq}",
                values=(
                    event.seq,
                    local_time(event.timestamp_utc, "%d %b %H:%M:%S"),
                    event.file_name,
                    event.classification,
                    human_size(event.file_size),
                    event.transfer_status,
                ),
                tags=(tag,),
            )

        # ---- recent alerts -----------------------------------------------------
        alerts = harness.anomaly_agent.list_alerts(limit=6)
        widget = self.alert_text
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        if not alerts:
            widget.insert("end", "No anomaly alerts.\n", ("head",))
            widget.insert(
                "end",
                "All monitored patterns are within the configured thresholds.",
                ("faint",),
            )
        else:
            for alert in alerts:
                widget.insert("end", f"{alert.severity}  ", (alert.severity,))
                widget.insert("end", f"{alert.alert_type}\n", ("head",))
                meta = f"{alert.file_name or 'unknown file'}  |  {alert.username or '-'}  |  {local_time(alert.created_at, '%d %b %H:%M')}"
                widget.insert("end", meta + "\n", ("muted",))
                widget.insert("end", alert.message + "\n\n", ("body",))
            widget.delete("end-1c", "end")
        widget.configure(state="disabled")
