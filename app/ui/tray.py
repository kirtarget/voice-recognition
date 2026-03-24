import threading

import pystray
from PIL import Image, ImageDraw


def _make_icon() -> Image.Image:
    """Draw a minimal microphone icon for the system tray."""
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    bg_color = (28, 28, 30, 220)      # #1C1C1E
    accent = (0, 122, 255, 255)       # #007AFF

    # Background circle
    draw.ellipse([2, 2, size - 2, size - 2], fill=bg_color)

    # Microphone body (rounded rectangle)
    mx, my = size // 2, size // 2
    bw, bh = 14, 20
    draw.rounded_rectangle(
        [mx - bw // 2, my - bh // 2 - 4, mx + bw // 2, my + bh // 2 - 4],
        radius=7,
        fill=accent,
    )

    # Stand arc
    arc_r = 13
    draw.arc(
        [mx - arc_r, my - 2, mx + arc_r, my + arc_r + 6],
        start=0,
        end=180,
        fill=accent,
        width=3,
    )

    # Vertical line
    draw.line([mx, my + arc_r + 4, mx, my + arc_r + 10], fill=accent, width=3)

    # Base line
    draw.line([mx - 7, my + arc_r + 10, mx + 7, my + arc_r + 10], fill=accent, width=3)

    return img


class TrayIcon:
    def __init__(self, on_settings: callable, on_quit: callable):
        self._on_settings = on_settings
        self._on_quit = on_quit
        self._icon: pystray.Icon | None = None
        self._thread: threading.Thread | None = None

    def start(self):
        menu = pystray.Menu(
            pystray.MenuItem("Настройки", self._handle_settings),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Выход", self._handle_quit),
        )
        self._icon = pystray.Icon(
            name="voice_recognition",
            icon=_make_icon(),
            title="Диктовка",
            menu=menu,
        )
        self._thread = threading.Thread(target=self._icon.run, daemon=True)
        self._thread.start()

    def stop(self):
        if self._icon:
            self._icon.stop()

    def _handle_settings(self, icon, item):
        self._on_settings()

    def _handle_quit(self, icon, item):
        self._on_quit()
