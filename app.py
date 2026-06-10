#!/usr/bin/env python3
"""Claude usage meter — macOS desktop wallpaper widget."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tkinter as tk
import tkinter.font as tkfont
from tkinter import Menu

from usage import UsageSnapshot, fetch_usage

try:
    import desktop
except ImportError:
    desktop = None  # type: ignore[assignment]

ASSETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
ICON_PATH = os.path.join(ASSETS_DIR, "claude-icon.png")

REFRESH_SECONDS = 60
CONFIG_PATH = os.path.expanduser("~/.claude-usage-meter.json")

WINDOW_KEYS = (
    ("5-hour session", "five_hour"),
    ("7-day all models", "seven_day"),
    ("7-day Sonnet", "seven_day_sonnet"),
    ("7-day Opus", "seven_day_opus"),
)

# Anthropic / Claude dark theme
BG = "#141413"
SURFACE = "#3D3D3A"
SURFACE_ELEVATED = "#5E5D59"
FG = "#FAF9F5"
FG_MUTED = "#B0AEA5"
FG_TERTIARY = "#87867F"
CLAY = "#D97757"
ACCENT = "#C6613F"
OLIVE = "#788C5D"
KRAFT = "#D4A27F"
FIG = "#C46686"
CLAWD_BODY = "#D97757"
CLAWD_SHADE = "#B86548"
CLAWD_EYE = "#141413"

FONT_SERIF = ("Iowan Old Style", "Georgia", "Times")
FONT_SANS = ("Helvetica Neue", "Helvetica", "Arial")

# Clawd — Claude Code's pixel mascot (simplified from the terminal art).
CLAWD_PIXELS = (
    "....*....",
    "...***...",
    "..*****..",
    ".***.***.",
    "*********",
    ".*******.",
    "..*.*.*..",
    ".**...**.",
    "..*...*..",
)


def _font(families: tuple[str, ...], size: int) -> tuple[str, int]:
    available = set(tkfont.families())
    for family in families:
        if family in available:
            return (family, size)
    return (families[-1], size)


def _hex_for_pct(pct: int) -> str:
    if pct >= 90:
        return FIG
    if pct >= 70:
        return CLAY
    if pct >= 40:
        return KRAFT
    return OLIVE


def _short_label(label: str) -> str:
    if label == "5-hour session":
        return "Session"
    if label == "7-day all models":
        return "7-day"
    if label == "7-day Sonnet":
        return "Sonnet"
    if label == "7-day Opus":
        return "Opus"
    return label


def _load_config() -> dict:
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {}


def _save_config(**updates) -> None:
    data = _load_config()
    data.update(updates)
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except OSError:
        pass


def _load_position() -> tuple[int, int] | None:
    data = _load_config()
    try:
        return int(data["x"]), int(data["y"])
    except (KeyError, TypeError, ValueError):
        return None


class ClawdCanvas(tk.Canvas):
    """Draw Clawd, the Claude Code pixel mascot."""

    def __init__(self, master: tk.Misc, *, size: int = 72) -> None:
        super().__init__(
            master,
            width=size,
            height=size,
            bg=BG,
            highlightthickness=0,
            bd=0,
        )
        self._size = size
        self.draw()

    def draw(self) -> None:
        self.delete("all")
        rows = len(CLAWD_PIXELS)
        cols = len(CLAWD_PIXELS[0])
        px = self._size / cols
        for y, row in enumerate(CLAWD_PIXELS):
            for x, cell in enumerate(row):
                if cell != "*":
                    continue
                fill = CLAWD_BODY
                if y >= 5:
                    fill = CLAWD_SHADE
                if y == 6 and x in (2, 6):
                    fill = CLAWD_EYE
                self.create_rectangle(
                    x * px,
                    y * px,
                    (x + 1) * px,
                    (y + 1) * px,
                    fill=fill,
                    outline=fill,
                )


class ProgressBar(tk.Frame):
    def __init__(self, master: tk.Misc, *, height: int = 6) -> None:
        super().__init__(master, bg=BG, height=height)
        self.pack_propagate(False)
        self.configure(height=height)
        self._track = tk.Frame(self, bg=SURFACE, height=height)
        self._track.pack(fill="both", expand=True)
        self._fill = tk.Frame(self._track, bg=CLAY, height=height)
        self._fill.place(relx=0, rely=0, relheight=1, relwidth=0)

    def set(self, pct: float, color: str) -> None:
        width = max(0.0, min(1.0, pct / 100.0))
        self._fill.configure(bg=color)
        self._fill.place(relx=0, rely=0, relheight=1, relwidth=width)


class UsageWidget:
    WIDTH = 300
    HEIGHT = 220

    def __init__(self, *, mode: str = "desktop") -> None:
        self.mode = mode
        self._clickthrough = mode == "desktop"
        self._icon_image: tk.PhotoImage | None = None

        self.root = tk.Tk()
        self.root.title("Claude Usage")
        self.root.overrideredirect(True)
        self.root.configure(bg=BG, highlightthickness=0)
        self.root.attributes("-alpha", 0.88 if mode == "desktop" else 0.98)

        x, y = _load_position() or self._default_position()
        self.root.geometry(f"{self.WIDTH}x{self.HEIGHT}+{x}+{y}")

        self._drag_x = 0
        self._drag_y = 0

        self._build_ui()
        self._bind_drag(self.root)
        self._bind_context_menu(self.root)

        self.root.after(150, self._apply_window_mode)
        self.refresh()
        self.root.after(REFRESH_SECONDS * 1000, self._schedule_refresh)

    def _default_position(self) -> tuple[int, int]:
        self.root.update_idletasks()
        return 32, self.root.winfo_screenheight() - self.HEIGHT - 80

    def _apply_window_mode(self) -> None:
        if self.mode == "desktop" and desktop and desktop.available():
            def on_option(pressed: bool) -> None:
                self._clickthrough = not pressed
                ns_window = getattr(self.root, "_ns_window", None)
                if ns_window is not None:
                    ns_window.setIgnoresMouseEvents_(not pressed)

            desktop.apply_desktop_mode(self.root, on_option_change=on_option)
            self.root.attributes("-topmost", False)
            return

        if self.mode == "desktop":
            print(
                "Desktop mode unavailable (install pyobjc-framework-Cocoa). "
                "Using floating window instead.",
                file=sys.stderr,
            )
            self.mode = "float"

        if desktop and desktop.available():
            desktop.apply_float_mode(self.root)
        else:
            self.root.attributes("-topmost", True)

    def _build_ui(self) -> None:
        header = tk.Frame(self.root, bg=BG)
        header.pack(fill="x", padx=14, pady=(12, 0))

        brand = tk.Frame(header, bg=BG)
        brand.pack(side="left")

        ClawdCanvas(brand, size=52).pack(side="left", padx=(0, 10))

        title_col = tk.Frame(brand, bg=BG)
        title_col.pack(side="left")
        tk.Label(
            title_col,
            text="Claude",
            bg=BG,
            fg=FG,
            font=_font(FONT_SERIF, 16),
        ).pack(anchor="w")
        tk.Label(
            title_col,
            text="usage",
            bg=BG,
            fg=FG_MUTED,
            font=_font(FONT_SANS, 11),
        ).pack(anchor="w")

        self.updated_label = tk.Label(
            header,
            text="",
            bg=BG,
            fg=FG_TERTIARY,
            font=_font(FONT_SANS, 10),
        )
        self.updated_label.pack(side="right", anchor="ne")

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=14, pady=(8, 12))

        hero = tk.Frame(body, bg=BG)
        hero.pack(fill="x")

        self.pct_label = tk.Label(
            hero,
            text="—",
            bg=BG,
            fg=CLAY,
            font=_font(FONT_SERIF, 42),
        )
        self.pct_label.pack(side="left", anchor="s")

        meta = tk.Frame(hero, bg=BG)
        meta.pack(side="left", padx=(10, 0), anchor="s", pady=(0, 6))
        self.primary_label = tk.Label(
            meta,
            text="Loading…",
            bg=BG,
            fg=FG_MUTED,
            font=_font(FONT_SANS, 11),
        )
        self.primary_label.pack(anchor="w")
        self.primary_bar = ProgressBar(meta, height=6)
        self.primary_bar.pack(fill="x", pady=(4, 0), ipadx=40)

        self.row_labels: dict[str, tk.Label] = {}
        self.row_bars: dict[str, ProgressBar] = {}

        rows = tk.Frame(body, bg=BG)
        rows.pack(fill="x", pady=(10, 0))
        for label, _ in WINDOW_KEYS[1:]:
            row = tk.Frame(rows, bg=BG)
            row.pack(fill="x", pady=2)
            tk.Label(
                row,
                text=_short_label(label),
                bg=BG,
                fg=FG_TERTIARY,
                font=_font(FONT_SANS, 10),
                width=7,
                anchor="w",
            ).pack(side="left")
            pct = tk.Label(
                row,
                text="—",
                bg=BG,
                fg=FG,
                font=_font(FONT_SANS, 10),
                width=4,
                anchor="e",
            )
            pct.pack(side="right")
            bar = ProgressBar(row, height=3)
            bar.pack(side="left", fill="x", expand=True, padx=(6, 6))
            self.row_labels[label] = pct
            self.row_bars[label] = bar

        self.error_label = tk.Label(
            body,
            text="",
            bg=BG,
            fg=FIG,
            font=_font(FONT_SANS, 10),
            wraplength=self.WIDTH - 28,
            justify="left",
        )

        self.menu = Menu(
            self.root,
            tearoff=0,
            bg=SURFACE,
            fg=FG,
            activebackground=ACCENT,
            activeforeground=FG,
            borderwidth=0,
        )
        self.menu.add_command(label="Refresh", command=self.refresh)
        self.menu.add_command(
            label="Open Claude Settings",
            command=lambda: os.system('open "https://claude.ai/settings/usage"'),
        )
        if self.mode == "desktop":
            self.menu.add_command(label="Move widget…", command=self._enter_place_mode)
        self.menu.add_separator()
        self.menu.add_command(label="Quit", command=self.quit)

    def _enter_place_mode(self) -> None:
        _save_config(mode="place")
        script = os.path.abspath(__file__)
        os.execv(sys.executable, [sys.executable, script, "--place"])

    def _finish_place(self) -> None:
        _save_config(x=self.root.winfo_x(), y=self.root.winfo_y(), mode="desktop")
        script = os.path.abspath(__file__)
        os.execv(sys.executable, [sys.executable, script, "--desktop"])

    def _bind_drag(self, widget: tk.Misc) -> None:
        widget.bind("<Button-1>", self._start_drag, add="+")
        widget.bind("<B1-Motion>", self._on_drag, add="+")
        for child in widget.winfo_children():
            self._bind_drag(child)

    def _bind_context_menu(self, widget: tk.Misc) -> None:
        widget.bind("<Button-2>", self._show_menu, add="+")
        widget.bind("<Control-Button-1>", self._show_menu, add="+")
        for child in widget.winfo_children():
            self._bind_context_menu(child)

    def _start_drag(self, event: tk.Event) -> None:
        if self._clickthrough:
            return
        self._drag_x = event.x_root - self.root.winfo_x()
        self._drag_y = event.y_root - self.root.winfo_y()

    def _on_drag(self, event: tk.Event) -> None:
        if self._clickthrough:
            return
        x = event.x_root - self._drag_x
        y = event.y_root - self._drag_y
        self.root.geometry(f"+{x}+{y}")

    def _show_menu(self, event: tk.Event) -> None:
        if self._clickthrough:
            return
        self.menu.tk_popup(event.x_root, event.y_root)

    def _schedule_refresh(self) -> None:
        self.refresh()
        self.root.after(REFRESH_SECONDS * 1000, self._schedule_refresh)

    def _apply_snapshot(self, snapshot: UsageSnapshot) -> None:
        if snapshot.error:
            self.pct_label.configure(text="—", fg=FG_TERTIARY)
            self.primary_label.configure(text="Unable to fetch usage")
            self.primary_bar.set(0, SURFACE)
            self.error_label.configure(text=snapshot.error)
            self.error_label.pack(anchor="w", pady=(8, 0))
            self.updated_label.configure(text="")
            for label, _ in WINDOW_KEYS[1:]:
                self.row_labels[label].configure(text="—")
                self.row_bars[label].set(0, SURFACE)
            return

        self.error_label.pack_forget()
        color = _hex_for_pct(snapshot.primary_pct)
        self.pct_label.configure(text=f"{snapshot.primary_pct}%", fg=color)
        self.primary_label.configure(text="5-hour session")
        self.primary_bar.set(snapshot.primary_pct, color)
        self.updated_label.configure(
            text=snapshot.fetched_at.astimezone().strftime("%-I:%M %p")
        )

        by_label = {window.label: window for window in snapshot.windows}
        for label, _ in WINDOW_KEYS[1:]:
            window = by_label.get(label)
            if window is None:
                self.row_labels[label].configure(text="n/a")
                self.row_bars[label].set(0, SURFACE)
                continue
            pct = round(window.utilization)
            self.row_labels[label].configure(text=f"{pct}%")
            self.row_bars[label].set(pct, _hex_for_pct(pct))

    def refresh(self) -> None:
        self._apply_snapshot(fetch_usage())

    def quit(self) -> None:
        _save_config(x=self.root.winfo_x(), y=self.root.winfo_y(), mode=self.mode)
        self.root.destroy()

    def run(self) -> None:
        if self.mode == "place":
            hint = tk.Label(
                self.root,
                text="Drag to position · Right-click when done",
                bg=CLAY,
                fg=FG,
                font=_font(FONT_SANS, 10),
                padx=8,
                pady=4,
            )
            hint.pack(fill="x", side="bottom")
            self.menu.add_command(label="Done placing", command=self._finish_place)

        self.root.mainloop()



def _parse_args() -> argparse.Namespace:
    config_mode = _load_config().get("mode", "desktop")
    parser = argparse.ArgumentParser(description="Claude usage desktop widget")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--desktop",
        action="store_true",
        help="Embed on the wallpaper layer (default)",
    )
    mode.add_argument(
        "--float",
        action="store_true",
        help="Floating always-on-top window",
    )
    mode.add_argument(
        "--place",
        action="store_true",
        help="Drag to position, then restart in desktop mode",
    )
    args = parser.parse_args()
    if args.place:
        args.resolved_mode = "place"
    elif args.float:
        args.resolved_mode = "float"
    elif args.desktop:
        args.resolved_mode = "desktop"
    else:
        args.resolved_mode = config_mode if config_mode in {"desktop", "float", "place"} else "desktop"
    return args


def main() -> None:
    if sys.platform != "darwin":
        print("This app only runs on macOS.", file=sys.stderr)
        sys.exit(1)
    args = _parse_args()
    UsageWidget(mode=args.resolved_mode).run()


if __name__ == "__main__":
    main()
