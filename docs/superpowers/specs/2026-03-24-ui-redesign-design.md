# UI Redesign — Design Spec
**Date:** 2026-03-24
**Status:** Approved

## Summary

Redesign the voice recognition overlay from a pill-shaped equalizer bar to a compact circular orb with Apple-like aesthetics. Add real-time streaming transcription so text appears word-by-word during dictation instead of after.

---

## 1. Visual: Circular Orb Overlay

### Window
- Size: 72×72px (down from 320×56px)
- Position: horizontally centered, 12px above the taskbar work area bottom edge
- Background: transparent via `#010203` transparentcolor trick (unchanged)

### Circle Layers (drawn on tkinter Canvas)
tkinter `Canvas.create_oval` does not support per-item alpha. Glow is approximated using color interpolation between the transparency key `#010203` and the accent color via `_lerp_color`. Three concentric solid ovals are drawn at decreasing radii with progressively less diluted accent color:

1. **Outer glow ring** — radius 36px, fill = `_lerp_color("#010203", accent, 0.12)` — very faint
2. **Middle glow ring** — radius 30px, fill = `_lerp_color("#010203", accent, 0.22)`
3. **Main circle** — radius 24px, fill `#1C1C1E`, outline = accent color at 1.5px width (via `width` param)
4. **Orbital dots** — 3 small dots (`create_oval` 4×4px) positioned on inner orbit radius ~11px; they rotate and scale in response to RMS values

### States
The orb is only visible during active recording/transcription (same as current design — it is not a persistent widget). "Idle" below refers to the canvas state during the initial fade-in frame, before animation starts.

| State | Accent Color | Dot Behavior |
|-------|-------------|--------------|
| Fade-in / initial frame | `#48484A` | Stationary |
| Recording | `#007AFF` | Rotate at ~60°/s + scale by RMS (0.7×–1.3×) |
| Transcribing | `#007AFF` | Rotate at constant ~30°/s, no RMS scaling |
| Success | `#30D158` | Stationary, hold 800ms then fade out |
| Error | `#FF453A` | Stationary, hold 800ms then fade out |

Color transitions use existing `_lerp_color` utility, animated over `FADE_STEPS` frames.

### New Public Method: `set_state(state: str)`
Replaces `set_status(text)` for non-text state changes. States: `"recording"`, `"transcribing"`, `"success"`, `"error"`. Triggers accent color lerp animation and dot behavior change.

---

## 2. Text Bubble

### Appearance
- Position: centered above the orb, 10px gap
- Width: 200–480px, grows with text content (grow-only during a session — never shrinks mid-stream to avoid jitter)
- Height: auto, grows upward
- Background: `_lerp_color("#010203", "#1C1C1E", 0.92)` — dark near-opaque fill (approximates semi-transparency without true alpha)
- Border radius: 14px — drawn as rounded rectangle using existing arc+rect technique
- Border: drawn as a slightly lighter rounded rect outline using `_lerp_color("#1C1C1E", "#FFFFFF", 0.10)`
- Padding: 14px horizontal, 10px vertical
- Font: `SF Pro Display` → `Segoe UI Variable` → `Segoe UI`, 14px
- Appear animation: slide-up 8px + fade-in (existing `_step_bubble_fade` mechanism, unchanged)

### Per-word Fade Animation
The single `create_text` approach cannot support per-word animation. Instead, the bubble canvas holds **multiple `create_text` items** — one per word. Each word is laid out manually using `font.measure()` for width and `font.metrics("linespace")` for height, with line-wrapping. Words wrap at `BUBBLE_MAX_W - 2 * BUBBLE_PAD_X`. When a new word arrives it is drawn at `#48484A` (dim) and its color is lerped to `#FFFFFF` over 150ms (10 frames at ~15ms each). All previous words stay at `#FFFFFF`.

Upward expansion: when adding a word causes a new line, the bubble window Y coordinate must decrease by one `linespace`. This uses a per-frame `geometry()` call integrated into the existing `_step_bubble_fade` loop pattern.

### New Public Method: `append_text(words: str)`
Thread-safe (via `root.after`). Splits `words` on whitespace, appends each word to the canvas layout, starts per-word fade animation, expands bubble height if needed.

### New Public Method: `replace_text(text: str)`
Thread-safe (via `root.after`). Clears all existing word canvas items and redraws the full text immediately at `#FFFFFF` (no per-word animation). Used for Whisper corrections mid-stream and for the final transcription result.

### `set_status(text)` — Kept for error/empty messages only
`set_status(text)` is kept but used only for plain status messages like "Ничего не записано". It clears the bubble and sets text at once with no animation.

### Bubble During Transcribing State
When key is released and the final Whisper pass begins, the bubble retains the streamed text as-is (visible to user). After the final result is ready, the bubble content is replaced with the final text if it differs, then the overlay hides after 800ms.

---

## 3. Streaming Transcription Architecture

### New: `AudioRecorder.get_partial_audio() → bytes`
Returns a WAV-encoded copy of audio captured so far, without stopping recording. Must acquire `self._lock` during the frame list copy to avoid data races with the `_callback` thread that appends to `self._frames`.

