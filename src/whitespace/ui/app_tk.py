from __future__ import annotations

import queue
from pathlib import Path
from typing import Optional

import tkinter as tk
from tkinter import colorchooser, ttk

from PIL import ImageTk

from ..config import load_settings, save_settings
from ..models import AppSettings, RGB
from .multi_tab import MultiTab
from .single_tab import SingleTab


def _rgb_to_hex(c: RGB) -> str:
    return "#{:02x}{:02x}{:02x}".format(c[0], c[1], c[2])


def _hex_to_rgb(hex_color: str) -> RGB:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return (0, 0, 0)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))

def _apply_dark_theme(root: tk.Tk) -> None:
    """
    Apply a simple dark theme to Tk/ttk widgets.
    """
    bg = "#1e1e1e"
    fg = "#e6e6e6"
    accent = "#3a3a3a"
    highlight = "#5a5a5a"

    style = ttk.Style(root)
    # Use a platform-neutral theme as a base.
    style.theme_use("clam")

    root.configure(bg=bg)

    # Base ttk styling
    style.configure(".", background=bg, foreground=fg, fieldbackground=accent)
    style.configure("TLabel", background=bg, foreground=fg)
    style.configure("TFrame", background=bg)
    style.configure("TLabelframe", background=bg, foreground=fg)
    style.configure("TLabelframe.Label", background=bg, foreground=fg)
    style.configure("TEntry", fieldbackground=accent, foreground=fg, insertcolor=fg)
    style.configure("TButton", background=accent, foreground=fg)
    style.map("TButton", background=[("active", highlight)])
    style.configure("TNotebook", background=bg, foreground=fg)
    style.configure("TNotebook.Tab", background=accent, foreground=fg)
    style.map("TNotebook.Tab", background=[("selected", highlight)])

    # Tk widgets that don't pick up ttk styles
    root.option_add("*Background", bg)
    root.option_add("*Foreground", fg)
    root.option_add("*Entry*Background", accent)
    root.option_add("*Entry*Foreground", fg)
    root.option_add("*Listbox*Background", accent)
    root.option_add("*Listbox*Foreground", fg)
    root.option_add("*Text*Background", accent)
    root.option_add("*Text*Foreground", fg)
    root.option_add("*Scrollbar*Background", accent)


