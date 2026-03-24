import io
import re
import threading


# Common Russian filler words/sounds to strip after transcription
_FILLERS = [
    r"\bэ+м+\b",
    r"\bм+\b",
    r"\bа+х+\b",
    r"\bэ+х+\b",
    r"\bну+\b",
    r"\bугу\b",
    r"\bгм+\b",
    r"\bхм+\b",
    r"\bтак\b",
    r"\bэ+\b",
    r"\bа+\b",
]
_FILLER_RE = re.compile("|".join(_FILLERS), re.IGNORECASE | re.UNICODE)
_MULTI_SPACE_RE = re.compile(r"  +")


def _remove_fillers(text: str) -> str:
    text = _FILLER_RE.sub(" ", text)
    text = _MULTI_SPACE_RE.sub(" ", text)
    return text.strip()


class Transcriber:
    """Loads faster-whisper once and transcribes audio on demand."""

    def __init__(self, config):
        self._config = config
        self._model = None
        self._model_lock = threading.Lock()
        self._ready = threading.Event()
        self._on_ready: list = []

    def load_async(self, on_ready=None):
        """Start loading model in background thread."""
        if on_ready:
            self._on_ready.append(on_ready)
        t = threading.Thread(target=self._load_model, daemon=True)
        t.start()

    def _load_model(self):
        from faster_whisper import WhisperModel

        model_size = self._config.get("model", "medium")
        device = self._config.get("device", "cuda")
        compute_type = self._config.get("compute_type", "float16")

        # Fallback to CPU if CUDA not available
        try:
            model = WhisperModel(model_size, device=device, compute_type=compute_type)
        except Exception:
            model = WhisperModel(model_size, device="cpu", compute_type="int8")
            self._config.set("device", "cpu")
            self._config.set("compute_type", "int8")

        with self._model_lock:
            self._model = model

        self._ready.set()
        for cb in self._on_ready:
            cb()

    def is_ready(self) -> bool:
        return self._ready.is_set()

    def wait_ready(self, timeout=120):
        return self._ready.wait(timeout)

    def transcribe(self, audio_bytes: bytes) -> str:
        """Transcribe WAV bytes and return cleaned Russian text."""
        if not audio_bytes:
            return ""

        with self._model_lock:
            model = self._model

        if model is None:
            return ""

        language = self._config.get("language", "ru")

        audio_file = io.BytesIO(audio_bytes)

        _transcribe_kwargs = dict(
            language=language,
            vad_filter=True,
            vad_parameters={
                "min_silence_duration_ms": 400,
                "speech_pad_ms": 200,
                "threshold": 0.4,
            },
            word_timestamps=False,
            beam_size=5,
            best_of=5,
            temperature=0.0,
            condition_on_previous_text=False,
        )

        try:
            segments, _info = model.transcribe(audio_file, **_transcribe_kwargs)
            text = " ".join(seg.text.strip() for seg in segments)
        except RuntimeError:
            # CUDA DLLs missing or incompatible at inference time — fall back to CPU.
            print("[VR] CUDA unavailable during transcription, falling back to CPU.")
            from faster_whisper import WhisperModel
            model_size = self._config.get("model", "medium")
            cpu_model = WhisperModel(model_size, device="cpu", compute_type="int8")
            self._config.set("device", "cpu")
            self._config.set("compute_type", "int8")
            with self._model_lock:
                self._model = cpu_model
            audio_file.seek(0)
            segments, _info = cpu_model.transcribe(audio_file, **_transcribe_kwargs)
            text = " ".join(seg.text.strip() for seg in segments)

        text = _remove_fillers(text)
        return text

    def transcribe_stream(self, audio_bytes: bytes) -> str:
        """Fast partial transcription for real-time streaming preview."""
        if not audio_bytes:
            return ""

        # Lock is held only to safely read the model reference — matches the
        # existing transcribe() pattern. Inference runs outside the lock.
        with self._model_lock:
            model = self._model

        if model is None:
            return ""

        language = self._config.get("language", "ru")
        audio_file = io.BytesIO(audio_bytes)

        try:
            segments, _info = model.transcribe(
                audio_file,
                language=language,
                vad_filter=True,
                vad_parameters={
                    "min_silence_duration_ms": 400,
                    "speech_pad_ms": 200,
                    "threshold": 0.4,
                },
                word_timestamps=False,
                beam_size=1,
                best_of=1,
                temperature=0.0,
                condition_on_previous_text=False,
            )
            text = " ".join(seg.text.strip() for seg in segments)
        except Exception:
            return ""

        return _remove_fillers(text)
