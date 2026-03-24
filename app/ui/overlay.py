import ctypes
import ctypes.wintypes
import math
import queue
import tkinter as tk
import tkinter.font as tkfont
from typing import Callable

import customtkinter as ctk

from app.ui import styles as S


class _AccentPolicy(ctypes.Structure):
    _fields_ = [
        ("AccentState",   ctypes.c_uint),
        ("AccentFlags",   ctypes.c_uint),
        ("GradientColor", ctypes.c_uint),
        ("AnimationId",   ctypes.c_uint),
    ]


class _WinCompAttrData(ctypes.Structure):
    _fields_ = [
        ("Attribute",  ctypes.c_uint),
        ("Data",       ctypes.c_void_p),
        ("SizeOfData", ctypes.c_size_t),
    ]


def _apply_acrylic(hwnd: int, tint_aabbggrr: int = 0xCC1C1C1E) -> bool:
    """Apply Windows Acrylic blur-behind to a window. Returns True on success."""
    try:
        policy = _AccentPolicy()
        policy.AccentState   = 4        # ACCENT_ENABLE_ACRYLICBLURBEHIND
        policy.AccentFlags   = 0
        policy.GradientColor = tint_aabbggrr  # AABBGGRR: alpha=0xCC, dark tint
        policy.AnimationId   = 0

        data = _WinCompAttrData()
        data.Attribute   = 19           # WCA_ACCENT_POLICY
        data.Data        = ctypes.cast(ctypes.byref(policy), ctypes.c_void_p)
        data.SizeOfData  = ctypes.sizeof(policy)

        ctypes.windll.user32.SetWindowCompositionAttribute(hwnd, ctypes.byref(data))
        return True
    except Exception:
        return False


def _apply_dwm_rounded_corners(hwnd: int) -> None:
    """Apply DWM rounded corners on Windows 11 (build >= 22000). Silent no-op elsewhere."""
    try:
        DWMWCP_ROUND = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, 33,  # DWMWA_WINDOW_CORNER_PREFERENCE
            ctypes.byref(DWMWCP_ROUND),
            ctypes.sizeof(DWMWCP_ROUND),
        )
    except Exception:
        pass


