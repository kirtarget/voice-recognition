"""
Voice Recognition — точка входа.

Запуск: python main.py
Горячая клавиша по умолчанию: Ctrl+Shift+Space
"""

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

        self.root = ctk.CTk()
        self.root.withdraw()
        self.root.title("VoiceRecognition")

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

        # Streaming state
        self._stream_stop: threading.Event | None = None
        self._stream_thread: threading.Thread | None = None
        self._last_streamed: str = ""

    # ------------------------------------------------------------------ #
    # Startup                                                             #
    # ------------------------------------------------------------------ #

    def run(self):
        self.tray.start()
        self.transcriber.load_async(on_ready=self._on_model_ready)
        self.hotkey_manager.setup(
            on_start=self._on_hotkey_start,
            on_stop=self._on_hotkey_stop,
        )
        self.root.mainloop()

    def _on_model_ready(self):
        self._model_ready = True
        print("[VR] Whisper model loaded. Ready.")

    def _on_model_change(self, new_model: str):
        """Reload Whisper when user picks a different model."""
        # Stop streaming thread before recreating components
        if self._stream_stop:
            self._stream_stop.set()
        if self._stream_thread and self._stream_thread.is_alive():
            self._stream_thread.join(timeout=5.0)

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

        # Stop any lingering stream thread from rapid back-to-back presses
        if self._stream_stop:
            self._stream_stop.set()
        if self._stream_thread and self._stream_thread.is_alive():
            self._stream_thread.join(timeout=2.0)

        self._is_recording = True
        self._last_streamed = ""
        self.inserter.save_focus()
        self.overlay.show()
        self.overlay.set_state("recording")
        self.recorder.start()

        # Start streaming transcription loop
        interval = 1.5 if self.config.get("device", "cuda") == "cuda" else 3.0
        self._stream_stop = threading.Event()
        self._stream_thread = threading.Thread(
            target=self._stream_loop,
            args=(self._stream_stop, interval),
            daemon=True,
        )
        self._stream_thread.start()

    def _on_hotkey_stop(self):
        if not self._is_recording:
            return
        self._is_recording = False

        # Signal streaming loop to stop
        if self._stream_stop:
            self._stream_stop.set()

        audio_bytes = self.recorder.stop()

        if not audio_bytes:
            self.overlay.set_state("error")
            self.overlay.set_status("Ничего не записано")
            self.overlay.hide(delay_ms=1200)
            return

        self.overlay.set_state("transcribing")
        threading.Thread(
            target=self._transcribe_and_insert,
            args=(audio_bytes,),
            daemon=True,
        ).start()

    def _stream_loop(self, stop_event: threading.Event, interval: float):
        prev_text = ""
        while not stop_event.is_set():
            stop_event.wait(timeout=interval)
            if stop_event.is_set():
                break
            audio = self.recorder.get_partial_audio()
            if not audio:
                continue
            partial = self.transcriber.transcribe_stream(audio)
            if not partial:
                continue
            if partial.startswith(prev_text):
                new_part = partial[len(prev_text):].strip()
                if new_part:
                    self.overlay.append_text(new_part)
            else:
                # Whisper corrected earlier words
                self.overlay.replace_text(partial)
            prev_text = partial
            self._last_streamed = partial

    def _transcribe_and_insert(self, audio_bytes: bytes):
        text = self.transcriber.transcribe(audio_bytes)

        if text:
            print(f"[VR] Transcribed: {text!r}")
            self.overlay.set_state("success")      # color change first
            if text.strip() != self._last_streamed.strip():
                self.overlay.replace_text(text)    # only update if final differs
            self.inserter.insert_text(text)
            self.overlay.hide(delay_ms=800)
        else:
            self.overlay.set_state("error")        # color change first
            self.overlay.set_status("Не удалось распознать")
            self.overlay.hide(delay_ms=1500)
            self.hotkey_manager.reset_state()

    # ------------------------------------------------------------------ #
    # Quit                                                                #
    # ------------------------------------------------------------------ #

    def _quit(self):
        if self._stream_stop:
            self._stream_stop.set()
        self.tray.stop()
        self.root.after(0, self.root.destroy)


if __name__ == "__main__":
    app = VoiceRecognitionApp()
    try:
        app.run()
    except KeyboardInterrupt:
        pass
