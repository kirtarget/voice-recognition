# Punctuation Restoration — Design Spec

**Date:** 2026-03-24
**Status:** Approved

## Problem

The transcriber (faster-whisper) produces almost no punctuation for Russian speech — only occasional question marks. This makes dictated text hard to use directly.

## Goal

Automatically restore punctuation (`.`, `,`, `?`, `!`) in transcribed Russian text with full punctuation coverage and acceptable latency overhead (+0.5–2 sec).

## Chosen Approach

Post-processing via `deepmultilingualpunctuation` — a multilingual XLM-RoBERTa-based model that restores punctuation after transcription. Supports Russian natively.

## Architecture

```
audio → Transcriber → raw text → _remove_fillers() → PunctuationRestorer.restore() → result
```

### New module: `app/punctuation_restorer.py`

A self-contained class modeled after `Transcriber`:

- `load_async()` — loads the model in a background thread at app startup, parallel to Whisper
- `restore(text: str) -> str` — synchronous, **non-blocking**: if the model is still loading, returns `text` unchanged immediately (never blocks the caller). Same behavior on any error.
- Graceful degradation: if the library is missing, model failed to load, or inference throws — returns input unchanged; app never crashes
- Device selection: GPU if available (same as Whisper), otherwise CPU

### Integration in `Transcriber`

`PunctuationRestorer` is injected into `Transcriber` as an optional dependency via constructor:

```python
# Transcriber.__init__ signature
def __init__(self, config, punctuator=None):
    self._punctuator = punctuator
    ...

# In transcribe():
text = _remove_fillers(text)
if self._punctuator:
    text = self._punctuator.restore(text)
return text
```

Order of operations: filler removal **before** punctuation — the model performs better on clean text without "эм", "ну", "а".

### Model-change lifecycle (`main.py`)

`_on_model_change` (line 75 of `main.py`) creates a new `Transcriber` instance. The `PunctuationRestorer` is **independent of Whisper model size** and must not be reloaded. The existing `PunctuationRestorer` instance is stored on `VoiceRecognitionApp` (not inside `Transcriber`) and re-injected into every new `Transcriber`:

```python
# In VoiceRecognitionApp.__init__:
self.punctuator = PunctuationRestorer(self.config)
self.transcriber = Transcriber(self.config, punctuator=self.punctuator)

# In _on_model_change:
self.transcriber = Transcriber(self.config, punctuator=self.punctuator)  # reuse same punctuator
```

### `transcribe_stream` — no change

Punctuation is **not** applied to streaming preview. Stream output is partial/intermediate; punctuation is only meaningful on final results.

## Dependencies

Add to `requirements.txt`:
```
deepmultilingualpunctuation==1.0.3
```

Pin to an exact version — this is a small research library with infrequent releases and no stability guarantees. Verify the version available on PyPI before installing and update the pin if needed.

`transformers` and `torch` are pulled in transitively. **Torch version risk:** `deepmultilingualpunctuation` may require a different torch version than what faster-whisper's CUDA build was compiled against. After installing, verify that `torch.cuda.is_available()` still returns `True`. If it regresses, pin `torch` to the version already present in the environment.

## Startup Behavior

- `PunctuationRestorer.load_async()` called in `main.py` alongside Whisper load
- First run: ~10–20 sec to download the ~500 MB model (cached by HuggingFace thereafter)
- While loading: `restore()` returns text unchanged immediately (non-blocking fallback)
- Whisper typically loads first; punctuator is ready by the time the user starts dictating

## Memory

- VRAM: ~800 MB additional (XLM-RoBERTa base)
- Falls back to CPU if GPU unavailable

## Config

`config.json` key: `"punctuation": true` (default `true`). When `false`, `PunctuationRestorer` is not instantiated and `Transcriber` receives `punctuator=None`.

`DEFAULTS` in `app/config.py` must be updated to include:
```python
"punctuation": True,
```

The `"punctuation"` toggle is **not** exposed in `settings_window.py` — it is a config-file-only setting. The settings UI is kept minimal; this is an advanced option.

## Out of Scope

- Em-dash, colon, semicolon — not supported by this library (4 punctuation types only)
- Punctuation in streaming preview
- Per-language enable/disable (always active when `"punctuation": true`)
- Settings UI toggle for punctuation
