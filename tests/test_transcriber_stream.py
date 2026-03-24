import pytest
from unittest.mock import MagicMock, patch


def test_transcribe_stream_returns_string(tmp_path):
    """transcribe_stream returns a str (mocked model)."""
    from app.config import Config
    from app.transcriber import Transcriber

    config = Config()
    t = Transcriber(config)

    # Inject a mock model
    mock_model = MagicMock()
    mock_seg = MagicMock()
    mock_seg.text = " hello world"
    mock_model.transcribe.return_value = ([mock_seg], MagicMock())
    t._model = mock_model
    t._ready.set()

    import io, wave, numpy as np
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(np.zeros(16000, dtype=np.int16).tobytes())
    audio_bytes = buf.getvalue()

    result = t.transcribe_stream(audio_bytes)
    assert isinstance(result, str)
    assert "hello world" in result


def test_transcribe_stream_uses_fast_params():
    """transcribe_stream passes beam_size=1, best_of=1."""
    from app.config import Config
    from app.transcriber import Transcriber

    config = Config()
    t = Transcriber(config)

    mock_model = MagicMock()
    mock_model.transcribe.return_value = ([], MagicMock())
    t._model = mock_model
    t._ready.set()

    import io, wave, numpy as np
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(np.zeros(800, dtype=np.int16).tobytes())

    t.transcribe_stream(buf.getvalue())

    call_kwargs = mock_model.transcribe.call_args[1]
    assert call_kwargs["beam_size"] == 1
    assert call_kwargs["best_of"] == 1


def test_transcribe_stream_empty_audio():
    from app.config import Config
    from app.transcriber import Transcriber

    config = Config()
    t = Transcriber(config)
    t._ready.set()
    result = t.transcribe_stream(b"")
    assert result == ""
