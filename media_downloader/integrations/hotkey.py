"""Global hotkey and reading the browser's address bar, using only documented Windows APIs.

The hotkey uses RegisterHotKey: Windows tells the app when that one combination is pressed.
Unlike a low-level keyboard hook, the app never sees any other keystroke."""

import ctypes
import sys
import time
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, Signal

WM_HOTKEY = 0x0312
HOTKEY_ID = 0x4D44  # any app-unique id
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000

MODIFIERS = {"ctrl": MOD_CONTROL, "control": MOD_CONTROL, "alt": MOD_ALT, "shift": MOD_SHIFT,
             "win": MOD_WIN, "windows": MOD_WIN, "meta": MOD_WIN}
KEYS = {
    "space": 0x20, "enter": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B,
    "backspace": 0x08, "insert": 0x2D, "ins": 0x2D, "delete": 0x2E, "del": 0x2E,
    "home": 0x24, "end": 0x23, "pageup": 0x21, "pgup": 0x21, "pagedown": 0x22, "pgdown": 0x22,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "pause": 0x13,
    "print": 0x2C, "printscreen": 0x2C, "scrolllock": 0x91,
}
KEYS.update({f"f{n}": 0x6F + n for n in range(1, 25)})
KEYS.update({f"num{n}": 0x60 + n for n in range(10)})
KEYS.update({c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"})


def parse_hotkey(combo: str):
    """'ctrl+shift+d' / 'F9' / 'Ctrl+PgDown' -> (modifiers, virtual key). Raises ValueError."""
    parts = [p.strip().lower() for p in (combo or "").replace(" ", "").split("+") if p.strip()]
    if not parts:
        raise ValueError("No key given.")
    mods = 0
    for p in parts[:-1]:
        if p not in MODIFIERS:
            raise ValueError(f"Unknown modifier '{p}'. Use Ctrl, Alt, Shift or Win.")
        mods |= MODIFIERS[p]
    key = parts[-1]
    if key in MODIFIERS:
        raise ValueError("Add a key after the modifier, for example Ctrl+Shift+D.")
    if key not in KEYS:
        raise ValueError(f"Unsupported key '{key}'. Use a letter, digit, F1-F24 or a navigation key.")
    return mods, KEYS[key]


class _HotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def nativeEventFilter(self, event_type, message):
        if bytes(event_type) in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                self.callback()
                return True, 0
        return False, 0


class GlobalHotkey(QObject):
    pressed = Signal()

    def __init__(self):
        super().__init__()
        self.active = False
        self.filter = None
        if sys.platform == "win32":
            self.filter = _HotkeyFilter(self.pressed.emit)
            QCoreApplication.instance().installNativeEventFilter(self.filter)

    def register(self, combo: str):
        """Returns (ok, message). Must be called on the UI thread (the hotkey belongs to that thread)."""
        self.unregister()
        if sys.platform != "win32":
            return False, "Global hotkeys are only supported on Windows."
        try:
            mods, vk = parse_hotkey(combo)
        except ValueError as e:
            return False, f"Couldn't set hotkey '{combo}': {e}"
        if not ctypes.windll.user32.RegisterHotKey(None, HOTKEY_ID, mods | MOD_NOREPEAT, vk):
            return False, (f"Couldn't set hotkey '{combo.upper()}': another app is already using it. "
                           "Pick a different one in Settings.")
        self.active = True
        return True, f"Hotkey active: {combo.upper()}"

    def unregister(self):
        if self.active:
            ctypes.windll.user32.UnregisterHotKey(None, HOTKEY_ID)
        self.active = False


# ---------- Reading the focused browser's address bar ----------
KEYEVENTF_KEYUP = 0x2
VK_CONTROL, VK_MENU, VK_SHIFT, VK_LWIN, VK_RWIN, VK_ESCAPE = 0x11, 0x12, 0x10, 0x5B, 0x5C, 0x1B
ESC_PRESSES = 2  # leaves the address bar


def _tap(vk: int, ctrl: bool = False):
    user32 = ctypes.windll.user32
    if ctrl:
        user32.keybd_event(VK_CONTROL, 0, 0, 0)
    user32.keybd_event(vk, 0, 0, 0)
    user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
    if ctrl:
        user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)


def copy_address_bar(process_events) -> None:
    """Only on the user's hotkey press: Ctrl+L, Ctrl+C, Esc in the focused browser puts its URL on the clipboard."""
    if sys.platform != "win32":
        return
    user32 = ctypes.windll.user32
    for vk in (VK_CONTROL, VK_MENU, VK_SHIFT, VK_LWIN, VK_RWIN):  # let go of the hotkey's modifiers
        user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
    time.sleep(0.05)
    _tap(ord("L"), ctrl=True)  # focus address bar
    time.sleep(0.15)
    _tap(ord("C"), ctrl=True)  # copy URL
    time.sleep(0.15)
    for _ in range(ESC_PRESSES):
        _tap(VK_ESCAPE)
        time.sleep(0.05)
    process_events()
