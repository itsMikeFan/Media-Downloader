"""Global hotkey (works while other apps are focused) and reading the browser's address bar."""

import time

from PySide6.QtCore import QObject, Signal

try:
    import keyboard
except ImportError:  # the app still works without it, just with no global hotkey
    keyboard = None

ESC_PRESSES = 2  # presses of Esc after grabbing the address; leaves the address bar


class GlobalHotkey(QObject):
    # Emitted from keyboard's own thread; Qt queues it onto the UI thread.
    pressed = Signal()

    def __init__(self):
        super().__init__()
        self.handle = None

    def register(self, combo: str):
        """Returns (ok, message)."""
        self.unregister()
        if keyboard is None:
            return False, "Global hotkey unavailable: the 'keyboard' package is not installed."
        try:
            self.handle = keyboard.add_hotkey(combo, self.pressed.emit, suppress=False)
            return True, f"Hotkey active: {combo.upper()}"
        except Exception as e:
            return False, f"Couldn't set hotkey '{combo}': {e}"

    def unregister(self):
        if self.handle is not None and keyboard is not None:
            try:
                keyboard.remove_hotkey(self.handle)
            except Exception:
                pass
        self.handle = None


def copy_address_bar(process_events) -> None:
    """Send Ctrl+L, Ctrl+C, Esc to the focused browser so its URL lands on the clipboard."""
    if keyboard is None:
        return
    for k in ("ctrl", "alt", "shift", "windows"):  # let go of hotkey modifiers
        keyboard.release(k)
    time.sleep(0.05)
    keyboard.send("ctrl+l")  # focus address bar
    time.sleep(0.15)
    keyboard.send("ctrl+c")  # copy URL
    time.sleep(0.15)
    for _ in range(ESC_PRESSES):  # leave the address bar
        keyboard.send("esc")
        time.sleep(0.05)
    process_events()