### New: `Transcriber.transcribe_stream(audio_bytes: bytes) → str`
Lightweight transcription optimized for speed:
- `beam_size=1`, `best_of=1`, `temperature=0.0`
- Same language and VAD settings as full `transcribe()`
- Returns the full transcript of partial audio (not just new words — diffing is done in `main.py`)
- Uses the same `_model_lock` as `transcribe()`

### Streaming Loop in `main.py`
A `threading.Event` named `_stream_stop` is created at the start of `_on_hotkey_start`. A daemon thread runs the streaming loop:

```python
def _stream_loop(stop_event, interval):
    prev_text = ""
    while not stop_event.is_set():
        stop_event.wait(timeout=interval)  # sleep interval or stop early
        if stop_event.is_set():
            break
        audio = self.recorder.get_partial_audio()
        if not audio:
            continue
        partial = self.transcriber.transcribe_stream(audio)
        if not partial:
            continue
        # Diff: find new words not yet shown
        if partial.startswith(prev_text):
            new_part = partial[len(prev_text):].strip()
            if new_part:
                self.overlay.append_text(new_part)
        else:
            # Whisper corrected earlier words — replace bubble content entirely
            self.overlay.replace_text(partial)
        prev_text = partial
        self._last_streamed = partial  # used by _transcribe_and_insert to skip redundant replace_text
```

`overlay.replace_text(text: str)` clears all existing word canvas items and redraws from scratch with the full text at `#FFFFFF` (no per-word animation — a full correction is shown instantly to avoid confusion).

Interval: `1.5` seconds on CUDA, `3.0` seconds on CPU (read from `config.get("device")`).

### Race Condition: Streaming vs Final Transcription
`transcribe_stream()` and `transcribe()` both acquire `_model_lock`. When `_on_hotkey_stop` is called:
1. `_stream_stop.set()` — signals loop to stop
2. The loop's next `stop_event.wait()` returns immediately
3. If a `transcribe_stream()` call is in-flight, the final `transcribe()` call blocks on `_model_lock` until it completes (at most ~1.5s on CUDA, ~3s on CPU)
4. This is acceptable latency; no special cancellation is needed beyond the stop event

### `_on_model_change` Teardown
`_on_model_change` must stop the streaming loop and wait for the thread to finish before recreating `self.overlay` and `self.transcriber`, to avoid the old thread racing against the new instances:
```python
if hasattr(self, '_stream_stop'):
    self._stream_stop.set()
if hasattr(self, '_stream_thread') and self._stream_thread.is_alive():
    self._stream_thread.join(timeout=5.0)
```
The streaming thread must be stored as `self._stream_thread` when created in `_on_hotkey_start`. The same join pattern applies in `_on_hotkey_start` at recording start — if a prior thread is alive (e.g. rapid back-to-back presses), set its stop event and join before launching a new one.

### `_transcribe_and_insert` Updated Call Sites
`set_state` is always called before `set_status`/`replace_text` to avoid a one-frame visual mismatch where the bubble updates while the orb still shows the wrong color.

On success, the bubble already shows streamed text. To avoid a visible flash when text hasn't changed, `replace_text` is only called when the final result differs from the last streamed text. `self._last_streamed` (set in `_stream_loop` at `prev_text = partial`) is used for comparison — no new overlay method needed.

```python
def _transcribe_and_insert(self, audio_bytes):
    text = self.transcriber.transcribe(audio_bytes)
    if text:
        self.overlay.set_state("success")          # color change first
        if text.strip() != getattr(self, '_last_streamed', '').strip():
            self.overlay.replace_text(text)        # only update if final differs from streamed
        self.inserter.insert_text(text)
        self.overlay.hide(delay_ms=800)
    else:
        self.overlay.set_state("error")            # color change first
        self.overlay.set_status("Не удалось распознать")
        self.overlay.hide(delay_ms=1500)
        self.hotkey_manager.reset_state()
```

`self._last_streamed` is initialized to `""` in `_on_hotkey_start` and updated inside `_stream_loop` each time `prev_text` advances.

---

## 4. Files Changed

| File | Change |
|------|--------|
| `app/ui/styles.py` | Replace constants: ORB_SIZE=72, ORB_RADIUS=36, ORB_INNER_RADIUS=24, ORB_ORBIT_RADIUS=11, state color constants, remove BAR_* |
| `app/ui/overlay.py` | Full visual rewrite: orb + glow layers, orbital dots, multi-word bubble layout, `append_text()`, `set_state()`; keep `set_status()` |
| `app/audio_recorder.py` | Add `get_partial_audio()` with lock |
| `app/transcriber.py` | Add `transcribe_stream()` |
| `main.py` | Add `_stream_stop` event, streaming loop thread, update `_transcribe_and_insert`, update `_on_model_change` |

## 5. Files Unchanged

`hotkey_manager.py`, `text_inserter.py`, `tray.py`, `settings_window.py`, `config.py`

---

## 6. Open Questions / Risks

- **Streaming accuracy:** Whisper `beam_size=1` may produce more errors in intermediate results. The final full-audio pass always overwrites — acceptable tradeoff.
- **Multi-word canvas layout complexity:** Manual word placement with `font.measure()` is the only option for per-word animation in tkinter. This is the most complex part of the implementation.
- **Bubble resize jitter:** Clamped to grow-only during a single recording session. Window shrinks only when bubble is fully hidden between sessions.
