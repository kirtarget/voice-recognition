# Punctuation Restoration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add automatic punctuation restoration to transcribed Russian text using `deepmultilingualpunctuation` as a post-processing step after faster-whisper transcription.

**Architecture:** A new `PunctuationRestorer` class loads the XLM-RoBERTa punctuation model asynchronously at startup. It is injected into `Transcriber` as an optional dependency and called after filler removal in `transcribe()`. The restorer is owned by `VoiceRecognitionApp` so it survives Whisper model reloads.

**Tech Stack:** `deepmultilingualpunctuation==1.0.3`, `transformers` (transitive), `torch` (already present), `pytest` for tests.

**Spec:** `docs/superpowers/specs/2026-03-24-punctuation-restoration-design.md`

---

## File Map

| Action | File | Responsibility |
|--------|------|----------------|
| Create | `app/punctuation_restorer.py` | `PunctuationRestorer` class — async load, `restore()` |
| Create | `tests/test_punctuation_restorer.py` | Unit tests for `PunctuationRestorer` |
| Create | `tests/test_transcriber_punctuation.py` | Integration tests for `Transcriber` + punctuator wiring |
| Modify | `requirements.txt` | Add `deepmultilingualpunctuation==1.0.3` |
| Modify | `app/config.py` | Add `"punctuation": True` to `DEFAULTS` |
| Modify | `app/transcriber.py` | Accept `punctuator` kwarg, call `restore()` after filler removal |
| Modify | `main.py` | Create `self.punctuator`, inject into `Transcriber`, fix `_on_model_change` |

---

## Task 1: Install dependency and verify CUDA

**Files:**
- Modify: `requirements.txt`

- [ ] **Step 1: Record current torch version**

```bash
python -c "import torch; print(torch.__version__, torch.cuda.is_available())"
```

Note the output. Example: `2.1.0+cu118 True`

- [ ] **Step 2: Check available version on PyPI**

```bash
pip index versions deepmultilingualpunctuation 2>/dev/null | head -5
```

If `1.0.3` is not available, use the latest available version and update the pin in all subsequent steps.

- [ ] **Step 3: Install the library**

```bash
pip install deepmultilingualpunctuation==1.0.3
```

- [ ] **Step 4: Verify CUDA still works**

```bash
python -c "import torch; assert torch.cuda.is_available(), 'CUDA BROKEN'; print('CUDA OK')"
```

Expected: `CUDA OK`. If CUDA is broken, run:
```bash
pip install torch==<version-from-step-1> --index-url https://download.pytorch.org/whl/cu118
```
Then re-run the check.

- [ ] **Step 5: Verify the library imports**

```bash
python -c "from deepmultilingualpunctuation import PunctuationModel; print('import OK')"
```

Expected: `import OK`

- [ ] **Step 6: Add to requirements.txt**

Open `requirements.txt` and add at the end:
```
deepmultilingualpunctuation==1.0.3
```

If you had to pin torch in step 4, add that pin too (e.g., `torch==2.1.0+cu118`).

- [ ] **Step 7: Commit**

```bash
git add requirements.txt
git commit -m "deps: add deepmultilingualpunctuation==1.0.3 for punctuation restoration"
```

---

## Task 2: Create PunctuationRestorer

**Files:**
- Create: `app/punctuation_restorer.py`
- Create: `tests/test_punctuation_restorer.py`

- [ ] **Step 1: Create tests directory if missing**

```bash
ls tests/ 2>/dev/null || mkdir tests && touch tests/__init__.py
```

- [ ] **Step 2: Write failing tests**

Create `tests/test_punctuation_restorer.py`:

