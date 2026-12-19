"""Dark cybersecurity theme for the Tkinter interface."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

FONT = "Segoe UI"
MONO = "Consolas"

#: Design size of the main window in logical 96-dpi pixels.
WINDOW_SIZE = (1340, 870)
MIN_WINDOW_SIZE = (1120, 720)

# Logical (96-dpi) pixel scale factor for fixed layout metrics (widths, padding,
# tree columns, ...). Configured once at start-up from the real display DPI and
# resolution by :func:`configure_scaling`; font sizes are point-based and are
# scaled by Tk itself through the same factor.
SCALE: float = 1.0

_DPI_BASELINE = 96.0
_POINTS_PER_INCH = 72.0
#: Tk "tk scaling" value (pixels per point) that gives 1 logical px per point.
_BASE_TK_SCALING = _DPI_BASELINE / _POINTS_PER_INCH


def configure_scaling(
    root: tk.Misc,
    window_size: tuple[int, int] = WINDOW_SIZE,
) -> float:
    """Choose the UI scale for the current display and apply it to Tk fonts.

    Tk scales point-sized fonts by the display's DPI setting. When the system
    scale is high but the screen resolution is limited, a layout designed for
    96 dpi no longer fits on screen. Honour the display scale only when the
    whole minimum window still fits at that scale; otherwise render at 100 %.
    """
    global SCALE
    try:
        raw = float(root.tk.call("tk", "scaling")) / _BASE_TK_SCALING
    except Exception:
        raw = 1.0
    scale = min(2.0, max(1.0, raw))
    try:
        screen_w, screen_h = root.winfo_screenwidth(), root.winfo_screenheight()
    except Exception:
        screen_w, screen_h = 1920, 1080
    # Only honour the display scale when the full design-size window fits on
    # the screen at that scale; a bigger-than-screen window would clip the UI.
    margin = 48.0
    if screen_w < window_size[0] * scale + margin or screen_h < window_size[1] * scale + margin:
        scale = 1.0
    SCALE = scale
    try:
        root.tk.call("tk", "scaling", scale * _BASE_TK_SCALING)
    except Exception:
        pass
    return scale


def px(value: float) -> int:
    """Scale a logical pixel measurement for the current display."""
    return int(round(value * SCALE))


COLORS: dict[str, str] = {
    "bg": "#070d19",
    "surface": "#0d1626",
    "surface_alt": "#111f33",
    "surface_high": "#172a44",
    "border": "#1d3350",
    "border_soft": "#15263d",
    "text": "#e6edf7",
    "muted": "#8ea4c0",
    "faint": "#5f7694",
    "accent": "#22d3ee",
    "accent_hover": "#67e8f9",
    "accent_text": "#04131d",
    "accent_soft": "#0e2a3a",
    "green": "#34d399",
    "green_bg": "#0c2a24",
    "amber": "#fbbf24",
    "amber_bg": "#2b2109",
    "red": "#fb7185",
    "red_bg": "#2d141b",
    "blue": "#60a5fa",
    "blue_bg": "#12233f",
    "purple": "#a78bfa",
    "purple_bg": "#1e1838",
    "selected": "#17324d",
}

LEVEL_COLORS: dict[str, tuple[str, str]] = {
    "Public": (COLORS["green"], COLORS["green_bg"]),
    "Internal": (COLORS["blue"], COLORS["blue_bg"]),
    "Confidential": (COLORS["amber"], COLORS["amber_bg"]),
    "Restricted": (COLORS["red"], COLORS["red_bg"]),
}

SEVERITY_COLORS: dict[str, tuple[str, str]] = {
    "HIGH": (COLORS["red"], COLORS["red_bg"]),
    "MEDIUM": (COLORS["amber"], COLORS["amber_bg"]),
    "LOW": (COLORS["blue"], COLORS["blue_bg"]),
}

SEVERITY_LABELS: dict[str, str] = {"HIGH": "HIGH", "MEDIUM": "MEDIUM", "LOW": "LOW"}


def font(size: int = 10, weight: str = "normal", family: str = FONT) -> tuple[str, int, str]:
    return (family, size, weight)


def apply_theme(root: tk.Misc) -> ttk.Style:
    """Configure ttk styles and option database for the dark theme."""
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    style.configure(
        "Treeview",
        background=COLORS["surface"],
        fieldbackground=COLORS["surface"],
        foreground=COLORS["text"],
        rowheight=px(29),
        borderwidth=0,
        relief="flat",
        font=font(9),
    )
    style.map(
        "Treeview",
        background=[("selected", COLORS["selected"])],
        foreground=[("selected", COLORS["text"])],
    )
    style.configure(
        "Treeview.Heading",
        background=COLORS["surface_alt"],
        foreground=COLORS["muted"],
        relief="flat",
        borderwidth=0,
        font=font(8, "bold"),
        padding=(px(8), px(7)),
    )
    style.map(
        "Treeview.Heading",
        background=[("active", COLORS["surface_high"])],
        foreground=[("active", COLORS["text"])],
    )
    try:
        style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    except tk.TclError:
        pass

    combo = {
        "fieldbackground": COLORS["surface_alt"],
        "background": COLORS["surface_high"],
        "foreground": COLORS["text"],
        "arrowcolor": COLORS["accent"],
        "bordercolor": COLORS["border"],
        "lightcolor": COLORS["border"],
        "darkcolor": COLORS["border"],
        "selectbackground": COLORS["surface_alt"],
        "selectforeground": COLORS["text"],
        "padding": px(6),
        "relief": "flat",
    }
    style.configure("TCombobox", **combo)
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", COLORS["surface_alt"]), ("disabled", COLORS["surface"])],
        foreground=[("readonly", COLORS["text"]), ("disabled", COLORS["faint"])],
        selectbackground=[("readonly", COLORS["surface_alt"])],
        selectforeground=[("readonly", COLORS["text"])],
        arrowcolor=[("disabled", COLORS["faint"])],
    )
    style.configure(
        "TEntry",
        fieldbackground=COLORS["surface_alt"],
        foreground=COLORS["text"],
        bordercolor=COLORS["border"],
        lightcolor=COLORS["border"],
        darkcolor=COLORS["border"],
        insertcolor=COLORS["text"],
        padding=px(6),
    )

    scroll = {
        "background": COLORS["surface_high"],
        "troughcolor": COLORS["surface"],
        "bordercolor": COLORS["surface"],
        "darkcolor": COLORS["surface_high"],
        "lightcolor": COLORS["surface_high"],
        "arrowcolor": COLORS["muted"],
        "relief": "flat",
        "borderwidth": 0,
        "gripcount": 0,
        "arrowsize": px(14),
        "width": px(15),
    }
    style.configure("Vertical.TScrollbar", **scroll)
    style.configure("Horizontal.TScrollbar", **scroll)
    style.map(
        "Vertical.TScrollbar",
        background=[("active", COLORS["border"])],
        arrowcolor=[("active", COLORS["text"])],
    )
    style.map(
        "Horizontal.TScrollbar",
        background=[("active", COLORS["border"])],
    )

    root.option_add("*TCombobox*Listbox.background", COLORS["surface_alt"])
    root.option_add("*TCombobox*Listbox.foreground", COLORS["text"])
    root.option_add("*TCombobox*Listbox.selectBackground", COLORS["selected"])
    root.option_add("*TCombobox*Listbox.selectForeground", COLORS["text"])
    root.option_add("*TCombobox*Listbox.font", font(10))
    return style
