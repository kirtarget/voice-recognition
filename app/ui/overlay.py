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
    Pill-shaped equalizer overlay + animated text bubble above it.
    Both windows use the #010203 transparentcolor trick for shaped windows.
    """

    # Colour used as transparency key — must not appear in drawn UI
    _TRANSPARENT = "#010203"

    def __init__(self, root: ctk.CTk, rms_queue: queue.Queue):
        self._root = root
        self._rms_queue = rms_queue

        # Pill window
        self._window: tk.Toplevel | None = None
        self._canvas: tk.Canvas | None = None
        self._bar_ids: list[int] = []
        self._bar_heights = [float(S.BAR_MIN_HEIGHT)] * S.BAR_COUNT
        self._bar_phases = [random.uniform(0, math.pi * 2) for _ in range(S.BAR_COUNT)]
        self._bar_start_x: int = 0
        self._bar_cy: int = 0
        self._alpha = 0.0
        self._visible = False
        self._wave_job = None
        self._fade_job = None
        self._tick = 0

        # Bubble window
        self._text_win: tk.Toplevel | None = None
        self._text_canvas: tk.Canvas | None = None
        self._text_id: int = 0
        self._bubble_alpha: float = 0.0
        self._bubble_fade_job = None
        self._bubble_base_x: int = 0
        self._bubble_base_y: int = 0

    # ------------------------------------------------------------------ #
    # Public API (thread-safe)                                            #
    # ------------------------------------------------------------------ #

    def show(self):
        self._root.after(0, self._do_show)

    def hide(self, delay_ms: int = 800):
        self._root.after(delay_ms, self._do_hide)

    def set_status(self, text: str):
        self._root.after(0, self._do_set_status, text)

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
        self._do_fade_in()
        self._schedule_wave()

    def _do_hide(self):
        self._visible = False
        self._do_fade_out()
        self._hide_bubble()

    def _do_set_status(self, text: str):
        if text:
            self._show_bubble(text)
        else:
            self._hide_bubble()

    # ------------------------------------------------------------------ #
    # Pill window construction                                            #
    # ------------------------------------------------------------------ #

    def _pill_xy(self) -> tuple[int, int]:
        """Compute pill top-left position using work area."""
        try:
            rect = ctypes.wintypes.RECT()
            ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(rect), 0)
            wa_w = rect.right - rect.left
            x = rect.left + (wa_w - S.OVERLAY_WIDTH) // 2
            y = rect.bottom - S.OVERLAY_HEIGHT - 12
            return x, y
        except Exception:
            sw = self._root.winfo_screenwidth()
            sh = self._root.winfo_screenheight()
            return (sw - S.OVERLAY_WIDTH) // 2, sh - S.OVERLAY_HEIGHT - 60

    def _build_window(self):
        win = tk.Toplevel(self._root)
        win.overrideredirect(True)
        win.wm_attributes("-topmost", True)
        win.wm_attributes("-alpha", 0.0)
        win.configure(bg=self._TRANSPARENT)
        win.resizable(False, False)
        win.wm_attributes("-transparentcolor", self._TRANSPARENT)

        x, y = self._pill_xy()
        win.geometry(f"{S.OVERLAY_WIDTH}x{S.OVERLAY_HEIGHT}+{x}+{y}")

        canvas = tk.Canvas(
            win,
            width=S.OVERLAY_WIDTH,
            height=S.OVERLAY_HEIGHT,
            bg=self._TRANSPARENT,
            highlightthickness=0,
            bd=0,
        )
        canvas.place(x=0, y=0)

        self._draw_pill(canvas)
        self._build_bars(canvas)

        self._window = win
        self._canvas = canvas

    def _draw_pill(self, canvas: tk.Canvas):
        w, h, r = S.OVERLAY_WIDTH, S.OVERLAY_HEIGHT, S.OVERLAY_RADIUS
        canvas.create_arc(0, 0, r * 2, h, start=90, extent=180,
                          fill=S.BG_SECONDARY, outline=S.BORDER_COLOR)
        canvas.create_arc(w - r * 2, 0, w, h, start=270, extent=180,
                          fill=S.BG_SECONDARY, outline=S.BORDER_COLOR)
        canvas.create_rectangle(r, 0, w - r, h,
                                fill=S.BG_SECONDARY, outline="")
        canvas.create_rectangle(r, 1, w - r, h - 1,
                                fill=S.BG_SECONDARY, outline="")

    def _build_bars(self, canvas: tk.Canvas):
        total_w = S.BAR_COUNT * S.BAR_WIDTH + (S.BAR_COUNT - 1) * S.BAR_GAP
        cx = S.OVERLAY_WIDTH // 2
        cy = S.OVERLAY_HEIGHT // 2
        start_x = cx - total_w // 2

        self._bar_ids = []
        self._bar_cy = cy
        self._bar_start_x = start_x

        for i in range(S.BAR_COUNT):
            x0 = start_x + i * (S.BAR_WIDTH + S.BAR_GAP)
            h = S.BAR_MIN_HEIGHT
            rid = canvas.create_rectangle(
                x0, cy - h // 2,
                x0 + S.BAR_WIDTH, cy + h // 2,
                fill=S.ACCENT_BLUE, outline="",
            )
            self._bar_ids.append(rid)

    # ------------------------------------------------------------------ #
    # Waveform animation                                                  #
    # ------------------------------------------------------------------ #

    def _schedule_wave(self):
        if not self._visible:
            return
        self._update_wave()
        self._wave_job = self._root.after(S.WAVE_INTERVAL_MS, self._schedule_wave)

    def _update_wave(self):
        if not self._canvas or not self._bar_ids:
            return

        rms = 0.0
        try:
            while True:
                rms = self._rms_queue.get_nowait()
        except queue.Empty:
            pass

        boosted = min(rms * S.BAR_SENSITIVITY, 1.0)

        self._tick += 1
        t = self._tick * 0.08

        for i, rid in enumerate(self._bar_ids):
            wave = (math.sin(t + self._bar_phases[i]) + 1) * 0.5
            if boosted < S.BAR_RMS_THRESHOLD:
                target = S.BAR_MIN_HEIGHT + wave * 4
            else:
                target = S.BAR_MIN_HEIGHT + boosted * (S.BAR_MAX_HEIGHT - S.BAR_MIN_HEIGHT) * (0.4 + wave * 0.6)

            target = max(S.BAR_MIN_HEIGHT, min(S.BAR_MAX_HEIGHT, target))
            current = self._bar_heights[i]
            self._bar_heights[i] = current + (target - current) * 0.35

            h = int(self._bar_heights[i])
            x0 = self._bar_start_x + i * (S.BAR_WIDTH + S.BAR_GAP)
            cy = self._bar_cy

            brightness = min(boosted * 3, 1.0)
            color = _lerp_color(S.ACCENT_BLUE, S.ACCENT_BLUE_LIGHT, brightness)

            self._canvas.coords(rid, x0, cy - h // 2, x0 + S.BAR_WIDTH, cy + h // 2)
            self._canvas.itemconfig(rid, fill=color)

    # ------------------------------------------------------------------ #
    # Pill fade in / out                                                  #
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
        self._bar_heights = [float(S.BAR_MIN_HEIGHT)] * S.BAR_COUNT

    # ------------------------------------------------------------------ #
    # Bubble window                                                       #
    # ------------------------------------------------------------------ #

    def _bubble_position(self, bw: int, bh: int) -> tuple[int, int]:
        """Center bubble horizontally above pill using work area (reliable)."""
        px, py = self._pill_xy()
        x = px + (S.OVERLAY_WIDTH - bw) // 2
        y = py - bh - S.BUBBLE_GAP
        return x, y

    def _measure_bubble(self, text: str) -> tuple[int, int]:
        """Return (width, height) for a bubble containing text."""
        max_text_w = S.BUBBLE_MAX_W - 2 * S.BUBBLE_PAD_X
        font = tkfont.Font(family=S.FONT_FAMILY, size=S.FONT_SIZE_NORMAL)
        line_h = font.metrics("linespace")

        # Word-wrap manually to count lines
        words = text.split()
        lines: list[str] = []
        current: list[str] = []
        current_w = 0
        for word in words:
            w = font.measure(word + " ")
            if current_w + w > max_text_w and current:
                lines.append(" ".join(current))
                current = [word]
                current_w = w
            else:
                current.append(word)
                current_w += w
        if current:
            lines.append(" ".join(current))
        if not lines:
            lines = [text]

        text_w = max(font.measure(ln) for ln in lines)
        text_h = len(lines) * line_h

        bw = max(S.OVERLAY_WIDTH, min(S.BUBBLE_MAX_W, text_w + 2 * S.BUBBLE_PAD_X))
        bh = text_h + 2 * S.BUBBLE_PAD_Y
        return bw, bh

    def _show_bubble(self, text: str):
        bw, bh = self._measure_bubble(text)

        if self._text_win is None or not self._text_win.winfo_exists():
            self._build_bubble(text, bw, bh)
        else:
            self._text_canvas.itemconfig(self._text_id, text=text)
            bx, by = self._bubble_position(bw, bh)
            self._bubble_base_x = bx
            self._bubble_base_y = by
            self._text_win.geometry(f"{bw}x{bh}+{bx}+{by}")

        if self._bubble_fade_job:
            self._root.after_cancel(self._bubble_fade_job)
            self._bubble_fade_job = None
        self._step_bubble_fade(self._bubble_alpha, 1.0, S.FADE_STEPS)

    def _build_bubble(self, text: str, bw: int, bh: int):
        bx, by = self._bubble_position(bw, bh)
        self._bubble_base_x = bx
        self._bubble_base_y = by

        win = tk.Toplevel(self._root)
        win.overrideredirect(True)
        win.wm_attributes("-topmost", True)
        win.wm_attributes("-alpha", 0.0)
        win.configure(bg=self._TRANSPARENT)
        win.wm_attributes("-transparentcolor", self._TRANSPARENT)
        win.geometry(f"{bw}x{bh}+{bx}+{by + 8}")  # start 8px lower for slide

        canvas = tk.Canvas(
            win, width=bw, height=bh,
            bg=self._TRANSPARENT, highlightthickness=0, bd=0,
        )
        canvas.place(x=0, y=0)
        self._draw_bubble(canvas, bw, bh)

        tid = canvas.create_text(
            S.BUBBLE_PAD_X, S.BUBBLE_PAD_Y,
            text=text,
            fill=S.TEXT_PRIMARY,
            font=(S.FONT_FAMILY, S.FONT_SIZE_NORMAL),
            anchor="nw",
            width=bw - 2 * S.BUBBLE_PAD_X,
        )
        self._text_win = win
        self._text_canvas = canvas
        self._text_id = tid
        self._bubble_alpha = 0.0

    def _draw_bubble(self, canvas: tk.Canvas, w: int, h: int):
        r = S.BUBBLE_RADIUS
        c = S.BG_SECONDARY
        canvas.create_arc(0, 0, r * 2, r * 2, start=90, extent=90, fill=c, outline=c)
        canvas.create_arc(w - r * 2, 0, w, r * 2, start=0, extent=90, fill=c, outline=c)
        canvas.create_arc(w - r * 2, h - r * 2, w, h, start=270, extent=90, fill=c, outline=c)
        canvas.create_arc(0, h - r * 2, r * 2, h, start=180, extent=90, fill=c, outline=c)
        canvas.create_rectangle(r, 0, w - r, h, fill=c, outline="")
        canvas.create_rectangle(0, r, w, h - r, fill=c, outline="")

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
            # Slide up while fading in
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
        self._text_id = 0
        self._bubble_alpha = 0.0


def _lerp_color(c1: str, c2: str, t: float) -> str:
    def parse(c):
        c = c.lstrip("#")
        return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    r1, g1, b1 = parse(c1)
    r2, g2, b2 = parse(c2)
    return f"#{int(r1+(r2-r1)*t):02x}{int(g1+(g2-g1)*t):02x}{int(b1+(b2-b1)*t):02x}"