```python
import threading
from unittest.mock import MagicMock, patch
import pytest

from app.punctuation_restorer import PunctuationRestorer


class FakeConfig:
    def get(self, key, default=None):
        return {"punctuation": True, "device": "cpu"}.get(key, default)


def test_restore_returns_text_unchanged_when_not_loaded():
    """restore() must not block and must return text as-is before model loads."""
    restorer = PunctuationRestorer(FakeConfig())
    # Do NOT call load_async — model is not loaded
    result = restorer.restore("привет как дела")
    assert result == "привет как дела"


def test_restore_returns_text_unchanged_on_import_error():
    """If deepmultilingualpunctuation is not installed, restore() degrades silently."""
    restorer = PunctuationRestorer(FakeConfig())
    # Simulate the model having failed to load
    restorer._failed = True
    result = restorer.restore("привет как дела")
    assert result == "привет как дела"


def test_restore_applies_punctuation_when_ready():
    """restore() calls the underlying model and returns its output."""
    restorer = PunctuationRestorer(FakeConfig())

    mock_model = MagicMock()
    mock_model.restore_punctuation.return_value = "Привет. Как дела?"
    restorer._model = mock_model
    restorer._ready.set()

    result = restorer.restore("привет как дела")
    assert result == "Привет. Как дела?"
    mock_model.restore_punctuation.assert_called_once_with("привет как дела")


def test_restore_returns_text_unchanged_on_inference_error():
    """If model.restore_punctuation raises, restore() returns original text."""
    restorer = PunctuationRestorer(FakeConfig())

    mock_model = MagicMock()
    mock_model.restore_punctuation.side_effect = RuntimeError("boom")
    restorer._model = mock_model
    restorer._ready.set()

    result = restorer.restore("привет как дела")
    assert result == "привет как дела"


def test_restore_empty_string():
    """restore() with empty string returns empty string immediately."""
    restorer = PunctuationRestorer(FakeConfig())
    assert restorer.restore("") == ""


def test_is_ready_false_before_load():
    restorer = PunctuationRestorer(FakeConfig())
    assert not restorer.is_ready()


def test_is_ready_true_after_model_set():
    restorer = PunctuationRestorer(FakeConfig())
    restorer._model = MagicMock()
    restorer._ready.set()
    assert restorer.is_ready()
```

- [ ] **Step 3: Run tests to verify they fail**

```bash
python -m pytest tests/test_punctuation_restorer.py -v
```

Expected: `ImportError` or `ModuleNotFoundError` — `app/punctuation_restorer.py` does not exist yet.

- [ ] **Step 4: Implement PunctuationRestorer**

Create `app/punctuation_restorer.py`:

```python
import threading


class PunctuationRestorer:
    """Loads deepmultilingualpunctuation once and restores punctuation on demand.

    Mirrors the Transcriber loading pattern. restore() is non-blocking:
    returns text unchanged if the model is still loading or unavailable.
    """

    def __init__(self, config):
        self._config = config
        self._model = None
        self._model_lock = threading.Lock()
        self._ready = threading.Event()
        self._failed = False

    def load_async(self):
        """Start loading the punctuation model in a background thread."""
        t = threading.Thread(target=self._load_model, daemon=True)
        t.start()

    def _load_model(self):
        try:
            import torch
            from deepmultilingualpunctuation import PunctuationModel

            device = "cuda" if torch.cuda.is_available() else "cpu"
            model = PunctuationModel(model="kredor/punctuate-all", device=device)

            with self._model_lock:
                self._model = model

            self._ready.set()
            print("[VR] Punctuation model loaded.")
        except Exception as exc:
            self._failed = True
            print(f"[VR] Punctuation model failed to load: {exc}. Punctuation disabled.")

    def is_ready(self) -> bool:
        return self._ready.is_set()

    def restore(self, text: str) -> str:
        """Return text with punctuation restored.

        Returns text unchanged if: model not ready, model failed to load,
        input is empty, or inference raises.
        """
        if not text:
            return text

        if self._failed or not self._ready.is_set():
            return text

        with self._model_lock:
            model = self._model

        if model is None:
            return text

        try:
            return model.restore_punctuation(text)
        except Exception as exc:
            print(f"[VR] Punctuation inference error: {exc}")
            return text
```

- [ ] **Step 5: Run tests to verify they pass**

```bash
python -m pytest tests/test_punctuation_restorer.py -v
```

Expected: all 7 tests PASS.

- [ ] **Step 6: Commit**

```bash
git add app/punctuation_restorer.py tests/test_punctuation_restorer.py tests/__init__.py
git commit -m "feat: add PunctuationRestorer with async load and graceful degradation"
```

---

## Task 3: Update config.py

**Files:**
- Modify: `app/config.py:9-17`

- [ ] **Step 1: Write failing test**

Create `tests/test_config_defaults.py`:

```python
from app.config import Config, DEFAULTS


def test_punctuation_default_is_true():
    assert DEFAULTS.get("punctuation") is True


def test_config_get_punctuation_returns_true_by_default():
    # Config reads from disk; patch the file path to avoid side effects
    from unittest.mock import patch
    from pathlib import Path
    with patch.object(Path, "exists", return_value=False):
        config = Config()
    assert config.get("punctuation") is True
```

- [ ] **Step 2: Run test to verify it fails**

```bash
python -m pytest tests/test_config_defaults.py -v
```

Expected: FAIL — `"punctuation"` key missing from `DEFAULTS`.

- [ ] **Step 3: Add key to DEFAULTS**

