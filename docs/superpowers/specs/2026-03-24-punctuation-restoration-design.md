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
- `restore(text: str) -> str` — synchronous; returns punctuated text or original text on failure
- Graceful degradation: if the library is missing, model failed to load, or inference throws — returns input unchanged; app never crashes
- Device selection: GPU if available (same as Whisper), otherwise CPU

### Integration in `Transcriber`

`PunctuationRestorer` is injected into `Transcriber` as an optional dependency:

```python
# In transcribe():
text = _remove_fillers(text)
if self._punctuator:
    text = self._punctuator.restore(text)
return text
```

Order of operations: filler removal **before** punctuation — the model performs better on clean text without "эм", "ну", "а".

### `transcribe_stream` — no change

Punctuation is **not** applied to streaming preview. Stream output is partial/intermediate; punctuation is only meaningful on final results.

## Dependencies

Add to `requirements.txt`:
```
deepmultilingualpunctuation>=1.0.0
```

`transformers` and `torch` are pulled in transitively — `torch` is likely already present via faster-whisper's CUDA build. No conflicts expected.

## Startup Behavior

- `PunctuationRestorer.load_async()` called in `main.py` alongside Whisper load
- First run: ~10–20 sec to download the ~500 MB model (cached by HuggingFace thereafter)
- While loading: transcription works without punctuation (fallback)
- Whisper typically loads first; punctuator is ready by the time the user starts dictating

## Memory

- VRAM: ~800 MB additional (XLM-RoBERTa base)
- Falls back to CPU if GPU unavailable

## Config

`config.json` key: `"punctuation": true` (default). When `false`, `PunctuationRestorer` is not instantiated.

## Out of Scope

- Em-dash, colon, semicolon — not supported by this library (4 punctuation types only)
- Punctuation in streaming preview
- Per-language enable/disable (always active when `"punctuation": true`)
