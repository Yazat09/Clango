"""Windows system tray integration with transparent emerald mic icon and live recording dot."""

from __future__ import annotations

import threading
from typing import Callable, Optional

from PIL import Image, ImageDraw

from theme import ACCENT, DANGER, get_icon_png_path

try:
    import pystray
except Exception:  # pragma: no cover
    pystray = None


def _build_tray_icon(recording: bool = False) -> Image.Image:
    """Load assets/clango.png and optionally draw a subtle recording dot badge."""
    size = 64
    png_path = get_icon_png_path()
    if png_path.exists():
        img = Image.open(png_path).convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
    else:
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([20, 8, 44, 40], radius=12, fill=ACCENT)
        d.arc([12, 20, 52, 48], start=0, end=180, fill=ACCENT, width=5)
        d.line([32, 48, 32, 58], fill=ACCENT, width=5)
        d.line([20, 58, 44, 58], fill=ACCENT, width=5)

    if recording:
        d = ImageDraw.Draw(img)
        d.ellipse([40, 4, 62, 26], fill="#0E1012")
        d.ellipse([43, 7, 59, 23], fill=DANGER)
    return img


class SystemTray:
    """Runs pystray in a background thread with Open Clango, Start/Stop Dictation, Paste Again, and Quit."""

    def __init__(
        self,
        *,
        on_open: Callable[[], None],
        on_toggle_dictation: Callable[[], None],
        on_paste_again: Callable[[], None],
        on_quit: Callable[[], None],
    ) -> None:
        self._on_open = on_open
        self._on_toggle = on_toggle_dictation
        self._on_paste = on_paste_again
        self._on_quit = on_quit
        self._icon: Optional[object] = None
        self._recording = False

    def start(self) -> None:
        if pystray is None or self._icon is not None:
            return
        menu = pystray.Menu(
            pystray.MenuItem("Open Clango", lambda _icon, _item: self._on_open(), default=True),
            pystray.MenuItem(
                lambda _item: "Stop Dictation" if self._recording else "Start/Stop Dictation",
                lambda _icon, _item: self._on_toggle(),
            ),
            pystray.MenuItem("Paste Again", lambda _icon, _item: self._on_paste()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", lambda _icon, _item: self._on_quit()),
        )
        self._icon = pystray.Icon("Clango", _build_tray_icon(False), "Clango — Ready to dictate", menu)
        threading.Thread(target=self._icon.run, daemon=True).start()

    def set_recording(self, recording: bool) -> None:
        self._recording = recording
        if self._icon is not None:
            try:
                self._icon.icon = _build_tray_icon(recording)
                self._icon.title = "Clango — Listening..." if recording else "Clango — Ready to dictate"
                self._icon.update_menu()
            except Exception:
                pass

    def notify(self, title: str, message: str) -> None:
        if self._icon is not None:
            try:
                self._icon.notify(message, title)
            except Exception:
                pass

    def stop(self) -> None:
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:
                pass
            self._icon = None