class OverlayWindow:
    """
    Circular orb overlay + animated text bubble above it.
    The orb uses the #010203 transparentcolor chroma-key trick for shaping.
    The bubble uses Windows Acrylic blur (SetWindowCompositionAttribute) for frosted glass.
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
        self._glow_ids: list[int] = []     # 1px rings: r=ORB_RADIUS→ORB_INNER_RADIUS
        self._gradient_ids: list[int] = [] # 1px rings: r=ORB_INNER_RADIUS→1 (body)
        self._glow_radii: list[int] = []   # cached radius sequence for glow
        self._body_radii: list[int] = []   # cached radius sequence for body
        self._ping_ids: list[int] = []     # 2 expanding ring outlines
        self._circle_id: int = 0           # kept for compat (= gradient_ids[0])
        self._highlight_id: int = 0        # unused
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

        # Ping + pulse state
        self._ping_phases: list[float] = [0.0, 0.5]  # normalized [0,1) per ring
        self._ping_active: bool = False
        self._ping_speed: float = 0.0
        self._pulse_t: float = 0.0
        self._rms_active: bool = False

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
        self._ping_phases = [0.0, 0.5]
        self._pulse_t = 0.0
        self._ping_active = False
        self._rms_active = False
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
        # Ping + pulse behavior
        if state == "recording":
            self._ping_active = True
            self._ping_speed = 1.0 / 30.0   # ~1.5s period (30 ticks × 50ms)
            self._rms_active = True
        elif state == "transcribing":
            self._ping_active = True
            self._ping_speed = 1.0 / 60.0   # ~3s period
            self._rms_active = False
        else:  # success / error
            self._ping_active = False
            self._rms_active = False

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
        self._ensure_bubble("")   # create bubble window if not present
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

        # Outer glow — 1px rings from ORB_RADIUS down to ORB_INNER_RADIUS+1
        # Alpha ramps via power curve: near-zero at outer, ~0.30 at inner edge
        self._glow_radii = list(range(S.ORB_RADIUS, S.ORB_INNER_RADIUS, -1))
        n_glow = len(self._glow_radii)
        self._glow_ids = []
        for i, r in enumerate(self._glow_radii):
            t = i / max(1, n_glow - 1)
            alpha = 0.30 * (t ** 1.5)
            color = _lerp_color(self._TRANSPARENT, self._accent, alpha)
            gid = canvas.create_oval(cx - r, cy - r, cx + r, cy + r,
                                     fill=color, outline="")
            self._glow_ids.append(gid)

        # Ping rings — two expanding outlines, initially invisible
        self._ping_ids = []
        r_inner = S.ORB_INNER_RADIUS
        for _ in range(2):
            pid = canvas.create_oval(
                cx - r_inner, cy - r_inner, cx + r_inner, cy + r_inner,
                outline="", fill="", width=2,
            )
            self._ping_ids.append(pid)

        # Body gradient — 1px rings from ORB_INNER_RADIUS down to 1
        # Color: sqrt curve from accent (outer edge) to near-white (center)
        self._body_radii = list(range(S.ORB_INNER_RADIUS, 0, -1))
        n_body = len(self._body_radii)
        self._gradient_ids = []
        for i, r_g in enumerate(self._body_radii):
            t = i / max(1, n_body - 1)
            white_t = math.sqrt(t) * 0.90
            fill = _lerp_color(self._accent, "#FFFFFF", white_t)
            gid = canvas.create_oval(cx - r_g, cy - r_g, cx + r_g, cy + r_g,
                                     fill=fill, outline="")
            self._gradient_ids.append(gid)
        self._circle_id = self._gradient_ids[0]  # compat alias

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

        # Update outer glow — alpha ramp (same curve as build)
        n_glow = len(self._glow_radii)
        for i, gid in enumerate(self._glow_ids):
            t = i / max(1, n_glow - 1)
            alpha = 0.30 * (t ** 1.5)
            self._canvas.itemconfig(gid, fill=_lerp_color(self._TRANSPARENT, self._accent, alpha))

        cx = cy = S.ORB_SIZE // 2

        # Pulse breathing
        self._pulse_t = (self._pulse_t + S.ORB_PULSE_SPEED) % (2 * math.pi)
        pulse_boost = S.ORB_PULSE_AMP * math.sin(self._pulse_t)
        if self._rms_active:
            pulse_boost += rms * 5

        # Update body gradient — scale all rings proportionally with pulse
        r_base = S.ORB_INNER_RADIUS + pulse_boost
        scale = r_base / S.ORB_INNER_RADIUS
        n_body = len(self._body_radii)
        for i, (gid, r_raw) in enumerate(zip(self._gradient_ids, self._body_radii)):
            t = i / max(1, n_body - 1)
            white_t = math.sqrt(t) * 0.90
            fill = _lerp_color(self._accent, "#FFFFFF", white_t)
            r_g = max(1, int(r_raw * scale))
            self._canvas.coords(gid, cx - r_g, cy - r_g, cx + r_g, cy + r_g)
            self._canvas.itemconfig(gid, fill=fill)

        # Update ping rings
        if self._ping_active:
            span = S.ORB_PING_MAX_R - S.ORB_INNER_RADIUS
            for i, pid in enumerate(self._ping_ids):
                t = self._ping_phases[i]
                r_p = int(S.ORB_INNER_RADIUS + t * span)
                alpha = (1.0 - t) * 0.45
                color = _lerp_color(self._TRANSPARENT, self._accent, alpha)
                self._canvas.coords(pid, cx - r_p, cy - r_p, cx + r_p, cy + r_p)
                self._canvas.itemconfig(pid, outline=color, fill="")
                self._ping_phases[i] = (self._ping_phases[i] + self._ping_speed) % 1.0
        else:
            for pid in self._ping_ids:
                self._canvas.itemconfig(pid, outline="")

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
        self._ping_phases = [0.0, 0.5]
        self._pulse_t = 0.0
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
            win.configure(bg="#1C1C1E")          # matches acrylic tint — no chroma-key needed
            win.geometry(f"{bw}x{bh}+{bx}+{by + 8}")
            # Apply acrylic and rounded corners after window is mapped.
            # On Windows, winfo_id() returns the child HWND; GetParent gives the top-level.
            win.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
            if not hwnd:
                hwnd = win.winfo_id()
            _apply_acrylic(hwnd)
            _apply_dwm_rounded_corners(hwnd)

            canvas = tk.Canvas(
                win, width=bw, height=bh,
                bg="#1C1C1E", highlightthickness=0, bd=0,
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
        # Thin border only — acrylic handles the background fill
        border = _lerp_color("#1C1C1E", "#FFFFFF", 0.12)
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