In `app/config.py`, update `DEFAULTS` (lines 9–17):

```python
DEFAULTS = {
    "hotkey": "ctrl+shift+space",
    "model": "medium",
    "device": "cuda",
    "compute_type": "float16",
    "language": "ru",
    "microphone_index": None,
    "autostart": False,
    "punctuation": True,
}
```

- [ ] **Step 4: Run test to verify it passes**

```bash
python -m pytest tests/test_config_defaults.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/config.py tests/test_config_defaults.py
git commit -m "feat: add punctuation=True default to config"
```

---

## Task 4: Update Transcriber to accept punctuator

**Files:**
- Modify: `app/transcriber.py:30-34` (constructor), `app/transcriber.py:105-123` (transcribe)
- Create: `tests/test_transcriber_punctuation.py`

- [ ] **Step 1: Write failing tests**

Create `tests/test_transcriber_punctuation.py`:

```python
from unittest.mock import MagicMock, patch
import io
import pytest

from app.transcriber import Transcriber


class FakeConfig:
    def get(self, key, default=None):
        return {"model": "medium", "device": "cpu", "compute_type": "int8",
                "language": "ru"}.get(key, default)

    def set(self, key, value):
        pass


def make_transcriber(punctuator=None):
    return Transcriber(FakeConfig(), punctuator=punctuator)


def test_transcriber_accepts_punctuator_kwarg():
    """Transcriber constructor must accept punctuator=None without error."""
    t = make_transcriber(punctuator=None)
    assert t._punctuator is None


def test_transcriber_stores_punctuator():
    mock_punctuator = MagicMock()
    t = make_transcriber(punctuator=mock_punctuator)
    assert t._punctuator is mock_punctuator


def test_transcriber_calls_restore_after_fillers():
    """transcribe() must call punctuator.restore() with filler-cleaned text, not raw text.

    Verifies ordering: _remove_fillers() runs before restore() is called.
    The segment contains 'эм' (a filler word) which must be stripped first.
    """
    mock_punctuator = MagicMock()
    mock_punctuator.restore.return_value = "Привет. Как дела?"

    t = make_transcriber(punctuator=mock_punctuator)

    # Fake a loaded Whisper model that returns a segment with a filler word
    mock_segment = MagicMock()
    mock_segment.text = "привет эм как дела"  # 'эм' is a filler word
    mock_model = MagicMock()
    mock_model.transcribe.return_value = ([mock_segment], MagicMock())
    t._model = mock_model
    t._ready.set()

    # Provide minimal valid WAV bytes (44-byte header + silence)
    import wave, struct
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(struct.pack("<" + "h" * 160, *([0] * 160)))
    wav_bytes = buf.getvalue()

    result = t.transcribe(wav_bytes)

    # restore() must receive the filler-removed text ("эм" stripped), not the raw text
    mock_punctuator.restore.assert_called_once_with("привет как дела")
    assert result == "Привет. Как дела?"


def test_transcriber_skips_restore_when_no_punctuator():
    """transcribe() must work correctly when punctuator is None."""
    t = make_transcriber(punctuator=None)

    mock_segment = MagicMock()
    mock_segment.text = "привет как дела"
    mock_model = MagicMock()
    mock_model.transcribe.return_value = ([mock_segment], MagicMock())
    t._model = mock_model
    t._ready.set()

    import wave, struct
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(struct.pack("<" + "h" * 160, *([0] * 160)))
    wav_bytes = buf.getvalue()

    result = t.transcribe(wav_bytes)
    assert result == "привет как дела"
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
python -m pytest tests/test_transcriber_punctuation.py -v
```

Expected: FAIL — `Transcriber.__init__` does not accept `punctuator` kwarg.

- [ ] **Step 3: Update Transcriber constructor**

In `app/transcriber.py`, change `__init__` (line 33):

```python
def __init__(self, config, punctuator=None):
    self._config = config
    self._punctuator = punctuator
    self._model = None
    self._model_lock = threading.Lock()
    self._ready = threading.Event()
    self._on_ready: list = []
```

- [ ] **Step 4: Update transcribe() to call restore**

In `app/transcriber.py`, `transcribe()` already has a single shared path after the try/except — both branches assign `text`, then execution falls through to lines 122–123 (`_remove_fillers` + `return`). Insert the restore call **once**, immediately after `text = _remove_fillers(text)` on line 122. No changes needed inside the `except` block.

The full updated `transcribe()` return path should be:

```python
        try:
            segments, _info = model.transcribe(audio_file, **_transcribe_kwargs)
            text = " ".join(seg.text.strip() for seg in segments)
        except RuntimeError:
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
        if self._punctuator:
            text = self._punctuator.restore(text)
        return text
```

