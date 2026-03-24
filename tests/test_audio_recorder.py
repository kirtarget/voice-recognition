import io
import wave
import threading
import numpy as np
import pytest

from app.config import Config
from app.audio_recorder import AudioRecorder, SAMPLE_RATE, CHANNELS


def _make_recorder_with_frames(n_frames: int) -> AudioRecorder:
    """Helper: create a recorder with n_frames of silence pre-loaded."""
    config = Config()
    rec = AudioRecorder(config)
    chunk = np.zeros(800, dtype=np.int16)
    for _ in range(n_frames):
        rec._frames.append(chunk)
    return rec


def test_get_partial_audio_returns_wav_bytes():
    rec = _make_recorder_with_frames(10)
    data = rec.get_partial_audio()
    assert isinstance(data, bytes)
    assert len(data) > 0
    # Should be valid WAV
    buf = io.BytesIO(data)
    with wave.open(buf, "rb") as wf:
        assert wf.getnchannels() == CHANNELS
        assert wf.getframerate() == SAMPLE_RATE


def test_get_partial_audio_empty_when_no_frames():
    config = Config()
    rec = AudioRecorder(config)
    data = rec.get_partial_audio()
    assert data == b""


def test_get_partial_audio_does_not_clear_frames():
    rec = _make_recorder_with_frames(5)
    rec.get_partial_audio()
    assert len(rec._frames) == 5  # frames still present — recording can continue


def test_get_partial_audio_thread_safe():
    """Concurrent reads should not raise."""
    rec = _make_recorder_with_frames(20)
    results = []
    errors = []

    def read():
        try:
            results.append(rec.get_partial_audio())
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=read) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == [], f"Thread errors: {errors}"
    assert all(isinstance(r, bytes) for r in results)
