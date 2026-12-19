"""Security Monitoring page: anomaly alerts and detection thresholds."""

from __future__ import annotations

import tkinter as tk
from typing import Any

from ...models import Alert
from ...utils import human_size, local_time
from ..theme import COLORS, SEVERITY_COLORS, font, px
from ..widgets import StatCard, autowrap, card, make_button, make_text, make_tree, set_text


def format_alert_detail(alert: Alert) -> str:
    lines = [
        f"Alert ID    : {alert.alert_id}",
        f"Event ID    : {alert.event_id}",
        f"Raised at   : {local_time(alert.created_at)}  (UTC {alert.created_at})",
        f"Type        : {alert.alert_type}",
        f"Severity    : {alert.severity}",
        f"File        : {alert.file_name or '-'}",
        f"User        : {alert.username or '-'}",
        "",
        alert.message,
        "",
        "Details:",
    ]
    for key, value in sorted(alert.details.items()):
        lines.append(f"  {key}: {value}")
    if alert.alert_type == "LARGE_TRANSFER" and "file_size" in alert.details:
        lines.append(f"  file_size (human): {human_size(alert.details['file_size'])}")
    return "\n".join(lines)


class MonitoringPage(tk.Frame):
    def __init__(self, parent: tk.Misc, app: Any):
        super().__init__(parent, bg=COLORS["bg"])
        self.app = app
        self._alerts: dict[str, Alert] = {}

        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)

        # ---- summary cards -----------------------------------------------------
        cards = tk.Frame(self, bg=COLORS["bg"])
        cards.grid(row=0, column=0, sticky="ew")
        for col in range(4):
            cards.columnconfigure(col, weight=1, uniform="moncards")
        self.card_total = StatCard(cards, "Total alerts", COLORS["amber"], "0", "No anomalies raised")
        self.card_total.grid(row=0, column=0, sticky="nsew", padx=(0, px(8)))
        self.card_high = StatCard(cards, "High severity", COLORS["red"], "0", "Repeated / burst patterns")
        self.card_high.grid(row=0, column=1, sticky="nsew", padx=px(8))
        self.card_medium = StatCard(cards, "Medium severity", COLORS["amber"], "0", "Large transfers")
        self.card_medium.grid(row=0, column=2, sticky="nsew", padx=px(8))
        self.card_low = StatCard(cards, "Low severity", COLORS["blue"], "0", "Off-hours sensitive copies")
        self.card_low.grid(row=0, column=3, sticky="nsew", padx=(px(8), 0))

        # ---- non-blocking note -------------------------------------------------
        note = tk.Frame(
            self,
            bg=COLORS["amber_bg"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        note.grid(row=1, column=0, sticky="ew", pady=(px(14), 0))
        tk.Frame(note, bg=COLORS["amber"], width=px(4)).pack(side="left", fill="y")
        inner = tk.Frame(note, bg=COLORS["amber_bg"])
        inner.pack(side="left", fill="both", expand=True, padx=px(14), pady=px(9))
        lbl = tk.Label(
            inner,
            text=(
                "MONITORING ONLY  -  Alerts never block, delay or revert a transfer. The controlled copy and its "
                "audit record complete first; the Anomaly Detection Agent then flags unusual patterns for "
                "administrator review."
            ),
            bg=COLORS["amber_bg"],
            fg="#fde68a",
            font=font(9),
            justify="left",
            anchor="w",
        )
        lbl.pack(fill="x")
        autowrap(lbl)

        # ---- alerts table ------------------------------------------------------
        alerts_outer, alerts_body = card(
            self,
            "Unusual activity alerts",
            "Select an alert to inspect its message and machine-readable details.",
        )
        alerts_outer.grid(row=2, column=0, sticky="nsew", pady=(px(14), 0))
        toolbar = tk.Frame(alerts_body, bg=COLORS["surface"])
        toolbar.pack(fill="x", pady=(0, px(8)))
        self.refresh_btn = make_button(toolbar, "Refresh", self.refresh, kind="secondary")
        self.refresh_btn.pack(side="left")
        self.reload_btn = make_button(toolbar, "Reload config.json", self._reload_config, kind="secondary")
        self.reload_btn.pack(side="left", padx=(px(8), 0))
        self.count_label = tk.Label(toolbar, text="", bg=COLORS["surface"], fg=COLORS["muted"], font=font(9))
        self.count_label.pack(side="right")

        tree_frame, self.tree = make_tree(
            alerts_body,
            [
                ("time", "TIME", 138, "w", False),
                ("type", "ALERT TYPE", 165, "w", False),
                ("severity", "SEVERITY", 86, "center", False),
                ("file", "FILE", 180, "w", True),
                ("user", "USER", 88, "w", False),
                ("message", "MESSAGE", 320, "w", True),
            ],
            height=6,
        )
        tree_frame.pack(fill="both", expand=True)
        self.tree.tag_configure("HIGH", foreground="#fecdd3")
        self.tree.tag_configure("MEDIUM", foreground="#fde68a")
        self.tree.tag_configure("LOW", foreground="#bfdbfe")
        self.tree.tag_configure("empty", foreground=COLORS["faint"])
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        # ---- bottom: alert detail + thresholds ---------------------------------
        bottom = tk.Frame(self, bg=COLORS["bg"])
        bottom.grid(row=3, column=0, sticky="nsew", pady=(px(14), 0))
        bottom.columnconfigure(0, weight=3, uniform="monbottom")
        bottom.columnconfigure(1, weight=2, uniform="monbottom")
        bottom.rowconfigure(0, weight=1)

        detail_outer, detail_body = card(bottom, "Alert detail", "Machine-readable trigger details for the selected alert.")
        detail_outer.grid(row=0, column=0, sticky="nsew", padx=(0, px(8)))
        detail_body.rowconfigure(0, weight=1)
        detail_body.columnconfigure(0, weight=1)
        text_frame, self.detail_text = make_text(detail_body, height=6, mono=True)
        text_frame.grid(row=0, column=0, sticky="nsew")
        set_text(self.detail_text, "Select an alert above to view its details.")

        cfg_outer, cfg_body = card(bottom, "Detection thresholds", "Loaded from config.json - edit and reload to tune.")
        cfg_outer.grid(row=0, column=1, sticky="nsew", padx=(px(8), 0))
        # Scrollable so longer reason lists or deeper paths are never clipped.
        thresholds_frame, self.config_text = make_text(cfg_body, height=6, mono=False)
        thresholds_frame.pack(fill="both", expand=True)

    # ------------------------------------------------------------------ lifecycle
    def on_show(self) -> None:
        self.refresh()

    def _thresholds_text(self) -> str:
        settings = self.app.harness.settings
        cfg = settings.anomaly
        lines = [
            f"Large transfer       >= {human_size(cfg.large_transfer_bytes)}",
            f"Repeated transfer    >= {cfg.repeat_threshold}x same file + user within {cfg.repeat_window_minutes} min",
            f"Rapid burst          >= {cfg.burst_threshold} transfers by same user within {cfg.burst_window_minutes} min",
        ]
        if cfg.off_hours_enabled:
            levels = ", ".join(cfg.off_hours_levels) or "no levels"
            lines.append(
                f"Off-hours sensitive  {cfg.off_hours_start:02d}:00-{cfg.off_hours_end:02d}:00 local ({levels})"
            )
        else:
            lines.append("Off-hours sensitive  disabled")
        lines.append("")
        lines.append("Allowed reasons      " + ", ".join(settings.allowed_reasons))
        lines.append(f"Config folder        {settings.home}")
        lines.append(f"Files                {settings.config_path.name}, {settings.rules_path.name}, {settings.db_path.name}")
        return "\n".join(lines)

    def refresh(self) -> None:
        summary = self.app.harness.anomaly_agent.summary()
        self.card_total.set(summary["total"], f"{summary['flagged_events']} flagged event(s)")
        self.card_high.set(summary["high"], color=COLORS["red"] if summary["high"] else None)
        self.card_medium.set(summary["medium"], color=COLORS["amber"] if summary["medium"] else None)
        self.card_low.set(summary["low"], color=COLORS["blue"] if summary["low"] else None)

        alerts = self.app.harness.anomaly_agent.list_alerts()
        previous = self.tree.selection()[0] if self.tree.selection() else None
        self.tree.delete(*self.tree.get_children())
        self._alerts = {a.alert_id: a for a in alerts}
        if not alerts:
            self.tree.insert(
                "",
                "end",
                iid="__empty__",
                values=("-", "No alerts raised", "", "All monitored patterns are within thresholds.", "", ""),
                tags=("empty",),
            )
            set_text(self.detail_text, "No alerts have been raised.\n\nAlerts appear here when a completed transfer is large, repeated, part of a rapid burst, or moves sensitive data outside working hours.")
        for alert in alerts:
            self.tree.insert(
                "",
                "end",
                iid=alert.alert_id,
                values=(
                    local_time(alert.created_at, "%d %b %Y, %H:%M:%S"),
                    alert.alert_type,
                    alert.severity,
                    alert.file_name or "-",
                    alert.username or "-",
                    alert.message,
                ),
                tags=(alert.severity,),
            )
        self.count_label.configure(text=f"{len(alerts)} alert(s)")

        target = previous if previous in self._alerts else (alerts[0].alert_id if alerts else None)
        if target:
            self.tree.selection_set(target)
            self.tree.focus(target)
            set_text(self.detail_text, format_alert_detail(self._alerts[target]))
        set_text(self.config_text, self._thresholds_text())

    def _reload_config(self) -> None:
        try:
            self.app.harness.reload_config()
        except Exception as exc:
            self.count_label.configure(text=f"Config error: {exc}", fg=COLORS["red"])
            return
        self.count_label.configure(fg=COLORS["muted"])
        self.refresh()

    def _on_select(self, _event: Any = None) -> None:
        selection = self.tree.selection()
        if not selection:
            return
        alert = self._alerts.get(selection[0])
        if alert is not None:
            set_text(self.detail_text, format_alert_detail(alert))
