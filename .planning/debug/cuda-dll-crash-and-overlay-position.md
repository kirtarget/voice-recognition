# Debug: cuda-dll-crash-and-overlay-position

## Bug 1 — cublas64_12.dll crash on transcription

### Root Cause

`transcriber.py` has a try/except fallback in `_load_model()` that catches failures at *model load* time and retries with CPU. However, faster-whisper's `WhisperModel.__init__()` with `device="cuda"` does **not** eagerly load the CUDA DLLs — it defers GPU initialization until the first call to `model.encode()`. This means the `WhisperModel(device="cuda")` constructor succeeds even when `cublas64_12.dll` is missing, bypassing the fallback entirely.

The crash surfaces later, inside `transcribe()` at:
```python
text = " ".join(seg.text.strip() for seg in segments)
```
because iterating the lazy generator triggers `model.encode()`, which then tries to load the missing DLL and raises:
```
RuntimeError: Library cublas64_12.dll is not found or cannot be loaded
```

`transcribe()` has no exception handling, so this propagates uncaught to the background thread, killing it silently (the overlay stays stuck on "Распознаю...").

### Fix

Wrap the body of `transcribe()` in a try/except that catches `RuntimeError` (the specific error faster-whisper raises for missing DLLs). On failure, fall back to reloading the model on CPU and retrying once.

A simpler, more robust approach: wrap the transcription call itself in a try/except, reload the model on CPU if a RuntimeError is raised, then retry:

```python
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
            beam_size=5,
            best_of=5,
            temperature=0.0,
            condition_on_previous_text=False,
        )
        text = " ".join(seg.text.strip() for seg in segments)
    except RuntimeError:
        # CUDA DLLs missing or incompatible — fall back to CPU model
        print("[VR] CUDA unavailable during transcription, falling back to CPU.")
        from faster_whisper import WhisperModel
        model_size = self._config.get("model", "medium")
        cpu_model = WhisperModel(model_size, device="cpu", compute_type="int8")
        with self._model_lock:
            self._model = cpu_model
        audio_file.seek(0)
        segments, _info = cpu_model.transcribe(
            audio_file,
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
        text = " ".join(seg.text.strip() for seg in segments)

    text = _remove_fillers(text)
    return text
```

Also update `_load_model` to persist a CPU fallback flag so subsequent loads don't even attempt CUDA:

In `_load_model`, after the except branch, store that CPU is now the active device so the config is updated for future reloads:
```python
except Exception:
    model = WhisperModel(model_size, device="cpu", compute_type="int8")
    self._config.set("device", "cpu")
    self._config.set("compute_type", "int8")
```

---

## Bug 2 — Overlay status bubble appears in bottom-left corner

### Root Cause

In `overlay.py`, `_step_bubble_fade()` animates the bubble sliding upward by updating its geometry each frame:

```python
# line 386-388
slide = int(8 * (1 - t_ease))
self._text_win.geometry(
    f"+{self._text_win.winfo_x()}+{self._bubble_base_y + slide}"
)
```

`self._text_win.winfo_x()` is used to get the current x coordinate of the bubble window. However, **before the window is actually mapped/drawn by the OS window manager**, `winfo_x()` returns `0`. Since the fade animation starts immediately after `_build_bubble()` creates (but hasn't yet shown) the `Toplevel`, the very first frame of the animation sets the window's x position to `0` — the left edge of the screen.

This is a classic Tk timing issue: `winfo_x()` / `winfo_y()` are only reliable after the window has been fully realized by the window manager, which requires at least one trip through the event loop after `deiconify()` or the initial `geometry()` call.

### Fix

Store the bubble's x coordinate in an instance variable (`_bubble_base_x`) alongside the existing `_bubble_base_y`, and use it in `_step_bubble_fade` instead of calling `winfo_x()`.

**In `__init__`**, add:
```python
self._bubble_base_x: int = 0
```

**In `_build_bubble`**, set both coordinates:
```python
bx, by = self._bubble_position(bw, bh)
self._bubble_base_y = by
self._bubble_base_x = bx   # <-- add this
```

**In `_show_bubble`** (the else branch that repositions an existing bubble), also update `_bubble_base_x`:
```python
bx, by = self._bubble_position(bw, bh)
self._bubble_base_y = by
self._bubble_base_x = bx   # <-- add this
self._text_win.geometry(f"{bw}x{bh}+{bx}+{by}")
```

**In `_step_bubble_fade`**, replace `self._text_win.winfo_x()` with `self._bubble_base_x`:
```python
# Before (broken):
self._text_win.geometry(
    f"+{self._text_win.winfo_x()}+{self._bubble_base_y + slide}"
)

# After (fixed):
self._text_win.geometry(
    f"+{self._bubble_base_x}+{self._bubble_base_y + slide}"
)
```

---

## Summary of all changes

| File | Change |
|---|---|
| `app/transcriber.py` | Wrap `transcribe()` body in try/except RuntimeError; fall back to CPU model inline; update config device/compute_type on fallback in `_load_model` |
| `app/ui/overlay.py` | Add `_bubble_base_x` field; set it in `_build_bubble` and `_show_bubble`; use it in `_step_bubble_fade` instead of `winfo_x()` |
