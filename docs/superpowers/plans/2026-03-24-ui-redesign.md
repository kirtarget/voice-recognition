# UI Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the pill+bars overlay with a compact 72px circular orb, redesign the text bubble with glass-morphism style, and add real-time word-by-word streaming transcription during dictation.

**Architecture:** The orb window draws concentric glow rings + orbital dots on a tkinter Canvas using color interpolation (no per-item alpha). The bubble holds one `create_text` item per word for per-word fade animation, laid out manually with `font.measure()`. Streaming runs in a daemon thread polling `get_partial_audio()` every 1.5s (CUDA) or 3s (CPU).

**Tech Stack:** Python 3.x, tkinter, customtkinter, faster-whisper, sounddevice, numpy, PyWin32 (Windows only)

---

## File Map

| File | Role after this plan |
|------|---------------------|
| `app/ui/styles.py` | Orb/bubble design tokens — replaces all pill/bar constants |
| `app/ui/overlay.py` | Full visual rewrite: orb window + bubble window with new public API |
| `app/audio_recorder.py` | Add `get_partial_audio()` |
| `app/transcriber.py` | Add `transcribe_stream()` |
| `main.py` | Streaming loop thread, updated `_transcribe_and_insert`, updated `_on_model_change` |
| `tests/test_audio_recorder.py` | Unit tests for `get_partial_audio()` |
| `tests/test_transcriber_stream.py` | Unit tests for `transcribe_stream()` contract |

---

## Task 1: Replace styles.py constants

**Files:**
- Modify: `app/ui/styles.py`

The entire file is replaced. No existing constant names are kept (they are all renamed or removed).

- [ ] **Step 1: Replace app/ui/styles.py**

```python
# macOS-inspired dark palette
BG_DARK = "#1C1C1E"
BG_SECONDARY = "#2C2C2E"

TEXT_PRIMARY = "#FFFFFF"
TEXT_DIM = "#48484A"          # used for incoming words before fade-in completes

ACCENT_BLUE = "#007AFF"
ACCENT_GREEN = "#30D158"
ACCENT_RED = "#FF453A"
ACCENT_GRAY = "#48484A"       # fade-in / initial frame

# Orb window
ORB_SIZE = 72                 # window width and height (square)
ORB_RADIUS = 36               # half of ORB_SIZE — outer glow ring radius
ORB_INNER_RADIUS = 24         # main circle radius
ORB_ORBIT_RADIUS = 11         # radius of the dot orbital path
ORB_DOT_SIZE = 4              # diameter of each orbital dot
ORB_DOT_COUNT = 3

# Bubble
BUBBLE_RADIUS = 14
BUBBLE_PAD_X = 14
BUBBLE_PAD_Y = 10
BUBBLE_GAP = 10               # gap between bubble bottom and orb top
BUBBLE_MIN_W = 200
BUBBLE_MAX_W = 480

# Typography
FONT_FAMILY = "SF Pro Display"
FONT_FAMILY_FALLBACK = "Segoe UI Variable"
FONT_FAMILY_FALLBACK2 = "Segoe UI"
FONT_SIZE_NORMAL = 14

# Animation
FADE_STEPS = 12
FADE_INTERVAL_MS = 12          # ~80fps fade
WAVE_INTERVAL_MS = 50          # orb dot animation tick
WORD_FADE_STEPS = 10           # per-word color lerp steps
WORD_FADE_INTERVAL_MS = 15     # ~67fps word fade
```

- [ ] **Step 2: Verify app starts with no import errors**

```bash
cd c:/Users/sheld/OneDrive/Documents/code/voice-recognition
.venv/Scripts/activate && python -c "from app.ui import styles as S; print(S.ORB_SIZE, S.ACCENT_BLUE)"
```
Expected output: `72 #007AFF`

- [ ] **Step 3: Commit**

```bash
git add app/ui/styles.py
git commit -m "style: replace pill/bar constants with orb design tokens"
```

---

## Task 2: Add AudioRecorder.get_partial_audio()

**Files:**
- Modify: `app/audio_recorder.py`
- Create: `tests/test_audio_recorder.py`

