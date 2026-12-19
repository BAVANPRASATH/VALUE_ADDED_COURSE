"""Audit Integrity page: verify the SHA-256 hash chain and sealed anchor."""

from __future__ import annotations

import tkinter as tk
from typing import Any

from ...models import VerificationReport
from ...utils import local_time, short_hash, short_id
from ..theme import COLORS, MONO, font, px
from ..widgets import autowrap, card, make_button, make_text, make_tree, set_text

ABOUT_TEXT = (
    "Each audit event stores a SHA-256 record hash computed over its metadata and the previous "
    "record's hash (prev_hash). The latest sequence number and head hash are also sealed in a "
    "separate anchor file. Verification recomputes every hash, checks contiguous sequence numbers "
    "and prev_hash links, and compares the database head with the sealed anchor."
)
LIMIT_TEXT = (
    "Honest limitation: this makes casual modification, row deletion or tail truncation evident - "
    "it is tamper-evident, not tamper-proof. Someone who can rewrite the database, rewrite the "
    "anchor file and recompute every hash could forge a self-consistent chain. Restrict OS "
    "permissions on the data folder or seal the anchor externally for stronger guarantees."
)


class IntegrityPage(tk.Frame):
    def __init__(self, parent: tk.Misc, app: Any):
        super().__init__(parent, bg=COLORS["bg"])
        self.app = app
        self.last_report: VerificationReport | None = None

        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        # ---- verification card -------------------------------------------------
        outer, body = card(self, "Chain verification", None)
        outer.grid(row=0, column=0, sticky="ew")

        top = tk.Frame(body, bg=COLORS["surface"])
        top.pack(fill="x")
        self.status_label = tk.Label(
            top,
            text="NOT VERIFIED YET",
            bg=COLORS["surface"],
            fg=COLORS["muted"],
            font=font(17, "bold"),
            anchor="w",
        )
        self.status_label.pack(side="left")
        self.verify_btn = make_button(top, "Verify hash chain now", self.verify, kind="primary")
        self.verify_btn.pack(side="right")

        self.summary_label = tk.Label(
            body,
            text="Run verification to recompute every record hash and check the sealed anchor.",
            bg=COLORS["surface"],
            fg=COLORS["muted"],
            font=font(10),
            anchor="w",
            justify="left",
        )
        self.summary_label.pack(fill="x", pady=(px(8), 0))
        autowrap(self.summary_label)

        self.info_label = tk.Label(
            body,
            text="",
            bg=COLORS["surface"],
            fg=COLORS["faint"],
            font=(MONO, 8),
            anchor="w",
            justify="left",
        )
        self.info_label.pack(fill="x", pady=(px(6), 0))
        autowrap(self.info_label)

        # ---- lower area --------------------------------------------------------
        bottom = tk.Frame(self, bg=COLORS["bg"])
        bottom.grid(row=1, column=0, sticky="nsew", pady=(px(14), 0))
        bottom.columnconfigure(0, weight=3, uniform="intcols")
        bottom.columnconfigure(1, weight=2, uniform="intcols")
        bottom.rowconfigure(0, weight=1)

        chain_outer, chain_body = card(
            bottom,
            "Hash-chain records",
            "Newest first. OK = stored hash matches recomputed hash and links to the previous record.",
        )
        chain_outer.grid(row=0, column=0, sticky="nsew", padx=(0, px(8)))
        tree_frame, self.tree = make_tree(
            chain_body,
            [
                ("seq", "SEQ", 46, "center", False),
                ("event", "EVENT ID", 104, "w", False),
                ("time", "TIME", 122, "w", False),
                ("prev", "PREV HASH", 120, "w", False),
                ("hash", "RECORD HASH", 120, "w", False),
                ("check", "CHECK", 110, "w", True),
            ],
            height=10,
        )
        tree_frame.pack(fill="both", expand=True)
        self.tree.tag_configure("ok", foreground="#a7f3d0")
        self.tree.tag_configure("tampered", foreground="#fecdd3")
        self.tree.tag_configure("empty", foreground=COLORS["faint"])

        right = tk.Frame(bottom, bg=COLORS["bg"])
        right.grid(row=0, column=1, sticky="nsew", padx=(px(8), 0))
        right.columnconfigure(0, weight=1)
        right.rowconfigure(0, weight=1)

        issues_outer, issues_body = card(right, "Verification findings", "Detected issues from the latest verification run.")
        issues_outer.grid(row=0, column=0, sticky="nsew")
        issues_body.rowconfigure(0, weight=1)
        issues_body.columnconfigure(0, weight=1)
        text_frame, self.issues_text = make_text(issues_body, height=7, mono=True)
        text_frame.grid(row=0, column=0, sticky="nsew")
        set_text(self.issues_text, "Verification has not been run yet.")

        about_outer, about_body = card(right, "How integrity checking works", None)
        about_outer.grid(row=1, column=0, sticky="ew", pady=(px(14), 0))
        about = tk.Label(
            about_body,
            text=ABOUT_TEXT,
            bg=COLORS["surface"],
            fg=COLORS["muted"],
            font=font(9),
            anchor="w",
            justify="left",
        )
        about.pack(fill="x")
        autowrap(about)
        limit = tk.Label(
            about_body,
            text=LIMIT_TEXT,
            bg=COLORS["surface"],
            fg="#fcd34d",
            font=font(8),
            anchor="w",
            justify="left",
        )
        limit.pack(fill="x", pady=(px(8), 0))
        autowrap(limit)

    # ------------------------------------------------------------------ lifecycle
    def on_show(self) -> None:
        self.verify()

    def verify(self) -> VerificationReport:
        harness = self.app.harness
        report = harness.audit_agent.verify_chain()
        self.last_report = report

        if report.valid:
            self.status_label.configure(text="AUDIT LOG INTACT", fg=COLORS["green"])
            self.summary_label.configure(text=report.summary(), fg=COLORS["text"])
            findings = (
                "No integrity issues found.\n\n"
                "- Every record hash recomputes correctly from its metadata and prev_hash.\n"
                "- Every record links to the previous record's hash.\n"
                "- Sequence numbers are contiguous from #1.\n"
                "- Database head hash and count match the sealed anchor file."
            )
        else:
            self.status_label.configure(text="INTEGRITY ISSUE DETECTED", fg=COLORS["red"])
            self.summary_label.configure(text=report.summary(), fg="#fecdd3")
            blocks = []
            for issue in report.issues:
                where = f"record #{issue.seq}" if issue.seq is not None else "anchor / database head"
                blocks.append(f"[{issue.code}] {where}\n  {issue.message}")
            findings = "\n\n".join(blocks)
        set_text(self.issues_text, findings)

        anchor_seq = "-" if report.anchor_seq is None else f"#{report.anchor_seq}"
        anchor_hash = report.anchor_hash or "-"
        self.info_label.configure(
            text=(
                f"Events checked: {report.events_checked}   |   Database head: seq #{report.db_head_seq}, hash {report.db_head_hash}\n"
                f"Sealed anchor : seq {anchor_seq}, hash {anchor_hash}  [{report.anchor_status}]   {report.anchor_path}\n"
                f"Verified at   : {local_time(report.checked_at_utc)}"
            ),
            fg=COLORS["faint"] if report.valid else "#fda4af",
        )

        # Tree populated from the report's per-record checks joined with stored hashes.
        stored = {e.seq: e for e in harness.audit_agent.list_events()}
        self.tree.delete(*self.tree.get_children())
        if not report.records:
            self.tree.insert(
                "",
                "end",
                iid="__empty__",
                values=("-", "-", "No audit records yet", "-", "-", "Anchor sealed at genesis"),
                tags=("empty",),
            )
        for check in reversed(report.records):
            event = stored.get(check.seq)
            prev = short_hash(event.prev_hash, 14) if event is not None else "-"
            rec_hash = short_hash(event.record_hash, 14) if event is not None else "-"
            check_text = "OK" if check.ok else " + ".join(check.codes)
            self.tree.insert(
                "",
                "end",
                iid=f"seq-{check.seq}",
                values=(
                    check.seq,
                    short_id(check.event_id, 12),
                    local_time(check.timestamp_utc, "%d %b %H:%M:%S"),
                    prev,
                    rec_hash,
                    check_text,
                ),
                tags=("ok" if check.ok else "tampered",),
            )
        return report
