"""Reusable Tkinter widgets and helpers for USB Sentinel pages."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Any, Callable, Sequence

from .theme import COLORS, FONT, MONO, font, px

_BUTTON_KINDS: dict[str, tuple[str, str, str, str]] = {
    # kind: (background, foreground, hover-background, disabled-foreground)
    "primary": (COLORS["accent"], COLORS["accent_text"], COLORS["accent_hover"], "#3b6470"),
    "secondary": (COLORS["surface_high"], COLORS["text"], COLORS["border"], COLORS["faint"]),
    "danger": ("#3a1620", "#fecdd3", "#4d1c2a", COLORS["faint"]),
    "ghost": (COLORS["surface"], COLORS["muted"], COLORS["surface_alt"], COLORS["faint"]),
}


def make_button(
    parent: tk.Misc,
    text: str,
    command: Callable[[], Any] | None = None,
    kind: str = "primary",
    **kwargs: Any,
) -> tk.Button:
    bg, fg, hover, disabled_fg = _BUTTON_KINDS.get(kind, _BUTTON_KINDS["primary"])
    options: dict[str, Any] = dict(
        text=text,
        command=command,
        bg=bg,
        fg=fg,
        activebackground=hover,
        activeforeground=fg,
        disabledforeground=disabled_fg,
        relief="flat",
        bd=0,
        highlightthickness=0,
        font=font(9, "bold"),
        cursor="hand2",
        padx=px(14),
        pady=px(7),
        takefocus=1,
    )
    options.update(kwargs)
    button = tk.Button(parent, **options)

    def on_enter(_event: Any) -> None:
        if str(button["state"]) != "disabled":
            button.configure(bg=hover)

    def on_leave(_event: Any) -> None:
        if str(button["state"]) != "disabled":
            button.configure(bg=bg)

    button.bind("<Enter>", on_enter)
    button.bind("<Leave>", on_leave)
    # Keep references for programmatic hover reset.
    button._normal_bg = bg  # type: ignore[attr-defined]
    return button


def card(
    parent: tk.Misc,
    title: str | None = None,
    subtitle: str | None = None,
    pad: int | None = None,
) -> tuple[tk.Frame, tk.Frame]:
    """Return ``(outer, body)`` for a bordered surface card."""
    pad = px(16) if pad is None else pad
    outer = tk.Frame(
        parent,
        bg=COLORS["surface"],
        highlightbackground=COLORS["border"],
        highlightthickness=1,
        bd=0,
    )
    body = tk.Frame(outer, bg=COLORS["surface"])
    if title:
        head = tk.Frame(outer, bg=COLORS["surface"])
        head.pack(fill="x", padx=pad, pady=(pad - px(2), 0))
        tk.Label(
            head,
            text=title.upper(),
            bg=COLORS["surface"],
            fg=COLORS["muted"],
            font=font(8, "bold"),
            anchor="w",
        ).pack(fill="x")
        if subtitle:
            sub = tk.Label(
                head,
                text=subtitle,
                bg=COLORS["surface"],
                fg=COLORS["faint"],
                font=font(9),
                anchor="w",
                justify="left",
            )
            sub.pack(fill="x", pady=(px(2), 0))

            def _wrap_sub(event: Any, widget: tk.Label = sub, margin: int = pad) -> None:
                head_width = max(px(80), int(event.width))
                widget.configure(wraplength=head_width)

            head.bind("<Configure>", _wrap_sub)
        body.pack(fill="both", expand=True, padx=pad, pady=(px(10), pad))
    else:
        body.pack(fill="both", expand=True, padx=pad, pady=pad)
    return outer, body


class StatCard(tk.Frame):
    """Dashboard summary metric card with a coloured left accent bar."""

    def __init__(
        self,
        parent: tk.Misc,
        title: str,
        accent: str = COLORS["accent"],
        value: str = "0",
        sub: str = "",
    ):
        super().__init__(
            parent,
            bg=COLORS["surface"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
            bd=0,
        )
        self._accent = accent
        bar = tk.Frame(self, bg=accent, width=px(4), highlightthickness=0, bd=0)
        bar.pack(side="left", fill="y")
        inner = tk.Frame(self, bg=COLORS["surface"])
        inner.pack(side="left", fill="both", expand=True, padx=px(14), pady=px(11))
        tk.Label(
            inner,
            text=title.upper(),
            bg=COLORS["surface"],
            fg=COLORS["muted"],
            font=font(8, "bold"),
            anchor="w",
        ).pack(fill="x")
        self.value_label = tk.Label(
            inner,
            text=str(value),
            bg=COLORS["surface"],
            fg=COLORS["text"],
            font=font(23, "bold"),
            anchor="w",
        )
        self.value_label.pack(fill="x", pady=(px(1), 0))
        self.sub_label = tk.Label(
            inner,
            text=sub,
            bg=COLORS["surface"],
            fg=COLORS["faint"],
            font=font(8),
            anchor="w",
        )
        self.sub_label.pack(fill="x")

    def set(self, value: Any, sub: str | None = None, color: str | None = None) -> None:
        self.value_label.configure(text=str(value), fg=color or COLORS["text"])
        if sub is not None:
            self.sub_label.configure(text=sub)


def make_tree(
    parent: tk.Misc,
    columns: Sequence[tuple[str, str, int, str, bool]],
    height: int = 10,
    selectmode: str = "browse",
) -> tuple[tk.Frame, ttk.Treeview]:
    """Create a dark-themed Treeview with a vertical scrollbar.

    ``columns`` entries are ``(key, heading, width, anchor, stretch)`` where
    ``width`` is expressed in logical (96-dpi) pixels and scaled for the display.
    """
    frame = tk.Frame(parent, bg=COLORS["surface"])
    tree = ttk.Treeview(
        frame,
        columns=[c[0] for c in columns],
        show="headings",
        height=height,
        selectmode=selectmode,
    )
    for key, heading, width, anchor, stretch in columns:
        tree.heading(key, text=heading, anchor=anchor)
        tree.column(
            key,
            width=px(width),
            minwidth=px(40),
            anchor=anchor,
            stretch=stretch,
        )
    vsb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=vsb.set)
    tree.grid(row=0, column=0, sticky="nsew")
    vsb.grid(row=0, column=1, sticky="ns", padx=(px(3), 0))
    frame.rowconfigure(0, weight=1)
    frame.columnconfigure(0, weight=1)
    return frame, tree


def make_text(parent: tk.Misc, height: int = 8, mono: bool = True) -> tuple[tk.Frame, tk.Text]:
    """Read-only dark text area with scrollbar."""
    frame = tk.Frame(parent, bg=COLORS["surface"])
    text = tk.Text(
        frame,
        height=height,
        bg=COLORS["bg"],
        fg=COLORS["text"],
        insertbackground=COLORS["text"],
        selectbackground=COLORS["selected"],
        selectforeground=COLORS["text"],
        relief="flat",
        bd=0,
        highlightthickness=1,
        highlightbackground=COLORS["border_soft"],
        highlightcolor=COLORS["border"],
        wrap="word",
        font=(MONO, 9) if mono else (FONT, 9),
        padx=px(10),
        pady=px(8),
        spacing1=px(1),
        spacing3=px(2),
    )
    sb = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
    text.configure(yscrollcommand=sb.set)
    text.grid(row=0, column=0, sticky="nsew")
    sb.grid(row=0, column=1, sticky="ns", padx=(px(3), 0))
    frame.rowconfigure(0, weight=1)
    frame.columnconfigure(0, weight=1)
    text.configure(state="disabled")
    return frame, text


def set_text(widget: tk.Text, content: str) -> None:
    widget.configure(state="normal")
    widget.delete("1.0", "end")
    widget.insert("1.0", content)
    widget.configure(state="disabled")


def make_entry(parent: tk.Misc, textvariable: tk.StringVar | None = None, **kwargs: Any) -> tk.Entry:
    options: dict[str, Any] = dict(
        textvariable=textvariable,
        bg=COLORS["surface_alt"],
        fg=COLORS["text"],
        insertbackground=COLORS["text"],
        selectbackground=COLORS["selected"],
        selectforeground=COLORS["text"],
        readonlybackground=COLORS["surface_alt"],
        disabledbackground=COLORS["surface"],
        disabledforeground=COLORS["faint"],
        relief="flat",
        bd=0,
        highlightthickness=1,
        highlightbackground=COLORS["border"],
        highlightcolor=COLORS["accent"],
        font=font(10),
    )
    options.update(kwargs)
    return tk.Entry(parent, **options)


def autowrap(label: tk.Label, minimum: int = 120) -> None:
    """Make a Label's wraplength follow its allocated width."""

    def _on_configure(event: Any) -> None:
        width = max(px(minimum), int(event.width) - px(4))
        if int(label.cget("wraplength") or 0) != width:
            label.configure(wraplength=width)

    label.bind("<Configure>", _on_configure)


def badge(label: tk.Label, text: str, fg: str, bg: str, size: int = 8) -> None:
    label.configure(text=f"  {text}  ", fg=fg, bg=bg, font=font(size, "bold"))


def style_badge_label(
    parent: tk.Misc, text: str = "", fg: str | None = None, bg: str | None = None
) -> tk.Label:
    return tk.Label(
        parent,
        text=text,
        bg=bg or COLORS["surface_alt"],
        fg=fg or COLORS["muted"],
        font=font(8, "bold"),
        padx=px(4),
        pady=px(2),
    )


def hline(parent: tk.Misc, color: str | None = None) -> tk.Frame:
    return tk.Frame(parent, bg=color or COLORS["border_soft"], height=1, highlightthickness=0, bd=0)


def form_label(parent: tk.Misc, text: str) -> tk.Label:
    return tk.Label(
        parent,
        text=text.upper(),
        bg=COLORS["surface"],
        fg=COLORS["muted"],
        font=font(8, "bold"),
        anchor="w",
    )
