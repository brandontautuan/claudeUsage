"""Pin the tkinter window to the macOS desktop layer (wallpaper widget mode)."""

from __future__ import annotations

import sys
from typing import Callable

# Between wallpaper and desktop icons — feels embedded in the desktop.
DESKTOP_LEVEL = -2147483628

CAN_JOIN_ALL_SPACES = 1 << 0
STATIONARY = 1 << 4
IGNORES_CYCLE = 1 << 6


def _require_appkit():
    try:
        from AppKit import (  # type: ignore[import-untyped]
            NSApp,
            NSApplicationActivationPolicyAccessory,
            NSApplicationActivationPolicyRegular,
            NSEvent,
            NSEventModifierFlagOption,
            NSFlagsChangedMask,
        )
        from Foundation import NSObject  # type: ignore[import-untyped]
        import objc  # type: ignore[import-untyped]
    except ImportError as exc:
        raise RuntimeError(
            "Desktop widget mode needs PyObjC. Install with:\n"
            "  pip3 install pyobjc-framework-Cocoa\n"
            "Or run via /usr/bin/python3 after: python3 -m pip install pyobjc-framework-Cocoa"
        ) from exc
    return (
        NSApp,
        NSApplicationActivationPolicyAccessory,
        NSApplicationActivationPolicyRegular,
        NSEvent,
        NSEventModifierFlagOption,
        NSFlagsChangedMask,
        NSObject,
        objc,
    )


def find_ns_window(tk_root) -> object | None:
    NSApp, *_ = _require_appkit()
    tk_root.update_idletasks()
    window_id = tk_root.winfo_id()
    for window in NSApp.windows():
        if window.windowNumber() == window_id:
            return window
    return None


def apply_desktop_mode(
    tk_root,
    *,
    on_option_change: Callable[[bool], None] | None = None,
) -> object:
    """Place the window on the desktop layer and ignore mouse by default."""
    (
        NSApp,
        NSApplicationActivationPolicyAccessory,
        _NSApplicationActivationPolicyRegular,
        _NSEvent,
        NSEventModifierFlagOption,
        NSFlagsChangedMask,
        NSObject,
        objc,
    ) = _require_appkit()

    ns_window = find_ns_window(tk_root)
    if ns_window is None:
        raise RuntimeError("Could not find macOS window for widget.")

    NSApp.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    ns_window.setLevel_(DESKTOP_LEVEL)
    ns_window.setCollectionBehavior_(CAN_JOIN_ALL_SPACES | STATIONARY | IGNORES_CYCLE)
    ns_window.setIgnoresMouseEvents_(True)
    ns_window.setCanHide_(False)

    if on_option_change is None:
        return ns_window

    class _FlagsObserver(NSObject):
        def flagsChanged_(self, event) -> None:
            option = bool(event.modifierFlags() & NSEventModifierFlagOption)
            on_option_change(option)

    observer = _FlagsObserver.alloc().init()
    NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(NSFlagsChangedMask, observer.flagsChanged_)
    # Keep reference alive on the tk root.
    tk_root._desktop_observer = observer  # type: ignore[attr-defined]
    tk_root._ns_window = ns_window  # type: ignore[attr-defined]
    return ns_window


def apply_float_mode(tk_root) -> None:
    """Restore normal floating always-on-top behavior."""
    NSApp, _, _, _, _, _, _, _ = _require_appkit()
    from AppKit import NSApplicationActivationPolicyRegular  # type: ignore[import-untyped]

    NSApp.setActivationPolicy_(NSApplicationActivationPolicyRegular)
    tk_root.attributes("-topmost", True)
    ns_window = find_ns_window(tk_root)
    if ns_window is not None:
        ns_window.setLevel_(3)  # floating
        ns_window.setIgnoresMouseEvents_(False)


def available() -> bool:
    if sys.platform != "darwin":
        return False
    try:
        _require_appkit()
        return True
    except RuntimeError:
        return False
