"""High-DPI 2x-supersampled Dynamic Island capsule pill for Clango (zero jagged edges, zero ghost bars)."""

from __future__ import annotations

import ctypes
import queue
import sys
import threading
import time
import tkinter as tk
from typing import Optional

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageTk

from theme import get_icon_png_path, get_pil_font_path
from win_integration import make_window_non_focusable

THEME_ACCENTS: dict[str, tuple[str, str, str]] = {
    "frost": ("#7C4DFF", "#A78BFA", "#26184D"),
    "emerald": ("#10B981", "#34D399", "#0E352D"),
    "ocean": ("#0EA5E9", "#38BDF8", "#0D2B42"),
    "violet": ("#8B5CF6", "#A78BFA", "#231742"),
    "amber": ("#F59E0B", "#FBBF24", "#3B2609"),
    "rose": ("#F43F5E", "#FB7185", "#3B1320"),
    "mono": ("#CBD5E1", "#F8FAFC", "#272F38"),
    "light": ("#059669", "#10B981", "#0C322A"),
    "custom": ("#7C4DFF", "#A78BFA", "#26184D"),
}


def _apply_capsule_region(tk_win: tk.Tk, width: int, height: int) -> None:
    if sys.platform != "win32":
        return
    try:
        tk_win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(tk_win.winfo_id()) or tk_win.winfo_id()
        rgn = ctypes.windll.gdi32.CreateRoundRectRgn(0, 0, width + 1, height + 1, height, height)
        ctypes.windll.user32.SetWindowRgn(hwnd, rgn, True)
    except Exception:
        pass


def _hex_rgba(hx: str, alpha: int = 255) -> tuple[int, int, int, int]:
    h = hx.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