- [ ] **Step 5: Run tests to verify they pass**

```bash
python -m pytest tests/test_transcriber_punctuation.py -v
```

Expected: all 4 tests PASS.

- [ ] **Step 6: Run all tests**

```bash
python -m pytest tests/ -v
```

Expected: all tests PASS.

- [ ] **Step 7: Commit**

```bash
git add app/transcriber.py tests/test_transcriber_punctuation.py
git commit -m "feat: wire PunctuationRestorer into Transcriber as optional dependency"
```

---

## Task 5: Wire up in main.py

**Files:**
- Modify: `main.py:15-88`

No new tests needed — this is wiring of already-tested components. Manual verification is the test.

- [ ] **Step 1: Add import**

In `main.py`, after the `from app.transcriber import Transcriber` line (line 15), add:

```python
from app.punctuation_restorer import PunctuationRestorer
```

- [ ] **Step 2: Create punctuator and inject into Transcriber**

In `VoiceRecognitionApp.__init__` (around line 28-30), replace:

```python
        self.transcriber = Transcriber(self.config)
```

with:

```python
        self.punctuator = (
            PunctuationRestorer(self.config)
            if self.config.get("punctuation", True)
            else None
        )
        self.transcriber = Transcriber(self.config, punctuator=self.punctuator)
```

- [ ] **Step 3: Start punctuator loading in run()**

In `run()` (line 62-69), after `self.transcriber.load_async(...)`, add:

```python
        if self.punctuator:
            self.punctuator.load_async()
```

The full `run()` method should look like:

```python
    def run(self):
        self.tray.start()
        self.transcriber.load_async(on_ready=self._on_model_ready)
        if self.punctuator:
            self.punctuator.load_async()
        self.hotkey_manager.setup(
            on_start=self._on_hotkey_start,
            on_stop=self._on_hotkey_stop,
        )
        self.root.mainloop()
```

- [ ] **Step 4: Reuse punctuator in _on_model_change**

In `_on_model_change` (line 75-87), replace:

```python
        self.transcriber = Transcriber(self.config)
```

with:

```python
        self.transcriber = Transcriber(self.config, punctuator=self.punctuator)
```

The full `_on_model_change` should look like:

```python
    def _on_model_change(self, new_model: str):
        """Reload Whisper when user picks a different model."""
        if self._stream_stop:
            self._stream_stop.set()
        if self._stream_thread and self._stream_thread.is_alive():
            self._stream_thread.join(timeout=5.0)

        self._model_ready = False
        self.transcriber = Transcriber(self.config, punctuator=self.punctuator)
        self.recorder = AudioRecorder(self.config)
        self.overlay = OverlayWindow(self.root, self.recorder.rms_queue)
        self.transcriber.load_async(on_ready=self._on_model_ready)
```

- [ ] **Step 5: Run all tests**

```bash
python -m pytest tests/ -v
```

Expected: all tests PASS.

- [ ] **Step 6: Commit**

```bash
git add main.py
git commit -m "feat: integrate PunctuationRestorer into VoiceRecognitionApp startup and model-change flow"
```

---

## Task 6: Manual smoke test

- [ ] **Step 1: Run the app**

```bash
python main.py
```

Wait for both model-ready messages in the console:
```
[VR] Whisper model loaded. Ready.
[VR] Punctuation model loaded.
```

(On first run, HuggingFace will download ~500 MB — this may take 1-2 minutes.)

- [ ] **Step 2: Dictate a sentence without punctuation**

Press the hotkey and say a multi-clause sentence in Russian, e.g.:
> "привет как дела у меня всё хорошо что ты делаешь"

Expected result pasted: `Привет. Как дела? У меня всё хорошо. Что ты делаешь?` (or similar punctuation).

- [ ] **Step 3: Verify streaming preview is unaffected**

During recording, the overlay preview text should still update without punctuation (raw words only). Punctuation appears only in the final pasted result.

- [ ] **Step 4: Test model change**

Open Settings, switch Whisper model size. After reload:
- Console shows `[VR] Whisper model loaded. Ready.` (no second punctuation load)
- Dictation still produces punctuated output

- [ ] **Step 5: Test with punctuation disabled**

Manually edit `~/.voice_recognition/config.json`, set `"punctuation": false`. Restart app. Dictation should produce text without punctuation (original Whisper output only).

- [ ] **Step 6: Final commit if any tweaks were needed**

```bash
git add -p  # stage only intentional changes
git commit -m "fix: <describe any smoke-test fixes>"
```
