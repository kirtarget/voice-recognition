import time
import threading

import pyperclip
import keyboard

try:
    import win32gui
    import win32con
    _WIN32 = True
except ImportError:
    _WIN32 = False


class TextInserter:
    """Saves the focused window and pastes transcribed text into it."""

    def __init__(self):
        self._saved_hwnd = None
        self._lock = threading.Lock()

    def save_focus(self):
        """Call BEFORE showing the overlay to remember the target window."""
        if _WIN32:
            with self._lock:
                self._saved_hwnd = win32gui.GetForegroundWindow()

    def insert_text(self, text: str):
        """Copy text to clipboard and paste into the previously saved window."""
        if not text:
            return

        pyperclip.copy(text)

        if not _WIN32:
            return

        with self._lock:
            hwnd = self._saved_hwnd

        if hwnd and _WIN32:
            try:
                # Check window still exists and is visible
                if win32gui.IsWindow(hwnd) and win32gui.IsWindowVisible(hwnd):
                    win32gui.SetForegroundWindow(hwnd)
                    time.sleep(0.15)  # allow OS to activate the window
                    keyboard.send("ctrl+v")
                    return
            except Exception:
                pass

        # Fallback: just paste into whatever is in focus now
        time.sleep(0.1)
        keyboard.send("ctrl+v")

    def get_current_window_title(self) -> str:
        if _WIN32:
            hwnd = win32gui.GetForegroundWindow()
            return win32gui.GetWindowText(hwnd)
        return ""
