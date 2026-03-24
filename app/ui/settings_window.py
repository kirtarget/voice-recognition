import tkinter as tk

import customtkinter as ctk
import sounddevice as sd

from app.ui import styles as S


class SettingsWindow:
    """
    Minimal settings panel: hotkey picker, model selector, microphone selector.
    Created lazily on first open.
    """

    def __init__(self, root: ctk.CTk, config, hotkey_manager, on_model_change=None):
        self._root = root
        self._config = config
        self._hotkey_manager = hotkey_manager
        self._on_model_change = on_model_change
        self._window: ctk.CTkToplevel | None = None

    def open(self):
        self._root.after(0, self._do_open)

    def _do_open(self):
        if self._window and self._window.winfo_exists():
            self._window.lift()
            self._window.focus_force()
            return

        win = ctk.CTkToplevel(self._root)
        win.title("Настройки диктовки")
        win.geometry("420x560")
        win.resizable(False, False)
        win.configure(fg_color=S.BG_DARK)
        win.wm_attributes("-topmost", True)
        self._window = win

        self._build_ui(win)
        win.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self, win: ctk.CTkToplevel):
        pad = {"padx": 24}

        # Title
        ctk.CTkLabel(
            win,
            text="Настройки",
            font=(S.FONT_FAMILY, S.FONT_SIZE_TITLE, "bold"),
            text_color=S.TEXT_PRIMARY,
        ).pack(anchor="w", padx=24, pady=(20, 16))

        # --- Hotkey ---
        self._section_label(win, "Горячая клавиша")
        self._hotkey_var = tk.StringVar(value=self._config.get("hotkey"))
        hotkey_frame = ctk.CTkFrame(win, fg_color=S.BG_SECONDARY, corner_radius=10)
        hotkey_frame.pack(fill="x", **pad, pady=(4, 16))

        self._hotkey_display = ctk.CTkLabel(
            hotkey_frame,
            textvariable=self._hotkey_var,
            font=(S.FONT_FAMILY, S.FONT_SIZE_NORMAL),
            text_color=S.TEXT_PRIMARY,
        )
        self._hotkey_display.pack(side="left", padx=14, pady=10)

        self._hotkey_btn = ctk.CTkButton(
            hotkey_frame,
            text="Изменить",
            width=90,
            height=30,
            font=(S.FONT_FAMILY, S.FONT_SIZE_SMALL),
            fg_color=S.BG_TERTIARY,
            hover_color=S.ACCENT_BLUE,
            corner_radius=8,
            command=self._start_hotkey_capture,
        )
        self._hotkey_btn.pack(side="right", padx=10, pady=10)

        # --- Model ---
        self._section_label(win, "Модель распознавания")
        model_frame = ctk.CTkFrame(win, fg_color=S.BG_SECONDARY, corner_radius=10)
        model_frame.pack(fill="x", **pad, pady=(4, 16))

        self._model_var = tk.StringVar(value=self._config.get("model", "medium"))
        ctk.CTkOptionMenu(
            model_frame,
            values=["small", "medium", "large-v3"],
            variable=self._model_var,
            font=(S.FONT_FAMILY, S.FONT_SIZE_NORMAL),
            fg_color=S.BG_TERTIARY,
            button_color=S.BG_TERTIARY,
            button_hover_color=S.ACCENT_BLUE,
            dropdown_fg_color=S.BG_SECONDARY,
            text_color=S.TEXT_PRIMARY,
            corner_radius=8,
            command=self._on_model_select,
        ).pack(fill="x", padx=10, pady=10)

        # --- Microphone ---
        self._section_label(win, "Микрофон")
        mic_frame = ctk.CTkFrame(win, fg_color=S.BG_SECONDARY, corner_radius=10)
        mic_frame.pack(fill="x", **pad, pady=(4, 16))

        devices = self._get_mic_names()
        saved_idx = self._config.get("microphone_index")
        if saved_idx is not None:
            try:
                default_mic = sd.query_devices(saved_idx)["name"]
            except Exception:
                default_mic = "По умолчанию"
        else:
            default_mic = "По умолчанию"
        self._mic_var = tk.StringVar(value=default_mic)
        self._mic_devices = ["По умолчанию"] + devices

        ctk.CTkOptionMenu(
            mic_frame,
            values=self._mic_devices,
            variable=self._mic_var,
            font=(S.FONT_FAMILY, S.FONT_SIZE_NORMAL),
            fg_color=S.BG_TERTIARY,
            button_color=S.BG_TERTIARY,
            button_hover_color=S.ACCENT_BLUE,
            dropdown_fg_color=S.BG_SECONDARY,
            text_color=S.TEXT_PRIMARY,
            corner_radius=8,
            command=self._on_mic_select,
        ).pack(fill="x", padx=10, pady=10)

    def _section_label(self, parent, text: str):
        ctk.CTkLabel(
            parent,
            text=text.upper(),
            font=(S.FONT_FAMILY, 10),
            text_color=S.TEXT_SECONDARY,
        ).pack(anchor="w", padx=24, pady=(0, 2))

    # ------------------------------------------------------------------ #
    # Hotkey capture                                                      #
    # ------------------------------------------------------------------ #

    def _start_hotkey_capture(self):
        """Open a modal dialog that captures the next key combination."""
        self._hotkey_manager.pause()

        dialog = ctk.CTkToplevel(self._window)
        dialog.title("")
        dialog.geometry("320x150")
        dialog.resizable(False, False)
        dialog.configure(fg_color=S.BG_SECONDARY)
        dialog.wm_attributes("-topmost", True)
        dialog.grab_set()  # modal

        ctk.CTkLabel(
            dialog,
            text="Нажмите комбинацию клавиш",
            font=(S.FONT_FAMILY, S.FONT_SIZE_NORMAL, "bold"),
            text_color=S.TEXT_PRIMARY,
        ).pack(pady=(20, 6))

        hint = ctk.CTkLabel(
            dialog,
            text="Ожидание...",
            font=(S.FONT_FAMILY, S.FONT_SIZE_SMALL),
            text_color=S.ACCENT_BLUE,
        )
        hint.pack()

        btn_row = ctk.CTkFrame(dialog, fg_color="transparent")
        btn_row.pack(fill="x", padx=16, pady=(14, 0))

        _MOD_ORDER = ["ctrl", "shift", "alt", "win"]
        _TK_TO_KEY = {
            "control_l": "ctrl", "control_r": "ctrl",
            "shift_l": "shift", "shift_r": "shift",
            "alt_l": "alt", "alt_r": "alt",
            "super_l": "win", "super_r": "win",
        }

        pressed_keys: set[str] = set()
        captured: list[str] = []

        def _ordered(keys: set) -> list[str]:
            mods = [k for k in _MOD_ORDER if k in keys]
            rest = sorted(k for k in keys if k not in _MOD_ORDER)
            return mods + rest

        def on_press(event: tk.Event):
            name = _TK_TO_KEY.get(event.keysym.lower(), event.keysym.lower())
            pressed_keys.add(name)
            captured.clear()
            captured.extend(_ordered(pressed_keys))
            hint.configure(text="+".join(captured))
            ok_btn.configure(state="normal")

        def on_release(event: tk.Event):
            name = _TK_TO_KEY.get(event.keysym.lower(), event.keysym.lower())
            pressed_keys.discard(name)
            # captured keeps the last captured combo — hint stays as-is

        def on_ok():
            if captured:
                dialog.grab_release()
                dialog.destroy()
                self._apply_hotkey("+".join(captured))

        def on_cancel():
            dialog.grab_release()
            dialog.destroy()
            self._hotkey_manager.resume()

        ctk.CTkButton(
            btn_row,
            text="Отмена",
            width=120,
            height=30,
            font=(S.FONT_FAMILY, S.FONT_SIZE_SMALL),
            fg_color=S.BG_TERTIARY,
            hover_color=S.ACCENT_RED,
            corner_radius=8,
            command=on_cancel,
        ).pack(side="left", expand=True, padx=(0, 6))

        ok_btn = ctk.CTkButton(
            btn_row,
            text="ОК",
            width=120,
            height=30,
            font=(S.FONT_FAMILY, S.FONT_SIZE_SMALL),
            fg_color=S.BG_TERTIARY,
            hover_color=S.ACCENT_BLUE,
            corner_radius=8,
            state="disabled",
            command=on_ok,
        )
        ok_btn.pack(side="left", expand=True, padx=(6, 0))

        dialog.bind("<KeyPress>", on_press)
        dialog.bind("<KeyRelease>", on_release)
        dialog.protocol("WM_DELETE_WINDOW", on_cancel)
        dialog.update()
        dialog.after(50, dialog.focus_force)

    def _apply_hotkey(self, hotkey: str):
        self._hotkey_var.set(hotkey)
        self._hotkey_manager.rebind(hotkey)  # also re-registers (covers the pause)

    # ------------------------------------------------------------------ #
    # Model / microphone selection                                        #
    # ------------------------------------------------------------------ #

    def _on_model_select(self, value: str):
        self._config.set("model", value)
        if self._on_model_change:
            self._on_model_change(value)

    def _on_mic_select(self, name: str):
        if name == "По умолчанию":
            self._config.set("microphone_index", None)
        else:
            devices = sd.query_devices()
            for i, dev in enumerate(devices):
                if dev["max_input_channels"] > 0 and dev["name"] == name:
                    self._config.set("microphone_index", i)
                    break

    @staticmethod
    def _get_mic_names() -> list[str]:
        try:
            return [
                d["name"]
                for d in sd.query_devices()
                if d["max_input_channels"] > 0
            ]
        except Exception:
            return []

    def _on_close(self):
        if self._window:
            self._window.destroy()
            self._window = None
