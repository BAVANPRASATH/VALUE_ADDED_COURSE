"""Main application window: sidebar navigation, header and page container."""

from __future__ import annotations

import getpass
import tkinter as tk
from typing import Any

from ..config import APP_NAME, VERSION, Settings
from ..harness import AgentHarness
from .theme import (
    COLORS,
    MIN_WINDOW_SIZE,
    WINDOW_SIZE,
    apply_theme,
    configure_scaling,
    font,
    px,
)
from .pages.audit_logs import AuditLogsPage
from .pages.dashboard import DashboardPage
from .pages.devices import DevicesPage
from .pages.integrity import IntegrityPage
from .pages.monitoring import MonitoringPage
from .pages.transfer import TransferPage

# (key, title, glyph, subtitle)
PAGES: list[tuple[str, str, str, str]] = [
    ("dashboard", "Dashboard", "◈", "Overview of transfer activity, alerts and connected USB devices."),
    ("devices", "USB Devices", "▣", "Detected removable drives and the mock USB destination."),
    ("transfer", "File Transfer", "➜", "Explicitly select a file and destination, give a reason, transfer and record."),
    ("audit", "Audit Logs", "☰", "Metadata-only history of every controlled transfer attempt."),
    ("monitoring", "Security Monitoring", "⚠", "Anomaly alerts flagged for administrator review without blocking transfers."),
    ("integrity", "Audit Integrity", "✓", "Verify the SHA-256 hash chain and the sealed anchor."),
]

PAGE_CLASSES: dict[str, type[tk.Frame]] = {
    "dashboard": DashboardPage,
    "devices": DevicesPage,
    "transfer": TransferPage,
    "audit": AuditLogsPage,
    "monitoring": MonitoringPage,
    "integrity": IntegrityPage,
}


class NavButton(tk.Frame):
    """Flat sidebar navigation item with an active indicator bar."""

    def __init__(self, parent: tk.Misc, glyph: str, text: str, command: Any):
        super().__init__(parent, bg=COLORS["surface"], cursor="hand2")
        self._command = command
        self.active = False
        self.indicator = tk.Frame(
            self, bg=COLORS["surface"], width=px(3), highlightthickness=0, bd=0
        )
        self.indicator.pack(side="left", fill="y")
        self.label = tk.Label(
            self,
            text=f"  {glyph}   {text}",
            bg=COLORS["surface"],
            fg=COLORS["muted"],
            font=font(10),
            anchor="w",
            padx=px(11),
            pady=px(10),
            cursor="hand2",
        )
        self.label.pack(side="left", fill="x", expand=True)
        for widget in (self, self.label, self.indicator):
            widget.bind("<Button-1>", self._click)
            widget.bind("<Enter>", self._enter)
            widget.bind("<Leave>", self._leave)

    def _click(self, _event: Any = None) -> None:
        self._command()

    def _enter(self, _event: Any = None) -> None:
        if not self.active:
            self.label.configure(bg=COLORS["surface_alt"], fg=COLORS["text"])

    def _leave(self, _event: Any = None) -> None:
        if not self.active:
            self.label.configure(bg=COLORS["surface"], fg=COLORS["muted"])

    def set_active(self, active: bool) -> None:
        self.active = active
        if active:
            self.configure(bg=COLORS["surface_alt"])
            self.indicator.configure(bg=COLORS["accent"])
            self.label.configure(
                bg=COLORS["surface_alt"], fg=COLORS["accent"], font=font(10, "bold")
            )
        else:
            self.configure(bg=COLORS["surface"])
            self.indicator.configure(bg=COLORS["surface"])
            self.label.configure(
                bg=COLORS["surface"], fg=COLORS["muted"], font=font(10)
            )