class WhiteSpaceApp(tk.Tk):
    """
    App shell:
    - owns settings, queue + poller, shared colors/destination
    - tabs are encapsulated as classes
    """

    PREVIEW_DEBOUNCE_MS = 800
    PREVIEW_MAX_SRC_PX = 2200
    PREVIEW_MAX_OUT_PX = 1500

    def __init__(self) -> None:
        super().__init__()
        _apply_dark_theme(self)
        self.title("WhiteSpace")
        self.minsize(900, 560)

        self.work_q: queue.Queue[tuple[str, object]] = queue.Queue()
        self._worker: Optional[object] = None

        # prevent PhotoImage GC (tabs also keep their own refs)
        self._tmp_photo_refs: list[ImageTk.PhotoImage] = []

        default_dest = Path.home() / "Desktop" / "WhiteSpace Output"
        self.single_settings, self.multi_settings = load_settings(default_destination=default_dest)

        # Shared vars (colors + destination)
        self.border_color_hex = tk.StringVar(value=_rgb_to_hex(self.single_settings.border_color))
        self.bg_color_hex = tk.StringVar(value=_rgb_to_hex(self.single_settings.background_color))
        self.dest_var = tk.StringVar(value=str(self.single_settings.destination_dir))

        self._build_ui()
        self.after(100, self._poll_queue)

    # -------------------------
    # UI
    # -------------------------
    def _build_ui(self) -> None:
        root = ttk.Frame(self, padding=12)
        root.grid(row=0, column=0, sticky="nsew")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        self.nb = ttk.Notebook(root)
        self.nb.grid(row=0, column=0, sticky="nsew")
        root.rowconfigure(0, weight=1)
        root.columnconfigure(0, weight=1)

        self.single_tab = SingleTab(app=self, notebook=self.nb)
        self.multi_tab = MultiTab(app=self, notebook=self.nb)

        # apply loaded settings
        self.single_tab.apply_settings(self.single_settings)
        self.multi_tab.apply_settings(self.multi_settings)

        # switching tabs triggers immediate preview refresh
        self.nb.bind("<<NotebookTabChanged>>", lambda _ev: (self.single_tab.refresh_preview_immediate(), self.multi_tab.refresh_preview_immediate()))

    # -------------------------
    # Shared helpers
    # -------------------------
    def get_shared_border_rgb(self) -> RGB:
        return _hex_to_rgb(self.border_color_hex.get())

    def get_shared_bg_rgb(self) -> RGB:
        return _hex_to_rgb(self.bg_color_hex.get())

    def pick_border_color(self) -> None:
        _, hex_color = colorchooser.askcolor(color=self.border_color_hex.get(), parent=self)
        if hex_color:
            self.border_color_hex.set(hex_color)
            self.single_tab.refresh_shared_swatches()
            self.multi_tab.refresh_shared_swatches()
            # immediate preview update
            self.single_tab.refresh_preview_immediate()
            self.multi_tab.refresh_preview_immediate()

    def pick_bg_color(self) -> None:
        _, hex_color = colorchooser.askcolor(color=self.bg_color_hex.get(), parent=self)
        if hex_color:
            self.bg_color_hex.set(hex_color)
            self.single_tab.refresh_shared_swatches()
            self.multi_tab.refresh_shared_swatches()
            # immediate preview update
            self.single_tab.refresh_preview_immediate()
            self.multi_tab.refresh_preview_immediate()

    def save_all_settings(self) -> None:
        """
        Persist both profiles (single + multi) with shared colors/destination.
        Tab classes call this after they validate and build settings objects.
        """
        save_settings(single=self.single_settings, multi=self.multi_settings)

    # -------------------------
    # Queue poller
    # -------------------------
    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self.work_q.get_nowait()

                # Preview events
                if kind.startswith("preview.single."):
                    self.single_tab.handle_queue_event(kind, payload)
                elif kind.startswith("preview.multi."):
                    self.multi_tab.handle_queue_event(kind, payload)

                # Processing events
                elif kind.startswith("process.single."):
                    self.single_tab.handle_queue_event(kind, payload)
                elif kind.startswith("process.multi."):
                    self.multi_tab.handle_queue_event(kind, payload)

        except queue.Empty:
            pass
        finally:
            self.after(100, self._poll_queue)

        def _apply_dark_theme(root: tk.Tk) -> None:
            """
            Apply a simple dark theme to Tk/ttk widgets.
            """
            bg = "#1e1e1e"
            fg = "#e6e6e6"
            accent = "#3a3a3a"
            highlight = "#5a5a5a"

            style = ttk.Style(root)
            # Use a platform-neutral theme as a base.
            style.theme_use("clam")

            root.configure(bg=bg)

            # Base ttk styling
            style.configure(".", background=bg, foreground=fg, fieldbackground=accent)
            style.configure("TLabel", background=bg, foreground=fg)
            style.configure("TFrame", background=bg)
            style.configure("TLabelframe", background=bg, foreground=fg)
            style.configure("TLabelframe.Label", background=bg, foreground=fg)
            style.configure("TEntry", fieldbackground=accent, foreground=fg, insertcolor=fg)
            style.configure("TButton", background=accent, foreground=fg)
            style.map("TButton", background=[("active", highlight)])
            style.configure("TNotebook", background=bg, foreground=fg)
            style.configure("TNotebook.Tab", background=accent, foreground=fg)
            style.map("TNotebook.Tab", background=[("selected", highlight)])

            # Tk widgets that don't pick up ttk styles
            root.option_add("*Background", bg)
            root.option_add("*Foreground", fg)
            root.option_add("*Entry*Background", accent)
            root.option_add("*Entry*Foreground", fg)
            root.option_add("*Listbox*Background", accent)
            root.option_add("*Listbox*Foreground", fg)
            root.option_add("*Text*Background", accent)
            root.option_add("*Text*Foreground", fg)
            root.option_add("*Scrollbar*Background", accent)