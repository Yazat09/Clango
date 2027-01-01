"""True 32-bit per-pixel alpha (UpdateLayeredWindow) 4x-supersampled Neumorphic floating pill.

Features:
- Razor-sharp anti-aliased circular pill edges (ZERO CreateRoundRectRgn stair-stepping!)
- Solid-color Neumorphic styling synced to Clango's theme
- Non-focusable (WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST)
- Click-and-drag with smooth 6-zone magnetic snap:
  top-left | top-center | top-right | bottom-left | bottom-center | bottom-right
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import queue
import sys
import threading
import time
import tkinter as tk
from typing import Callable, Optional

from PIL import Image, ImageDraw, ImageFont

from theme import get_icon_png_path, get_pil_font_path

IS_WINDOWS = sys.platform == "win32"

VALID_POSITIONS = (
    "top-left",
    "top-center",
    "top-right",
    "bottom-left",
    "bottom-center",
    "bottom-right",
)

# (solid_bg, outer_border, accent, text_fg, grip_fg)
THEME_PALETTES: dict[str, tuple[str, str, str, str, str]] = {
    "cloud": ("#E8ECF3", "#C7CFD9", "#6D4AFF", "#1C2130", "#8B95A7"),
    "obsidian": ("#1D212A", "#313847", "#7C4DFF", "#EEF2F7", "#677286"),
    "emerald": ("#141D1B", "#263B35", "#10B981", "#EDF7F4", "#64817A"),
    "ocean": ("#131B24", "#24364B", "#0EA5E9", "#ECF5FC", "#627A94"),
    "violet": ("#191624", "#322B4A", "#8B5CF6", "#F2EEFC", "#766C94"),
    "amber": ("#1E1913", "#3D3222", "#F59E0B", "#FAF3E8", "#8B7961"),
    "rose": ("#1F151A", "#402833", "#F43F5E", "#FCEEF2", "#8C6978"),
    "mono": ("#1C1E22", "#343942", "#E2E8F0", "#F5F7FA", "#747D8C"),
    "frost": ("#E8ECF3", "#C7CFD9", "#6D4AFF", "#1C2130", "#8B95A7"),
    "light": ("#E8ECF3", "#C7CFD9", "#059669", "#1C2130", "#8B95A7"),
    "custom": ("#E8ECF3", "#C7CFD9", "#6D4AFF", "#1C2130", "#8B95A7"),
}


def _hex_rgba(hx: str, alpha: int = 255) -> tuple[int, int, int, int]:
    h = hx.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


def _snap_coords(pos: str, sw: int, sh: int, w: int, h: int, margin_x: int = 22, margin_top: int = 20, margin_bot: int = 58) -> tuple[int, int]:
    p = pos if pos in VALID_POSITIONS else "bottom-center"
    if p.endswith("left"):
        x = margin_x
    elif p.endswith("right"):
        x = max(margin_x, sw - w - margin_x)
    else:
        x = (sw - w) // 2
    y = margin_top if p.startswith("top") else max(margin_top, sh - h - margin_bot)
    return int(x), int(y)


def _nearest_snap_zone(cx: float, cy: float, sw: int, sh: int) -> str:
    row = "top" if cy < sh * 0.5 else "bottom"
    if cx < sw * 0.33:
        col = "left"
    elif cx > sw * 0.67:
        col = "right"
    else:
        col = "center"
    return f"{row}-{col}"


# --- Win32 32-bit premultiplied BGRA UpdateLayeredWindow helpers ---
if IS_WINDOWS:
    _user32 = ctypes.windll.user32
    _gdi32 = ctypes.windll.gdi32

    class _BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wt.DWORD),
            ("biWidth", wt.LONG),
            ("biHeight", wt.LONG),
            ("biPlanes", wt.WORD),
            ("biBitCount", wt.WORD),
            ("biCompression", wt.DWORD),
            ("biSizeImage", wt.DWORD),
            ("biXPelsPerMeter", wt.LONG),
            ("biYPelsPerMeter", wt.LONG),
            ("biClrUsed", wt.DWORD),
            ("biClrImportant", wt.DWORD),
        ]

    class _BITMAPINFO(ctypes.Structure):
        _fields_ = [("bmiHeader", _BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]

    class _BLENDFUNCTION(ctypes.Structure):
        _fields_ = [
            ("BlendOp", ctypes.c_ubyte),
            ("BlendFlags", ctypes.c_ubyte),
            ("SourceConstantAlpha", ctypes.c_ubyte),
            ("AlphaFormat", ctypes.c_ubyte),
        ]

    class _POINT(ctypes.Structure):
        _fields_ = [("x", wt.LONG), ("y", wt.LONG)]

    class _SIZE(ctypes.Structure):
        _fields_ = [("cx", wt.LONG), ("cy", wt.LONG)]

    _user32.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
    _user32.GetWindowLongW.restype = wt.LONG
    _user32.SetWindowLongW.argtypes = [wt.HWND, ctypes.c_int, wt.LONG]
    _user32.SetWindowLongW.restype = wt.LONG
    _user32.GetDC.argtypes = [wt.HWND]
    _user32.GetDC.restype = wt.HDC
    _user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
    _user32.UpdateLayeredWindow.argtypes = [
        wt.HWND, wt.HDC, ctypes.POINTER(_POINT), ctypes.POINTER(_SIZE),
        wt.HDC, ctypes.POINTER(_POINT), wt.COLORREF, ctypes.POINTER(_BLENDFUNCTION), wt.DWORD,
    ]
    _user32.UpdateLayeredWindow.restype = wt.BOOL
    _gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
    _gdi32.CreateCompatibleDC.restype = wt.HDC
    _gdi32.DeleteDC.argtypes = [wt.HDC]
    _gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
    _gdi32.SelectObject.restype = wt.HGDIOBJ
    _gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
    _gdi32.CreateDIBSection.argtypes = [
        wt.HDC, ctypes.POINTER(_BITMAPINFO), wt.UINT,
        ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD,
    ]
    _gdi32.CreateDIBSection.restype = wt.HBITMAP


def _push_layered_rgba(tk_win: tk.Tk, rgba_img: Image.Image, x: int, y: int) -> None:
    """Blit a true per-pixel anti-aliased RGBA Pillow image via Win32 UpdateLayeredWindow."""
    if not IS_WINDOWS:
        return
    try:
        tk_win.update_idletasks()
        hwnd = _user32.GetParent(tk_win.winfo_id()) or tk_win.winfo_id()
        GWL_EXSTYLE = -20
        WS_EX_LAYERED = 0x00080000
        WS_EX_NOACTIVATE = 0x08000000
        WS_EX_TOOLWINDOW = 0x00000080
        WS_EX_TOPMOST = 0x00000008
        style = _user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        _user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST)

        w, h = rgba_img.size
        # Convert RGBA -> premultiplied BGRA bytes
        raw = rgba_img.convert("RGBA").tobytes("raw", "BGRA")
        ba = bytearray(raw)
        for i in range(0, len(ba), 4):
            a = ba[i + 3]
            if a == 255:
                continue
            if a == 0:
                ba[i] = ba[i + 1] = ba[i + 2] = 0
            else:
                ba[i] = (ba[i] * a) // 255
                ba[i + 1] = (ba[i + 1] * a) // 255
                ba[i + 2] = (ba[i + 2] * a) // 255

        bmi = _BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = w
        bmi.bmiHeader.biHeight = -h  # top-down DIB
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0  # BI_RGB

        screen_dc = _user32.GetDC(None)
        mem_dc = _gdi32.CreateCompatibleDC(screen_dc)
        bits = ctypes.c_void_p()
        hbmp = _gdi32.CreateDIBSection(screen_dc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
        if not hbmp or not bits.value:
            _gdi32.DeleteDC(mem_dc)
            _user32.ReleaseDC(None, screen_dc)
            return

        ctypes.memmove(bits.value, bytes(ba), len(ba))
        old = _gdi32.SelectObject(mem_dc, hbmp)

        pt_dst = _POINT(int(x), int(y))
        sz = _SIZE(int(w), int(h))
        pt_src = _POINT(0, 0)
        blend = _BLENDFUNCTION(0, 0, 255, 1)  # AC_SRC_OVER, AC_SRC_ALPHA
        _user32.UpdateLayeredWindow(hwnd, screen_dc, ctypes.byref(pt_dst), ctypes.byref(sz), mem_dc, ctypes.byref(pt_src), 0, ctypes.byref(blend), 2)

        _gdi32.SelectObject(mem_dc, old)
        _gdi32.DeleteObject(hbmp)
        _gdi32.DeleteDC(mem_dc)
        _user32.ReleaseDC(None, screen_dc)
    except Exception:
        pass


class FloatingStatusBar:
    """Ultra-crisp 4x-supersampled solid Neumorphic capsule pill with 6-zone magnetic snap."""

    def __init__(self) -> None:
        self._queue: queue.Queue = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self._started = False
        self._stop = False
        self._shortcut_label = "Ctrl+Shift+Space"
        self._theme = "cloud"
        self._position = "bottom-center"
        self._on_position_change: Optional[Callable[[str], None]] = None
        self._on_click_open: Optional[Callable[[], None]] = None

    def start(
        self,
        shortcut_label: str = "Ctrl+Shift+Space",
        theme: str = "cloud",
        position: str = "bottom-center",
        on_position_change: Optional[Callable[[str], None]] = None,
        on_click_open: Optional[Callable[[], None]] = None,
    ) -> None:
        self._shortcut_label = shortcut_label or "Ctrl+Shift+Space"
        self._theme = theme if theme in THEME_PALETTES else "cloud"
        self._position = position if position in VALID_POSITIONS else "bottom-center"
        self._on_position_change = on_position_change
        self._on_click_open = on_click_open
        if self._started:
            self.set_shortcut_label(self._shortcut_label)
            return
        self._started = True
        self._stop = False
        self._thread = threading.Thread(target=self._run, args=(self._shortcut_label,), daemon=True)
        self._thread.start()

    def set_theme(self, theme: str) -> None:
        self._theme = theme if theme in THEME_PALETTES else "cloud"
        self.update(visible=True, state="ready", text=f"Ready · {self._shortcut_label}")

    def set_position(self, position: str) -> None:
        if position in VALID_POSITIONS:
            self._position = position
            self._queue.put(("reposition", True, "ready", "", 0.0, 0.0))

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
        root.geometry("260x58+400+600")
        root.configure(bg="#000000")

        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()

        # Transparent canvas placeholder — Win32 UpdateLayeredWindow draws the real 32-bit anti-aliased pill
        drag_state = {"dragging": False, "moved": False, "sx": 0, "sy": 0, "wx": 0, "wy": 0, "cur_w": 260, "cur_h": 58}
        last_img: dict[str, Optional[Image.Image]] = {"rgba": None}
        cur_xy = {"x": (sw - 260) // 2, "y": sh - 116}

        fp = get_pil_font_path(mono=False, bold=True)
        try:
            pil_font = ImageFont.truetype(fp, size=50) if fp else ImageFont.load_default()  # 4x supersample!
        except Exception:
            pil_font = ImageFont.load_default()

        mini_icon = None
        png_path = get_icon_png_path()
        if png_path.exists():
            try:
                mini_icon = Image.open(png_path).convert("RGBA").resize((92, 92), Image.Resampling.LANCZOS)
            except Exception:
                mini_icon = None

        clear_at = 0.0
        current_state = "ready"
        last_text = f"Ready · {initial_shortcut}"
        last_level = 0.0

        def _apply_pos(x: int, y: int) -> None:
            cur_xy["x"], cur_xy["y"] = int(x), int(y)
            w, h = drag_state["cur_w"], drag_state["cur_h"]
            root.geometry(f"{w}x{h}+{int(x)}+{int(y)}")
            if last_img["rgba"] is not None:
                _push_layered_rgba(root, last_img["rgba"], int(x), int(y))

        def _on_press(e: tk.Event) -> None:
            drag_state["dragging"] = True
            drag_state["moved"] = False
            drag_state["sx"] = e.x_root
            drag_state["sy"] = e.y_root
            drag_state["wx"] = cur_xy["x"]
            drag_state["wy"] = cur_xy["y"]

        def _on_motion(e: tk.Event) -> None:
            if not drag_state["dragging"]:
                return
            dx = e.x_root - drag_state["sx"]
            dy = e.y_root - drag_state["sy"]
            if abs(dx) > 4 or abs(dy) > 4:
                drag_state["moved"] = True
            nx = max(6, min(sw - drag_state["cur_w"] - 6, drag_state["wx"] + dx))
            ny = max(6, min(sh - drag_state["cur_h"] - 6, drag_state["wy"] + dy))
            _apply_pos(nx, ny)

        def _on_release(_e: tk.Event) -> None:
            if not drag_state["dragging"]:
                return
            drag_state["dragging"] = False
            if drag_state["moved"]:
                cx = cur_xy["x"] + drag_state["cur_w"] / 2.0
                cy = cur_xy["y"] + drag_state["cur_h"] / 2.0
                zone = _nearest_snap_zone(cx, cy, sw, sh)
                self._position = zone
                tx, ty = _snap_coords(zone, sw, sh, drag_state["cur_w"], drag_state["cur_h"])
                _apply_pos(tx, ty)
                if self._on_position_change:
                    try:
                        self._on_position_change(zone)
                    except Exception:
                        pass
            else:
                # Single click clears transient error/ok AND opens/restores the existing main Clango window
                self.update(visible=True, state="ready", text=f"Ready · {self._shortcut_label}")
                if self._on_click_open:
                    threading.Thread(target=self._on_click_open, daemon=True).start()

        root.bind("<ButtonPress-1>", _on_press)
        root.bind("<B1-Motion>", _on_motion)
        root.bind("<ButtonRelease-1>", _on_release)

        def _render(state: str, text: str, level: float) -> None:
            nonlocal current_state, last_text, last_level
            current_state = state
            last_text = text or f"Ready · {self._shortcut_label}"
            last_level = level

            bg_hex, border_hex, acc_hex, fg_hex, grip_hex = THEME_PALETTES.get(self._theme, THEME_PALETTES["cloud"])
            dot_hex = {
                "ready": acc_hex,
                "listening": "#EF4444",
                "working": "#0EA5E9",
                "ok": "#10B981",
                "error": "#F59E0B",
            }.get(state, acc_hex)
            ring_hex = dot_hex if state in ("listening", "working", "error") else border_hex

            display = last_text if len(last_text) <= 44 else last_text[:41] + "..."
            show_bars = state == "listening" or level > 0.04

            ss = 4  # 4x supersampling for Photoshop-smooth rounded edges!
            pad_px = 6  # Soft outer shadow padding inside layered bitmap
            pill_h = 44
            w_pad = pad_px * ss
            sp_h = pill_h * ss

            tmp = Image.new("RGBA", (10, 10))
            td = ImageDraw.Draw(tmp)
            tb = td.textbbox((0, 0), display, font=pil_font)
            tw = tb[2] - tb[0]
            th = tb[3] - tb[1]

            grip_w = 48
            icon_w = 112 if mini_icon is not None else 0
            dot_w = 58
            bars_w = 178 if show_bars else 0
            sp_w = max(210 * ss, min(480 * ss, 44 + grip_w + icon_w + dot_w + tw + bars_w + 56))
            full_sw = sp_w + w_pad * 2
            full_sh = sp_h + w_pad * 2
            w = full_sw // ss
            h = full_sh // ss

            canvas = Image.new("RGBA", (full_sw, full_sh), (0, 0, 0, 0))
            draw = ImageDraw.Draw(canvas)

            # Soft subtle ambient outer drop shadow (true alpha, smooth edges)
            x0, y0, x1, y1 = w_pad, w_pad, full_sw - w_pad - 1, full_sh - w_pad - 1
            draw.rounded_rectangle([x0 + 4, y0 + 10, x1 + 4, y1 + 10], radius=sp_h // 2, fill=(0, 0, 0, 42))
            draw.rounded_rectangle([x0 + 2, y0 + 5, x1 + 2, y1 + 5], radius=sp_h // 2, fill=(0, 0, 0, 28))

            # Solid-color crisp Neumorphic capsule (zero blur, zero pixelation!)
            draw.rounded_rectangle([x0, y0, x1, y1], radius=sp_h // 2, fill=_hex_rgba(bg_hex, 255))
            # Outer ring + inner subtle bevel highlight
            draw.rounded_rectangle([x0, y0, x1, y1], radius=sp_h // 2, outline=_hex_rgba(ring_hex, 255), width=6)
            draw.rounded_rectangle([x0 + 6, y0 + 6, x1 - 6, y1 - 6], radius=sp_h // 2 - 6, outline=_hex_rgba("#FFFFFF", 85 if self._theme in ("cloud", "frost", "light", "custom") else 24), width=3)

            # Subtle 2x3 drag-grip dots on far left (signals draggable!)
            gx = x0 + 48
            gy_mid = (y0 + y1) // 2
            for row_off in (-20, 0, 20):
                for col_off in (0, 18):
                    cx = gx + col_off
                    cy = gy_mid + row_off
                    draw.ellipse([cx - 5, cy - 5, cx + 5, cy + 5], fill=_hex_rgba(grip_hex, 190))

            x = gx + 50
            if mini_icon is not None:
                canvas.alpha_composite(mini_icon, (x, gy_mid - 46))
                x += 112

            # Crisp circular status indicator dot
            dcx = x + 16
            draw.ellipse([dcx - 19, gy_mid - 19, dcx + 19, gy_mid + 19], fill=_hex_rgba(dot_hex, 58))
            draw.ellipse([dcx - 12, gy_mid - 12, dcx + 12, gy_mid + 12], fill=_hex_rgba(dot_hex, 255))
            x += 58

            # Razor-sharp label text
            draw.text((x, gy_mid - th // 2 - tb[1]), display, fill=_hex_rgba(fg_hex, 255), font=pil_font)

            # Smooth rounded equalizer bars when listening
            if show_bars:
                bx = x1 - 178
                factors = (0.42, 0.78, 1.0, 0.72, 0.38)
                for i, f in enumerate(factors):
                    bh = max(20, int(min(1.0, max(0.20, level) * f) * 86))
                    by0 = gy_mid - bh // 2
                    by1 = by0 + bh
                    cx = bx + i * 28
                    draw.rounded_rectangle([cx, by0, cx + 14, by1], radius=7, fill=_hex_rgba(dot_hex, 255))

            final = canvas.resize((w, h), Image.Resampling.LANCZOS)
            last_img["rgba"] = final
            drag_state["cur_w"], drag_state["cur_h"] = w, h

            if not drag_state["dragging"]:
                tx, ty = _snap_coords(self._position, sw, sh, w, h)
                cur_xy["x"], cur_xy["y"] = tx, ty
                root.geometry(f"{w}x{h}+{tx}+{ty}")
            _push_layered_rgba(root, final, cur_xy["x"], cur_xy["y"])

        _render("ready", last_text, 0.0)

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
            reposition_only = False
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
                if item[0] == "reposition":
                    reposition_only = True
                else:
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
            elif reposition_only and not drag_state["dragging"]:
                tx, ty = _snap_coords(self._position, sw, sh, drag_state["cur_w"], drag_state["cur_h"])
                _apply_pos(tx, ty)
            elif clear_at > 0 and time.monotonic() >= clear_at and current_state in ("error", "ok"):
                clear_at = 0.0
                _render("ready", f"Ready · {self._shortcut_label}", 0.0)

            root.after(45, _pump)

        root.after(45, _pump)
        root.mainloop()
