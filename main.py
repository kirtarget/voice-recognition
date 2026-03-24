"""
Voice Recognition — точка входа.

Запуск: python main.py
Горячая клавиша по умолчанию: Ctrl+Shift+Space
"""

import sys
import threading

import customtkinter as ctk

from app.config import Config
from app.audio_recorder import AudioRecorder
from app.hotkey_manager import HotkeyManager
from app.transcriber import Transcriber
from app.text_inserter import TextInserter
from app.ui.overlay import OverlayWindow
from app.ui.settings_window import SettingsWindow
from app.ui.tray import TrayIcon


ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


class VoiceRecognitionApp:
    def __init__(self):
        self.config = Config()
        self.recorder = AudioRecorder(self.config)
        self.transcriber = Transcriber(self.config)
        self.inserter = TextInserter()
        self.hotkey_manager = HotkeyManager(self.config)

        # Main (hidden) CTk root window
        self.root = ctk.CTk()
        self.root.withdraw()
        self.root.title("VoiceRecognition")

        # UI components
        self.overlay = OverlayWindow(self.root, self.recorder.rms_queue)
        self.settings_win = SettingsWindow(
            self.root,
            self.config,
            self.hotkey_manager,
            on_model_change=self._on_model_change,
        )
        self.tray = TrayIcon(
            on_settings=self.settings_win.open,
            on_quit=self._quit,
        )

        self._is_recording = False
        self._model_ready = False

    # ------------------------------------------------------------------ #
    # Startup                                                             #
    # ------------------------------------------------------------------ #

    def run(self):
        self.tray.start()

        # Load Whisper model in background
        self.transcriber.load_async(on_ready=self._on_model_ready)

        # Register hotkey
        self.hotkey_manager.setup(
            on_start=self._on_hotkey_start,
            on_stop=self._on_hotkey_stop,
        )

        # Start tkinter event loop
        self.root.mainloop()

    def _on_model_ready(self):
        self._model_ready = True
        print("[VR] Whisper model loaded. Ready.")

    def _on_model_change(self, new_model: str):
        """Reload Whisper when user picks a different model."""
        self._model_ready = False
        self.transcriber = Transcriber(self.config)
        self.recorder = AudioRecorder(self.config)
        self.overlay = OverlayWindow(self.root, self.recorder.rms_queue)
        self.transcriber.load_async(on_ready=self._on_model_ready)

    # ------------------------------------------------------------------ #
    # Recording flow                                                      #
    # ------------------------------------------------------------------ #

    def _on_hotkey_start(self):
        if not self._model_ready:
            print("[VR] Model not ready yet, ignoring.")
            return

        self._is_recording = True
        self.inserter.save_focus()
        self.overlay.show()
        self.recorder.start()

    def _on_hotkey_stop(self):
        if not self._is_recording:
            return
        self._is_recording = False

        # Stop recording
        audio_bytes = self.recorder.stop()

        if not audio_bytes:
            self.overlay.set_status("Ничего не записано")
            self.overlay.hide(delay_ms=1200)
            return

        # Transcribe in background
        self.overlay.set_status("Распознаю...")
        threading.Thread(
            target=self._transcribe_and_insert,
            args=(audio_bytes,),
            daemon=True,
        ).start()

    def _transcribe_and_insert(self, audio_bytes: bytes):
        text = self.transcriber.transcribe(audio_bytes)

        if text:
            print(f"[VR] Transcribed: {text!r}")
            # Show preview in overlay
            preview = text if len(text) <= 50 else text[:47] + "..."
            self.overlay.set_status(preview)
            self.inserter.insert_text(text)
            self.overlay.hide(delay_ms=1000)
        else:
            self.overlay.set_status("Не удалось распознать")
            self.overlay.hide(delay_ms=1500)
            self.hotkey_manager.reset_state()

    # ------------------------------------------------------------------ #
    # Quit                                                                #
    # ------------------------------------------------------------------ #

    def _quit(self):
        self.tray.stop()
        self.root.after(0, self.root.destroy)


if __name__ == "__main__":
    app = VoiceRecognitionApp()
    try:
        app.run()
    except KeyboardInterrupt:
        pass
