import io
import queue
import threading
import wave

import numpy as np
import sounddevice as sd


SAMPLE_RATE = 16000
CHANNELS = 1
DTYPE = "int16"
CHUNK_DURATION = 0.05  # seconds per callback chunk


class AudioRecorder:
    """Captures microphone audio and streams RMS levels for visualization."""

    def __init__(self, config):
        self._config = config
        self._frames: list[np.ndarray] = []
        self._stream: sd.InputStream | None = None
        self._lock = threading.Lock()
        self.rms_queue: queue.Queue[float] = queue.Queue(maxsize=50)

    def _callback(self, indata: np.ndarray, frames: int, time, status):
        chunk = indata.copy().flatten()
        with self._lock:
            self._frames.append(chunk)

        # Compute RMS for waveform animation (normalised 0.0–1.0)
        rms = float(np.sqrt(np.mean(chunk.astype(np.float32) ** 2)))
        rms_normalised = min(rms / 8000.0, 1.0)
        try:
            self.rms_queue.put_nowait(rms_normalised)
        except queue.Full:
            pass

    def start(self):
        with self._lock:
            self._frames.clear()

        # Drain old RMS values
        while not self.rms_queue.empty():
            try:
                self.rms_queue.get_nowait()
            except queue.Empty:
                break

        device_index = self._config.get("microphone_index")
        blocksize = int(SAMPLE_RATE * CHUNK_DURATION)

        self._stream = sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=CHANNELS,
            dtype=DTYPE,
            blocksize=blocksize,
            device=device_index,
            callback=self._callback,
        )
        self._stream.start()

    def stop(self) -> bytes:
        """Stop recording and return WAV audio bytes."""
        if self._stream:
            self._stream.stop()
            self._stream.close()
            self._stream = None

        with self._lock:
            frames = list(self._frames)

        if not frames:
            return b""

        audio = np.concatenate(frames).astype(np.int16)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(CHANNELS)
            wf.setsampwidth(2)  # int16 = 2 bytes
            wf.setframerate(SAMPLE_RATE)
            wf.writeframes(audio.tobytes())
        return buf.getvalue()

    def get_partial_audio(self) -> bytes:
        """Return WAV-encoded copy of audio captured so far (non-destructive)."""
        with self._lock:
            frames = list(self._frames)

        if not frames:
            return b""

        audio = np.concatenate(frames).astype(np.int16)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(CHANNELS)
            wf.setsampwidth(2)
            wf.setframerate(SAMPLE_RATE)
            wf.writeframes(audio.tobytes())
        return buf.getvalue()

    @staticmethod
    def list_devices() -> list[dict]:
        """Return list of input devices for settings UI."""
        devices = sd.query_devices()
        result = []
        for i, dev in enumerate(devices):
            if dev["max_input_channels"] > 0:
                result.append({"index": i, "name": dev["name"]})
        return result
