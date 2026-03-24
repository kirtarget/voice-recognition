import threading
import keyboard


class HotkeyManager:
    """Manages a single global toggle hotkey for start/stop recording."""

    def __init__(self, config):
        self._config = config
        self._on_start = None
        self._on_stop = None
        self._recording = False
        self._lock = threading.Lock()
        self._current_hotkey = None

    def setup(self, on_start, on_stop):
        self._on_start = on_start
        self._on_stop = on_stop
        self._register(self._config.get("hotkey"))

    def _register(self, hotkey: str):
        if self._current_hotkey:
            try:
                keyboard.remove_hotkey(self._current_hotkey)
            except (KeyError, ValueError):
                pass
        self._current_hotkey = keyboard.add_hotkey(
            hotkey, self._toggle, suppress=False
        )

    def _toggle(self):
        with self._lock:
            if not self._recording:
                self._recording = True
                if self._on_start:
                    threading.Thread(target=self._on_start, daemon=True).start()
            else:
                self._recording = False
                if self._on_stop:
                    threading.Thread(target=self._on_stop, daemon=True).start()

    def rebind(self, new_hotkey: str):
        self._config.set("hotkey", new_hotkey)
        self._register(new_hotkey)

    def pause(self):
        """Temporarily remove the hotkey (e.g. during capture dialog)."""
        if self._current_hotkey:
            try:
                keyboard.remove_hotkey(self._current_hotkey)
            except (KeyError, ValueError):
                pass
            self._current_hotkey = None

    def resume(self):
        """Re-register the hotkey after pause."""
        self._register(self._config.get("hotkey"))

    def reset_state(self):
        """Call if recording was aborted externally."""
        with self._lock:
            self._recording = False