class SentinelApp(tk.Tk):
    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        self.harness = AgentHarness(settings)
        self.state: dict[str, Any] = {}
        self._meta: dict[str, tuple[str, str]] = {
            key: (title, subtitle) for key, title, _glyph, subtitle in PAGES
        }
        self._nav_buttons: dict[str, NavButton] = {}
        self._pages: dict[str, tk.Frame] = {}
        self.current_page: str | None = None

        self.title(f"{APP_NAME}  -  Record & Deter")
        self.configure(bg=COLORS["bg"])
        # Work out the display scale before building any widgets so every fixed
        # layout metric (px) and Tk's point-scaled fonts agree with each other.
        configure_scaling(self, WINDOW_SIZE)
        apply_theme(self)
        self._fit_to_screen()

        self._build_sidebar()
        self._build_main()
        self.show_page("dashboard")

    def _fit_to_screen(self) -> None:
        """Size the window to fit comfortably on the current display."""
        self.update_idletasks()
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        margin_x, margin_y = px(48), px(96)
        width = min(px(WINDOW_SIZE[0]), max(px(MIN_WINDOW_SIZE[0]), screen_w - margin_x))
        height = min(px(WINDOW_SIZE[1]), max(px(MIN_WINDOW_SIZE[1]), screen_h - margin_y))
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 2 - px(12))
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.minsize(
            min(px(MIN_WINDOW_SIZE[0]), width), min(px(MIN_WINDOW_SIZE[1]), height)
        )

    # ------------------------------------------------------------------ sidebar
    def _build_sidebar(self) -> None:
        sidebar = tk.Frame(self, bg=COLORS["surface"], width=px(250))
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        tk.Frame(sidebar, bg=COLORS["border"], width=px(1)).pack(side="right", fill="y")

        brand = tk.Frame(sidebar, bg=COLORS["surface"])
        brand.pack(fill="x", padx=px(18), pady=(px(24), px(16)))
        logo = tk.Label(
            brand,
            text="◈",
            bg=COLORS["accent"],
            fg=COLORS["accent_text"],
            font=font(16, "bold"),
            padx=px(7),
            pady=px(4),
        )
        logo.pack(side="left")
        brand_text = tk.Frame(brand, bg=COLORS["surface"])
        brand_text.pack(side="left", padx=(px(10), 0))
        tk.Label(
            brand_text,
            text="USB SENTINEL",
            bg=COLORS["surface"],
            fg=COLORS["text"],
            font=font(12, "bold"),
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            brand_text,
            text="RECORD  &  DETER",
            bg=COLORS["surface"],
            fg=COLORS["accent"],
            font=font(7, "bold"),
            anchor="w",
        ).pack(anchor="w", pady=(px(2), 0))

        tk.Frame(sidebar, bg=COLORS["border_soft"], height=px(1)).pack(fill="x", padx=px(18))

        nav = tk.Frame(sidebar, bg=COLORS["surface"])
        nav.pack(fill="x", pady=(px(14), 0))
        for key, title, glyph, _subtitle in PAGES:
            button = NavButton(nav, glyph, title, lambda k=key: self.show_page(k))
            button.pack(fill="x", padx=px(12), pady=px(2))
            self._nav_buttons[key] = button

        footer = tk.Frame(sidebar, bg=COLORS["surface"])
        footer.pack(side="bottom", fill="x", padx=px(20), pady=px(18))
        tk.Frame(footer, bg=COLORS["border_soft"], height=px(1)).pack(fill="x", pady=(0, px(12)))
        tk.Label(
            footer,
            text="SIGNED IN",
            bg=COLORS["surface"],
            fg=COLORS["faint"],
            font=font(8, "bold"),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            footer,
            text=self.harness.username or getpass.getuser(),
            bg=COLORS["surface"],
            fg=COLORS["text"],
            font=font(10, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(px(1), px(10)))
        tk.Label(
            footer,
            text="DATA FOLDER",
            bg=COLORS["surface"],
            fg=COLORS["faint"],
            font=font(8, "bold"),
            anchor="w",
        ).pack(fill="x")
        home_label = tk.Label(
            footer,
            text=str(self.settings.home),
            bg=COLORS["surface"],
            fg=COLORS["muted"],
            font=font(8),
            anchor="w",
            justify="left",
            wraplength=px(206),
        )
        home_label.pack(fill="x", pady=(px(1), px(10)))
        tk.Label(
            footer,
            text="Metadata-only audit  |  v" + VERSION,
            bg=COLORS["surface"],
            fg=COLORS["faint"],
            font=font(8),
            anchor="w",
        ).pack(fill="x")

    # --------------------------------------------------------------------- main
    def _build_main(self) -> None:
        main = tk.Frame(self, bg=COLORS["bg"])
        main.pack(side="left", fill="both", expand=True)

        header = tk.Frame(main, bg=COLORS["bg"])
        header.pack(fill="x", padx=px(26), pady=(px(20), px(4)))
        left = tk.Frame(header, bg=COLORS["bg"])
        left.pack(side="left", fill="x", expand=True)
        self.title_label = tk.Label(
            left,
            text="",
            bg=COLORS["bg"],
            fg=COLORS["text"],
            font=font(19, "bold"),
            anchor="w",
        )
        self.title_label.pack(anchor="w")
        self.subtitle_label = tk.Label(
            left,
            text="",
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=font(9),
            anchor="w",
            justify="left",
        )
        self.subtitle_label.pack(anchor="w", pady=(px(3), 0))

        right = tk.Frame(header, bg=COLORS["bg"])
        right.pack(side="right", anchor="n", pady=(px(3), 0))
        tk.Label(
            right,
            text=f"  {self.harness.username}  ",
            bg=COLORS["surface_alt"],
            fg=COLORS["text"],
            font=font(9, "bold"),
            padx=px(4),
            pady=px(5),
        ).pack(side="right", padx=(px(8), 0))
        tk.Label(
            right,
            text="  ●  AUDIT DB CONNECTED  ",
            bg=COLORS["green_bg"],
            fg=COLORS["green"],
            font=font(8, "bold"),
            padx=px(4),
            pady=px(6),
        ).pack(side="right")

        self.content = tk.Frame(main, bg=COLORS["bg"])
        self.content.pack(fill="both", expand=True, padx=px(26), pady=(px(8), px(20)))
        self.content.rowconfigure(0, weight=1)
        self.content.columnconfigure(0, weight=1)

        for key, _title, _glyph, _subtitle in PAGES:
            page = PAGE_CLASSES[key](self.content, self)
            page.grid(row=0, column=0, sticky="nsew")
            self._pages[key] = page

    # ------------------------------------------------------------------- routing
    def show_page(self, key: str) -> None:
        if key not in self._pages:
            return
        for nav_key, button in self._nav_buttons.items():
            button.set_active(nav_key == key)
        title, subtitle = self._meta[key]
        self.title_label.configure(text=title)
        self.subtitle_label.configure(text=subtitle)
        page = self._pages[key]
        page.tkraise()
        self.current_page = key
        on_show = getattr(page, "on_show", None)
        if callable(on_show):
            on_show()


def run_app(settings: Settings) -> None:
    """Launch the desktop application."""
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    app = SentinelApp(settings)
    app.mainloop()