class FloatingStatusBar:
    """Ultra-crisp 2x-supersampled Dynamic Island pill docked near bottom-center (WS_EX_NOACTIVATE)."""

    def __init__(self) -> None:
        self._queue: queue.Queue = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self._started = False
        self._stop = False
        self._shortcut_label = "Ctrl+Shift+Space"
        self._theme = "emerald"

    def start(self, shortcut_label: str = "Ctrl+Shift+Space", theme: str = "emerald") -> None:
        self._shortcut_label = shortcut_label or "Ctrl+Shift+Space"
        self._theme = theme or "emerald"
        if self._started:
            self.set_shortcut_label(self._shortcut_label)
            return
        self._started = True
        self._stop = False
        self._thread = threading.Thread(target=self._run, args=(self._shortcut_label,), daemon=True)
        self._thread.start()

    def set_theme(self, theme: str) -> None:
        self._theme = theme if theme in THEME_ACCENTS else "emerald"
        self.update(visible=True, state="ready", text=f"Ready · {self._shortcut_label}")

    def set_shortcut_label(self, shortcut_label: str) -> None:
        self._shortcut_label = shortcut_label or "Ctrl+Shift+Space"
        self.update(visible=True, state="ready", text=f"Ready · {self._shortcut_label}")

    def update(
        self,
        *,
        visible: bool = True,
        state: str = "ready",
        text: str = "",
        level: float = 0.0,
        auto_clear_sec: float = 0.0,
    ) -> None:
        if state == "error" and auto_clear_sec <= 0:
            auto_clear_sec = 3.5
        elif state == "ok" and auto_clear_sec <= 0:
            auto_clear_sec = 2.0
        self._queue.put(("update", visible, state, text, float(level), float(auto_clear_sec)))

    def stop(self) -> None:
        self._stop = True
        self._queue.put(("quit", False, "ready", "", 0.0, 0.0))

    def _run(self, initial_shortcut: str) -> None:
        root = tk.Tk()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        try:
            root.attributes("-alpha", 0.96)
        except Exception:
            pass
        root.configure(bg="#090E13")

        label_host = tk.Label(root, bg="#090E13", bd=0, highlightthickness=0)
        label_host.pack()

        label_host.bind(
            "<Button-1>",
            lambda _e: self.update(visible=True, state="ready", text=f"Ready · {self._shortcut_label}"),
        )

        # Load TTF font at 2x scale for razor-sharp text
        fp = get_pil_font_path(mono=False, bold=True)
        try:
            pil_font = ImageFont.truetype(fp, size=26) if fp else ImageFont.load_default()
        except Exception:
            pil_font = ImageFont.load_default()

        mini_icon = None
        png_path = get_icon_png_path()
        if png_path.exists():
            try:
                mini_icon = Image.open(png_path).convert("RGBA").resize((48, 48), Image.Resampling.LANCZOS)
            except Exception:
                mini_icon = None

        clear_at = 0.0
        current_state = "ready"
        last_geom = (0, 0)
        photo_ref = None

        def _render(state: str, text: str, level: float) -> None:
            nonlocal current_state, last_geom, photo_ref
            current_state = state

            t_acc, t_bright, t_rim = THEME_ACCENTS.get(self._theme, THEME_ACCENTS["emerald"])
            palettes = {
                "ready": ("#0A1116", "#16262E", t_acc, t_bright, "#F2F7FA"),
                "listening": ("#170D11", "#2B141A", "#EF4444", "#FCA5A5", "#FFFFFF"),
                "working": ("#0A1520", "#13293E", "#38BDF8", "#7DD3FC", "#F0F9FF"),
                "ok": ("#0A1815", "#13352D", t_acc, t_bright, "#ECFDF5"),
                "error": ("#1A1309", "#332410", "#F59E0B", "#FCD34D", "#FEF3C7"),
            }
            fill_top, fill_bot, dot_hex, hi_hex, fg_hex = palettes.get(state, palettes["ready"])
            rim_hex = t_rim if state in ("ready", "ok") else dot_hex

            display = text or f"Ready · {self._shortcut_label}"
            if len(display) > 46:
                display = display[:43] + "..."

            show_bars = state == "listening" or level > 0.04
            # Measure exact text bbox at 2x
            tmp = Image.new("RGBA", (10, 10))
            td = ImageDraw.Draw(tmp)
            tb = td.textbbox((0, 0), display, font=pil_font)
            tw = tb[2] - tb[0]
            th = tb[3] - tb[1]

            ss = 2
            h = 44
            sh_px = h * ss
            icon_w = 62 if mini_icon else 0
            bars_w = 92 if show_bars else 0
            sw_px = max(210 * ss, min(480 * ss, 34 + icon_w + 38 + tw + bars_w + 38))
            w = sw_px // ss

            img = Image.new("RGBA", (sw_px, sh_px), _hex_rgba(fill_top))
            draw = ImageDraw.Draw(img)

            # Vertical subtle obsidian glass sheen gradient
            for y in range(sh_px):
                t = y / float(max(1, sh_px - 1))
                c0, c1 = _hex_rgba(fill_top), _hex_rgba(fill_bot)
                col = (
                    int(c0[0] + (c1[0] - c0[0]) * t),
                    int(c0[1] + (c1[1] - c0[1]) * t),
                    int(c0[2] + (c1[2] - c0[2]) * t),
                    255,
                )
                draw.line([(0, y), (sw_px, y)], fill=col)

            # Crisp pill outer rim + subtle luminous top specular reflection
            draw.rounded_rectangle([2, 2, sw_px - 3, sh_px - 3], radius=sh_px // 2, outline=_hex_rgba(rim_hex, 235), width=4)
            draw.rounded_rectangle([6, 6, sw_px - 7, sh_px - 7], radius=sh_px // 2 - 4, outline=_hex_rgba("#FFFFFF", 26), width=2)
            # Soft ambient specular sheen across top half
            sheen = Image.new("RGBA", (sw_px, sh_px), (0, 0, 0, 0))
            sd = ImageDraw.Draw(sheen)
            sd.rounded_rectangle([22, 6, sw_px - 22, sh_px // 2 - 2], radius=sh_px // 4, fill=(255, 255, 255, 20))
            img = Image.alpha_composite(img, sheen)

            # Soft glowing orb halo
            draw = ImageDraw.Draw(img)
            x = 26
            if mini_icon is not None:
                img.alpha_composite(mini_icon, (x, (sh_px - 48) // 2))
                x += 62

            orb_cx = x + 12
            orb_cy = sh_px // 2
            halo = Image.new("RGBA", (sw_px, sh_px), (0, 0, 0, 0))
            hd = ImageDraw.Draw(halo)
            hd.ellipse([orb_cx - 14, orb_cy - 14, orb_cx + 14, orb_cy + 14], fill=_hex_rgba(dot_hex, 130))
            halo = halo.filter(ImageFilter.GaussianBlur(radius=6))
            img = Image.alpha_composite(img, halo)
            draw = ImageDraw.Draw(img)
            draw.ellipse([orb_cx - 7, orb_cy - 7, orb_cx + 7, orb_cy + 7], fill=_hex_rgba(hi_hex, 255))
            x += 38

            # Razor-sharp text vertically centered
            draw.text((x, (sh_px - th) // 2 - tb[1]), display, fill=_hex_rgba(fg_hex, 255), font=pil_font)

            # Smooth rounded pill equalizer bars when active
            if show_bars:
                bx = sw_px - 96
                factors = (0.42, 0.78, 1.0, 0.72, 0.38)
                for i, f in enumerate(factors):
                    bh = max(10, int(min(1.0, max(0.18, level) * f) * 44))
                    by0 = (sh_px - bh) // 2
                    by1 = by0 + bh
                    cx = bx + i * 15
                    draw.rounded_rectangle(
                        [cx, by0, cx + 7, by1],
                        radius=4,
                        fill=_hex_rgba(hi_hex if i == 2 else dot_hex, 255),
                    )

            final = img.resize((w, h), Image.Resampling.LANCZOS).convert("RGB")
            photo_ref = ImageTk.PhotoImage(final, master=root)
            label_host.configure(image=photo_ref, width=w, height=h)

            if (w, h) != last_geom:
                last_geom = (w, h)
                sw = root.winfo_screenwidth()
                sh = root.winfo_screenheight()
                root.geometry(f"{w}x{h}+{(sw - w) // 2}+{sh - h - 54}")
                _apply_capsule_region(root, w, h)
            if sys.platform == "win32":
                make_window_non_focusable(root)

        _render("ready", f"Ready · {initial_shortcut}", 0.0)

        def _pump() -> None:
            nonlocal clear_at
            if self._stop:
                try:
                    root.withdraw()
                    root.quit()
                    root.destroy()
                except Exception:
                    pass
                return

            last_update = None
            while True:
                try:
                    item = self._queue.get_nowait()
                except queue.Empty:
                    break
                if item[0] == "quit":
                    try:
                        root.withdraw()
                        root.quit()
                        root.destroy()
                    except Exception:
                        pass
                    return
                last_update = item

            if last_update is not None:
                _, visible, state, text, level, auto_clear_sec = last_update
                if not visible:
                    root.withdraw()
                    clear_at = 0.0
                else:
                    if not root.winfo_viewable():
                        root.deiconify()
                    _render(state, text, level)
                    clear_at = (time.monotonic() + auto_clear_sec) if auto_clear_sec > 0 else 0.0
            elif clear_at > 0 and time.monotonic() >= clear_at and current_state in ("error", "ok"):
                clear_at = 0.0
                _render("ready", f"Ready · {self._shortcut_label}", 0.0)

            root.after(45, _pump)

        root.after(45, _pump)
        root.mainloop()