- [ ] **Step 1: Create tests/test_audio_recorder.py**

```python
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
```

- [ ] **Step 2: Run tests to verify they fail (method doesn't exist yet)**

```bash
cd c:/Users/sheld/OneDrive/Documents/code/voice-recognition
.venv/Scripts/activate && python -m pytest tests/test_audio_recorder.py -v 2>&1 | head -30
```
Expected: `AttributeError: 'AudioRecorder' object has no attribute 'get_partial_audio'`

- [ ] **Step 3: Add get_partial_audio() to audio_recorder.py**

Add after the `stop()` method (before `list_devices`):

```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
.venv/Scripts/activate && python -m pytest tests/test_audio_recorder.py -v
```
Expected: 4 tests PASSED

- [ ] **Step 5: Commit**

```bash
git add app/audio_recorder.py tests/test_audio_recorder.py
git commit -m "feat: add AudioRecorder.get_partial_audio() for streaming transcription"
```

---

## Task 3: Add Transcriber.transcribe_stream()

**Files:**
- Modify: `app/transcriber.py`
- Create: `tests/test_transcriber_stream.py`

- [ ] **Step 1: Create tests/test_transcriber_stream.py**

These tests verify the contract (fast params, returns string, handles empty) without loading a real Whisper model.

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
.venv/Scripts/activate && python -m pytest tests/test_transcriber_stream.py -v 2>&1 | head -20
```
Expected: `AttributeError: 'Transcriber' object has no attribute 'transcribe_stream'`

- [ ] **Step 3: Add transcribe_stream() to transcriber.py**

Add after the `transcribe()` method:

```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
.venv/Scripts/activate && python -m pytest tests/test_transcriber_stream.py -v
```
Expected: 3 tests PASSED

- [ ] **Step 5: Commit**

```bash
git add app/transcriber.py tests/test_transcriber_stream.py
git commit -m "feat: add Transcriber.transcribe_stream() for fast partial transcription"
```

---

## Task 4: Rewrite overlay.py — Orb window

**Files:**
- Modify: `app/ui/overlay.py` (full rewrite — replace `_build_window`, `_draw_pill`, `_build_bars`, `_update_wave`, and add orb animation)

This task replaces the entire overlay.py — both the orb and the bubble. The full implementation is in Step 1 below.

- [ ] **Step 1: Write the new overlay.py**

Replace `app/ui/overlay.py` entirely with:

```python
import ctypes
import ctypes.wintypes
import math
import queue
import random
import tkinter as tk
import tkinter.font as tkfont
from typing import Callable

import customtkinter as ctk

from app.ui import styles as S


class OverlayWindow:
    """
    Circular orb overlay + animated text bubble above it.
    Both windows use the #010203 transparentcolor trick for shaped windows.
    """

    _TRANSPARENT = "#010203"

    # Accent color per state
    _STATE_COLORS = {
        "recording":    S.ACCENT_BLUE,
        "transcribing": S.ACCENT_BLUE,
        "success":      S.ACCENT_GREEN,
        "error":        S.ACCENT_RED,
    }

    def __init__(self, root: ctk.CTk, rms_queue: queue.Queue):
        self._root = root
        self._rms_queue = rms_queue

        # Orb window
        self._window: tk.Toplevel | None = None
        self._canvas: tk.Canvas | None = None
        self._glow_ids: list[int] = []   # [outer_ring, middle_ring]
        self._circle_id: int = 0
        self._dot_ids: list[int] = []
        self._dot_angle: float = 0.0     # current rotation angle in radians
        self._dot_scale: float = 1.0     # current dot scale
        self._alpha = 0.0
        self._visible = False
        self._wave_job = None
        self._fade_job = None
        self._tick = 0

        # Current accent color (lerped)
        self._accent = S.ACCENT_GRAY
        self._target_accent = S.ACCENT_GRAY
        self._accent_lerp_step = 0
        self._accent_lerp_total = S.FADE_STEPS

        # Dot rotation speed (radians per tick)
        self._dot_speed = 0.0
        self._dot_rms_active = False  # whether to scale dots by RMS

        # Bubble window
        self._text_win: tk.Toplevel | None = None
        self._text_canvas: tk.Canvas | None = None
        self._bubble_alpha: float = 0.0
        self._bubble_fade_job = None
        self._bubble_base_x: int = 0
        self._bubble_base_y: int = 0
        self._bubble_w: int = 0
        self._bubble_h: int = 0

        # Word layout state
        self._words: list[dict] = []   # [{id, color_step, x, y}]
        self._font: tkfont.Font | None = None
        self._line_h: int = 0
        self._current_line_w: int = 0
        self._current_line_y: int = 0
        self._word_fade_jobs: list = []

    # ------------------------------------------------------------------ #
    # Public API (thread-safe)                                            #
    # ------------------------------------------------------------------ #

    def show(self):
        self._root.after(0, self._do_show)

    def hide(self, delay_ms: int = 800):
        self._root.after(delay_ms, self._do_hide)

    def set_state(self, state: str):
        """Change orb accent color and dot behavior. Call before set_status/replace_text."""
        self._root.after(0, self._do_set_state, state)

    def set_status(self, text: str):
        """Show a plain status message in the bubble (no per-word animation)."""
        self._root.after(0, self._do_set_status, text)

    def append_text(self, words: str):
        """Append words to bubble with per-word fade-in animation."""
        self._root.after(0, self._do_append_text, words)

    def replace_text(self, text: str):
        """Clear bubble and redraw full text immediately at full brightness."""
        self._root.after(0, self._do_replace_text, text)

    # ------------------------------------------------------------------ #
    # Internal — main thread only                                         #
    # ------------------------------------------------------------------ #

    def _do_show(self):
        if self._window is None:
            self._build_window()
        self._window.deiconify()
        self._window.lift()
        self._visible = True
        self._alpha = 0.0
        self._accent = S.ACCENT_GRAY
        self._target_accent = S.ACCENT_GRAY
        self._dot_speed = 0.0
        self._dot_rms_active = False
        self._do_fade_in()
        self._schedule_wave()

    def _do_hide(self):
        self._visible = False
        self._do_fade_out()
        self._hide_bubble()

    def _do_set_state(self, state: str):
        target = self._STATE_COLORS.get(state, S.ACCENT_GRAY)
        self._target_accent = target
        self._accent_lerp_step = 0
        # Dot behavior
        if state == "recording":
            self._dot_speed = (2 * math.pi) / (360 / 60) * (S.WAVE_INTERVAL_MS / 1000)
            self._dot_rms_active = True
        elif state == "transcribing":
            self._dot_speed = (2 * math.pi) / (360 / 30) * (S.WAVE_INTERVAL_MS / 1000)
            self._dot_rms_active = False
        else:  # success / error
            self._dot_speed = 0.0
            self._dot_rms_active = False

    def _do_set_status(self, text: str):
        """Plain text — clear words and show with single create_text."""
        self._clear_words()
        if text:
            self._ensure_bubble(text)
            self._draw_plain_text(text)
            self._fade_bubble_in()
        else:
            self._hide_bubble()

    def _do_append_text(self, words: str):
        for word in words.split():
            self._append_word(word)
        self._fade_bubble_in()

    def _do_replace_text(self, text: str):
        self._clear_words()
        words = text.split()
        if not words:
            return
        # Reset layout
        self._current_line_w = S.BUBBLE_PAD_X
        self._current_line_y = S.BUBBLE_PAD_Y
        bw = self._bubble_w or S.BUBBLE_MIN_W
        for word in words:
            self._place_word(word, color=S.TEXT_PRIMARY, bw=bw)
        self._fade_bubble_in()

    # ------------------------------------------------------------------ #
    # Orb window construction                                             #
    # ------------------------------------------------------------------ #

    def _orb_xy(self) -> tuple[int, int]:
        try:
            rect = ctypes.wintypes.RECT()
            ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(rect), 0)
            wa_w = rect.right - rect.left
            x = rect.left + (wa_w - S.ORB_SIZE) // 2
            y = rect.bottom - S.ORB_SIZE - 12
            return x, y
        except Exception:
            sw = self._root.winfo_screenwidth()
            sh = self._root.winfo_screenheight()
            return (sw - S.ORB_SIZE) // 2, sh - S.ORB_SIZE - 60

    def _build_window(self):
        win = tk.Toplevel(self._root)
        win.overrideredirect(True)
        win.wm_attributes("-topmost", True)
        win.wm_attributes("-alpha", 0.0)
        win.configure(bg=self._TRANSPARENT)
        win.resizable(False, False)
        win.wm_attributes("-transparentcolor", self._TRANSPARENT)

        x, y = self._orb_xy()
        win.geometry(f"{S.ORB_SIZE}x{S.ORB_SIZE}+{x}+{y}")

        canvas = tk.Canvas(
            win,
            width=S.ORB_SIZE,
            height=S.ORB_SIZE,
            bg=self._TRANSPARENT,
            highlightthickness=0,
            bd=0,
        )
        canvas.place(x=0, y=0)

        cx = cy = S.ORB_SIZE // 2

        # Glow rings (outer → inner, drawn first so they appear behind)
        outer_color = _lerp_color(self._TRANSPARENT, self._accent, 0.12)
        mid_color = _lerp_color(self._TRANSPARENT, self._accent, 0.22)
        r1 = S.ORB_RADIUS
        r2 = 30
        outer_id = canvas.create_oval(cx - r1, cy - r1, cx + r1, cy + r1,
                                      fill=outer_color, outline="")
        mid_id = canvas.create_oval(cx - r2, cy - r2, cx + r2, cy + r2,
                                    fill=mid_color, outline="")
        self._glow_ids = [outer_id, mid_id]

        # Main circle (spec calls for 1.5px outline but tkinter only accepts int — use width=2
        # which is the closest achievable value)
        r = S.ORB_INNER_RADIUS
        self._circle_id = canvas.create_oval(
            cx - r, cy - r, cx + r, cy + r,
            fill=S.BG_DARK, outline=self._accent, width=2,
        )

        # Orbital dots
        self._dot_ids = []
        for i in range(S.ORB_DOT_COUNT):
            angle = (2 * math.pi / S.ORB_DOT_COUNT) * i
            dx = cx + S.ORB_ORBIT_RADIUS * math.cos(angle)
            dy = cy + S.ORB_ORBIT_RADIUS * math.sin(angle)
            d = S.ORB_DOT_SIZE // 2
            dot_id = canvas.create_oval(
                dx - d, dy - d, dx + d, dy + d,
                fill=self._accent, outline="",
            )
            self._dot_ids.append(dot_id)

        self._window = win
        self._canvas = canvas

    # ------------------------------------------------------------------ #
    # Orb animation                                                       #
    # ------------------------------------------------------------------ #

    def _schedule_wave(self):
        if not self._visible:
            return
        self._update_orb()
        self._wave_job = self._root.after(S.WAVE_INTERVAL_MS, self._schedule_wave)

    def _update_orb(self):
        if not self._canvas:
            return

        # Drain RMS queue
        rms = 0.0
        try:
            while True:
                rms = self._rms_queue.get_nowait()
        except queue.Empty:
            pass

        self._tick += 1

        # Lerp accent color
        if self._accent_lerp_step < self._accent_lerp_total:
            self._accent_lerp_step += 1
            t = self._accent_lerp_step / self._accent_lerp_total
            t_ease = t * t * (3 - 2 * t)
            self._accent = _lerp_color(self._accent, self._target_accent, t_ease)

        # Update glow rings
        outer_c = _lerp_color(self._TRANSPARENT, self._accent, 0.12)
        mid_c = _lerp_color(self._TRANSPARENT, self._accent, 0.22)
        self._canvas.itemconfig(self._glow_ids[0], fill=outer_c)
        self._canvas.itemconfig(self._glow_ids[1], fill=mid_c)

        # Update main circle outline
        self._canvas.itemconfig(self._circle_id, outline=self._accent)

        # Rotate + scale dots
        self._dot_angle += self._dot_speed
        cx = cy = S.ORB_SIZE // 2

        dot_scale = 1.0
        if self._dot_rms_active:
            dot_scale = 0.7 + min(rms * 3, 1.0) * 0.6   # 0.7–1.3

        for i, dot_id in enumerate(self._dot_ids):
            angle = self._dot_angle + (2 * math.pi / S.ORB_DOT_COUNT) * i
            dx = cx + S.ORB_ORBIT_RADIUS * math.cos(angle)
            dy = cy + S.ORB_ORBIT_RADIUS * math.sin(angle)
            d = max(1, int((S.ORB_DOT_SIZE // 2) * dot_scale))
            self._canvas.coords(dot_id, dx - d, dy - d, dx + d, dy + d)
            self._canvas.itemconfig(dot_id, fill=self._accent)

    # ------------------------------------------------------------------ #
    # Orb fade in / out                                                   #
    # ------------------------------------------------------------------ #

    def _do_fade_in(self):
        if self._fade_job:
            self._root.after_cancel(self._fade_job)
        self._step_fade(0.0, 1.0, S.FADE_STEPS)

    def _do_fade_out(self):
        if self._wave_job:
            self._root.after_cancel(self._wave_job)
            self._wave_job = None
        if self._fade_job:
            self._root.after_cancel(self._fade_job)
        self._step_fade(self._alpha, 0.0, S.FADE_STEPS, on_done=self._on_hidden)

    def _step_fade(self, start: float, end: float, steps: int,
                   step: int = 0, on_done: Callable | None = None):
        if step > steps:
            self._alpha = end
            if self._window:
                self._window.wm_attributes("-alpha", end)
            if on_done:
                on_done()
            return
        t = step / steps
        t_ease = t * t * (3 - 2 * t)
        alpha = start + (end - start) * t_ease
        self._alpha = alpha
        if self._window:
            self._window.wm_attributes("-alpha", alpha)
        self._fade_job = self._root.after(
            S.FADE_INTERVAL_MS,
            self._step_fade, start, end, steps, step + 1, on_done,
        )

    def _on_hidden(self):
        if self._window:
            self._window.withdraw()
        self._dot_angle = 0.0
        self._words.clear()

    # ------------------------------------------------------------------ #
    # Bubble window                                                       #
    # ------------------------------------------------------------------ #

    def _bubble_xy(self, bw: int, bh: int) -> tuple[int, int]:
        ox, oy = self._orb_xy()
        x = ox + (S.ORB_SIZE - bw) // 2
        y = oy - bh - S.BUBBLE_GAP
        return x, y

    def _ensure_font(self):
        if self._font is None:
            for family in (S.FONT_FAMILY, S.FONT_FAMILY_FALLBACK, S.FONT_FAMILY_FALLBACK2):
                try:
                    f = tkfont.Font(family=family, size=S.FONT_SIZE_NORMAL)
                    f.measure("x")   # test availability
                    self._font = f
                    break
                except Exception:
                    continue
            if self._font is None:
                self._font = tkfont.Font(size=S.FONT_SIZE_NORMAL)
            self._line_h = self._font.metrics("linespace")

    def _ensure_bubble(self, initial_text: str = ""):
        """Create bubble window if not present; compute initial size."""
        self._ensure_font()
        bw, bh = self._measure_bubble(initial_text)
        bw = max(S.BUBBLE_MIN_W, bw)

        if self._text_win is None or not self._text_win.winfo_exists():
            bx, by = self._bubble_xy(bw, bh)
            self._bubble_base_x = bx
            self._bubble_base_y = by
            self._bubble_w = bw
            self._bubble_h = bh

            win = tk.Toplevel(self._root)
            win.overrideredirect(True)
            win.wm_attributes("-topmost", True)
            win.wm_attributes("-alpha", 0.0)
            win.configure(bg=self._TRANSPARENT)
            win.wm_attributes("-transparentcolor", self._TRANSPARENT)
            win.geometry(f"{bw}x{bh}+{bx}+{by + 8}")

            canvas = tk.Canvas(
                win, width=bw, height=bh,
                bg=self._TRANSPARENT, highlightthickness=0, bd=0,
            )
            canvas.place(x=0, y=0)
            self._draw_bubble_bg(canvas, bw, bh)

            self._text_win = win
            self._text_canvas = canvas
            self._bubble_alpha = 0.0
            # Reset layout cursor
            self._words = []
            self._current_line_w = S.BUBBLE_PAD_X
            self._current_line_y = S.BUBBLE_PAD_Y
        else:
            # Grow window if needed (grow-only)
            if bw > self._bubble_w or bh > self._bubble_h:
                new_w = max(self._bubble_w, bw)
                new_h = max(self._bubble_h, bh)
                self._resize_bubble(new_w, new_h)

    def _measure_bubble(self, text: str) -> tuple[int, int]:
        self._ensure_font()
        if not text:
            return S.BUBBLE_MIN_W, self._line_h + 2 * S.BUBBLE_PAD_Y
        max_text_w = S.BUBBLE_MAX_W - 2 * S.BUBBLE_PAD_X
        words = text.split()
        lines = 1
        line_w = 0
        for word in words:
            w = self._font.measure(word + " ")
            if line_w + w > max_text_w and line_w > 0:
                lines += 1
                line_w = w
            else:
                line_w += w
        text_w = min(S.BUBBLE_MAX_W, max(S.BUBBLE_MIN_W, line_w + 2 * S.BUBBLE_PAD_X))
        bh = lines * self._line_h + 2 * S.BUBBLE_PAD_Y
        return text_w, bh

    def _draw_bubble_bg(self, canvas: tk.Canvas, w: int, h: int):
        r = S.BUBBLE_RADIUS
        # Approximate rgba(28,28,30,0.92) using lerp from transparency key
        fill = _lerp_color(self._TRANSPARENT, "#1C1C1E", 0.92)
        # Border color: lerp white at 10% from dark bg
        border = _lerp_color("#1C1C1E", "#FFFFFF", 0.10)
        # Draw filled rounded rect (fill)
        canvas.create_arc(0, 0, r*2, r*2, start=90, extent=90, fill=fill, outline=fill)
        canvas.create_arc(w-r*2, 0, w, r*2, start=0, extent=90, fill=fill, outline=fill)
        canvas.create_arc(w-r*2, h-r*2, w, h, start=270, extent=90, fill=fill, outline=fill)
        canvas.create_arc(0, h-r*2, r*2, h, start=180, extent=90, fill=fill, outline=fill)
        canvas.create_rectangle(r, 0, w-r, h, fill=fill, outline="")
        canvas.create_rectangle(0, r, w, h-r, fill=fill, outline="")
        # Draw border (slightly lighter arcs on top)
        canvas.create_arc(0, 0, r*2, r*2, start=90, extent=90, style="arc", outline=border)
        canvas.create_arc(w-r*2, 0, w, r*2, start=0, extent=90, style="arc", outline=border)
        canvas.create_arc(w-r*2, h-r*2, w, h, start=270, extent=90, style="arc", outline=border)
        canvas.create_arc(0, h-r*2, r*2, h, start=180, extent=90, style="arc", outline=border)
        canvas.create_line(r, 0, w-r, 0, fill=border)
        canvas.create_line(r, h, w-r, h, fill=border)
        canvas.create_line(0, r, 0, h-r, fill=border)
        canvas.create_line(w, r, w, h-r, fill=border)

    def _resize_bubble(self, new_w: int, new_h: int):
        if not self._text_win or not self._text_win.winfo_exists():
            return
        old_h = self._bubble_h
        self._bubble_w = new_w
        self._bubble_h = new_h
        dy = new_h - old_h
        self._bubble_base_y -= dy
        self._text_win.geometry(f"{new_w}x{new_h}+{self._bubble_base_x}+{self._bubble_base_y}")
        # Redraw bg on resized canvas
        self._text_canvas.config(width=new_w, height=new_h)
        self._draw_bubble_bg(self._text_canvas, new_w, new_h)

    # ------------------------------------------------------------------ #
    # Word layout                                                         #
    # ------------------------------------------------------------------ #

    def _place_word(self, word: str, color: str, bw: int):
        """Place one word on canvas at current cursor position."""
        self._ensure_font()
        max_text_w = bw - 2 * S.BUBBLE_PAD_X
        word_w = self._font.measure(word + " ")

        if self._current_line_w + word_w > S.BUBBLE_PAD_X + max_text_w and \
                self._current_line_w > S.BUBBLE_PAD_X:
            # Wrap to next line
            self._current_line_y += self._line_h
            self._current_line_w = S.BUBBLE_PAD_X
            # Grow bubble upward if needed
            needed_h = self._current_line_y + self._line_h + S.BUBBLE_PAD_Y
            if needed_h > self._bubble_h:
                self._resize_bubble(self._bubble_w, needed_h)

        x = self._current_line_w
        y = self._current_line_y
        tid = self._text_canvas.create_text(
            x, y,
            text=word,
            fill=color,
            font=self._font,
            anchor="nw",
        )
        self._words.append({"id": tid, "step": 0})
        self._current_line_w += word_w

    def _append_word(self, word: str):
        """Append word with dim color, start fade-in."""
        if not self._text_win or not self._text_win.winfo_exists():
            self._ensure_bubble("")
        bw = self._bubble_w or S.BUBBLE_MIN_W
        self._place_word(word, S.TEXT_DIM, bw)
        idx = len(self._words) - 1
        self._animate_word_fade(idx)

    def _animate_word_fade(self, idx: int, step: int = 0):
        if idx >= len(self._words):
            return
        entry = self._words[idx]
        if step >= S.WORD_FADE_STEPS:
            if self._text_canvas:
                self._text_canvas.itemconfig(entry["id"], fill=S.TEXT_PRIMARY)
            return
        t = step / S.WORD_FADE_STEPS
        color = _lerp_color(S.TEXT_DIM, S.TEXT_PRIMARY, t)
        if self._text_canvas:
            self._text_canvas.itemconfig(entry["id"], fill=color)
        job = self._root.after(
            S.WORD_FADE_INTERVAL_MS,
            self._animate_word_fade, idx, step + 1,
        )
        self._word_fade_jobs.append(job)

    def _clear_words(self):
        for job in self._word_fade_jobs:
            self._root.after_cancel(job)
        self._word_fade_jobs.clear()
        if self._text_canvas:
            for entry in self._words:
                self._text_canvas.delete(entry["id"])
        self._words.clear()
        self._current_line_w = S.BUBBLE_PAD_X
        self._current_line_y = S.BUBBLE_PAD_Y

    def _draw_plain_text(self, text: str):
        """Draw text as a single create_text item (for status messages)."""
        if not self._text_canvas:
            return
        bw = self._bubble_w or S.BUBBLE_MIN_W
        tid = self._text_canvas.create_text(
            S.BUBBLE_PAD_X, S.BUBBLE_PAD_Y,
            text=text,
            fill=S.TEXT_PRIMARY,
            font=self._font,
            anchor="nw",
            width=bw - 2 * S.BUBBLE_PAD_X,
        )
        self._words.append({"id": tid, "step": S.WORD_FADE_STEPS})

    # ------------------------------------------------------------------ #
    # Bubble fade                                                         #
    # ------------------------------------------------------------------ #

    def _fade_bubble_in(self):
        if not self._text_win or not self._text_win.winfo_exists():
            return
        if self._bubble_fade_job:
            self._root.after_cancel(self._bubble_fade_job)
            self._bubble_fade_job = None
        self._step_bubble_fade(self._bubble_alpha, 1.0, S.FADE_STEPS)

    def _hide_bubble(self):
        if self._text_win is None or not self._text_win.winfo_exists():
            return
        if self._bubble_fade_job:
            self._root.after_cancel(self._bubble_fade_job)
            self._bubble_fade_job = None
        self._step_bubble_fade(self._bubble_alpha, 0.0, S.FADE_STEPS,
                               on_done=self._on_bubble_hidden)

    def _step_bubble_fade(self, start: float, end: float, steps: int,
                          step: int = 0, on_done: Callable | None = None):
        if step > steps:
            self._bubble_alpha = end
            if self._text_win and self._text_win.winfo_exists():
                self._text_win.wm_attributes("-alpha", end)
            if on_done:
                on_done()
            return

        t = step / steps
        t_ease = t * t * (3 - 2 * t)
        alpha = start + (end - start) * t_ease
        self._bubble_alpha = alpha

        if self._text_win and self._text_win.winfo_exists():
            self._text_win.wm_attributes("-alpha", alpha)
            if end > start:
                slide = int(8 * (1 - t_ease))
                self._text_win.geometry(
                    f"+{self._bubble_base_x}+{self._bubble_base_y + slide}"
                )

        self._bubble_fade_job = self._root.after(
            S.FADE_INTERVAL_MS,
            self._step_bubble_fade, start, end, steps, step + 1, on_done,
        )

    def _on_bubble_hidden(self):
        if self._text_win and self._text_win.winfo_exists():
            self._text_win.destroy()
        self._text_win = None
        self._text_canvas = None
        self._bubble_alpha = 0.0
        self._bubble_w = 0
        self._bubble_h = 0
        self._words.clear()
        self._current_line_w = S.BUBBLE_PAD_X
        self._current_line_y = S.BUBBLE_PAD_Y


def _lerp_color(c1: str, c2: str, t: float) -> str:
    def parse(c):
        c = c.lstrip("#")
        return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    r1, g1, b1 = parse(c1)
    r2, g2, b2 = parse(c2)
    t = max(0.0, min(1.0, t))
    return f"#{int(r1+(r2-r1)*t):02x}{int(g1+(g2-g1)*t):02x}{int(b1+(b2-b1)*t):02x}"
```

- [ ] **Step 2: Verify app starts without import errors**

```bash
.venv/Scripts/activate && python -c "from app.ui.overlay import OverlayWindow; print('OK')"
```
Expected: `OK`

- [ ] **Step 3: Launch app and verify orb appears on hotkey**

```bash
.venv/Scripts/activate && python main.py
```
- Press the hotkey (`Ctrl+Shift+Space` by default) — a small circular orb should appear at the bottom center of the screen
- Release — it should fade out
- No pill/bars should be visible

- [ ] **Step 4: Commit**

```bash
git add app/ui/styles.py app/ui/overlay.py
git commit -m "feat: replace pill+bars overlay with circular orb (glow + orbital dots)"
```

---

## Task 5: Update main.py — streaming loop + set_state calls

**Files:**
- Modify: `main.py`

- [ ] **Step 1: Replace main.py**

```python
"""
Voice Recognition — точка входа.

Запуск: python main.py
Горячая клавиша по умолчанию: Ctrl+Shift+Space
"""

import sys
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
```

- [ ] **Step 2: Verify app starts**

```bash
.venv/Scripts/activate && python -c "
import customtkinter as ctk
ctk.set_appearance_mode('dark')
from main import VoiceRecognitionApp
print('Import OK')
"
```
Expected: `Import OK`

- [ ] **Step 3: End-to-end manual test**

```bash
.venv/Scripts/activate && python main.py
```

Test flow:
1. Press hotkey — orb appears with **blue** color, dots start rotating
2. Say a few words — after ~1.5s first words appear in bubble above orb
3. Keep speaking — more words append with fade-in animation
4. Release hotkey — orb color transitions to **green** on success
5. Final text inserts into focused window, overlay fades out
6. Trigger a second recording without speaking — orb turns **red**, status "Ничего не записано"

- [ ] **Step 4: Commit**

```bash
git add main.py
git commit -m "feat: add streaming transcription loop and orb state management"
```

---

## Final Verification

- [ ] **Run all unit tests**

```bash
.venv/Scripts/activate && python -m pytest tests/ -v
```
Expected: all tests PASS

- [ ] **Check app handles model change gracefully**

Open Settings (tray icon → Settings), change model size. Verify:
- App doesn't hang
- Hotkey works after model reloads
- New recording shows orb correctly

- [ ] **Final commit tag**

```bash
git tag v-ui-redesign
```
