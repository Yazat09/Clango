"""Advanced Glass UI theme, native Windows Acrylic/Mica backdrop, typography, and PyInstaller-safe resource loader."""

from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path
from typing import Tuple

# Frosted Dark Glass Palette (obsidian glass + crisp emerald accents)
BG_PRIMARY = "#0B0E11"        # Deep obsidian glass canvas
BG_SECONDARY = "#11161A"      # Frosted header / sidebar pane
BG_CARD = "#161D23"           # Elevated glass card surface
BG_CARD_ALT = "#1E272F"       # Active / hovered glass surface
BG_INPUT = "#0E1317"          # Recessed glass input field
BG_KEYCAP = "#1B242B"         # Bevelled glass keycap

BORDER_SUBTLE = "#26313A"     # Hairline frosted border
BORDER_STRONG = "#354450"     # Crisp outer glass edge
BORDER_EMERALD = "#10906A"    # Emerald-tinted glass edge

# Specular glass bezel highlights (top light catch vs bottom shadow edge)
GLASS_EDGE_TOP = "#3A4B58"
GLASS_EDGE_EMERALD_TOP = "#29D39A"
GLASS_EDGE_BOTTOM = "#0F1419"
GLASS_TINT_EMERALD = "#0A3029"
GLASS_TINT_EMERALD_HOVER = "#0F4138"

TEXT_PRIMARY = "#F3F6F8"
TEXT_SECONDARY = "#94A0AA"
TEXT_MUTED = "#65717B"
TEXT_ON_ACCENT = "#042119"

ACCENT = "#10B981"
ACCENT_HOVER = "#14CC90"
ACCENT_DEEP = "#063D34"
ACCENT_DEEP_HOVER = "#095044"

DANGER = "#EF4444"
DANGER_DEEP = "#3A1719"
WARNING = "#F59E0B"
WARNING_DEEP = "#36270E"
INFO = "#38BDF8"
INFO_DEEP = "#0C2A39"

# Solid chart palette matching Clango's glass emerald aesthetic
CHART_PALETTE = [
    "#10B981",
    "#064E43",
    "#38BDF8",
    "#94A0AA",
    "#F59E0B",
    "#14B8A6",
    "#65717B",
    "#EF4444",
]


def get_base_dir() -> Path:
    """Return the runtime base directory, safe for both source runs and PyInstaller --onefile."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return Path(__file__).resolve().parent.parent


def get_resource_path(*parts: str) -> Path:
    """Resolve a bundled resource path inside _MEIPASS or the repository root."""
    return get_base_dir().joinpath(*parts)


def get_appdata_dir() -> Path:
    """Return %APPDATA%\\Clango on Windows (or ~/.config/clango elsewhere)."""
    if sys.platform == "win32":
        root = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        path = Path(root) / "Clango"
    else:
        path = Path.home() / ".config" / "clango"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_exports_dir() -> Path:
    """Return %APPDATA%\\Clango\\exports directory for rendered PNG visuals."""
    path = get_appdata_dir() / "exports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_icon_ico_path() -> Path:
    return get_resource_path("assets", "clango.ico")


def get_icon_png_path() -> Path:
    return get_resource_path("assets", "clango.png")


_LOADED_FONTS = False
UI_FONT_FAMILY = "Segoe UI"
MONO_FONT_FAMILY = "Consolas"


def load_bundled_fonts() -> Tuple[str, str]:
    """Load any bundled TTF/OTF fonts from Resources/ using Windows FR_PRIVATE."""
    global _LOADED_FONTS, UI_FONT_FAMILY, MONO_FONT_FAMILY
    if _LOADED_FONTS:
        return UI_FONT_FAMILY, MONO_FONT_FAMILY
    _LOADED_FONTS = True

    res_dir = get_resource_path("Resources")
    if sys.platform == "win32" and res_dir.exists():
        FR_PRIVATE = 0x10
        gdi32 = ctypes.windll.gdi32
        loaded_names = []
        for ext in ("*.ttf", "*.otf"):
            for font_file in res_dir.rglob(ext):
                try:
                    added = gdi32.AddFontResourceExW(str(font_file), FR_PRIVATE, 0)
                    if added > 0:
                        loaded_names.append(font_file.stem.lower())
                except Exception:
                    pass
        if any("inter" in n for n in loaded_names):
            UI_FONT_FAMILY = "Inter"
        if any("jetbrains" in n for n in loaded_names):
            MONO_FONT_FAMILY = "JetBrains Mono"
        elif any("cascadia" in n for n in loaded_names):
            MONO_FONT_FAMILY = "Cascadia Mono"

    return UI_FONT_FAMILY, MONO_FONT_FAMILY


def get_pil_font_path(mono: bool = False, bold: bool = False) -> str | None:
    """Find a crisp TTF font path for Pillow rendering (bundled first, then Windows Fonts)."""
    res_dir = get_resource_path("Resources")
    candidates: list[Path] = []
    if res_dir.exists():
        if mono:
            if bold:
                candidates += list(res_dir.rglob("*Mono*Bold*.ttf"))
            candidates += list(res_dir.rglob("*Mono*.ttf"))
        else:
            if bold:
                candidates += list(res_dir.rglob("*Inter*Bold*.ttf"))
                candidates += list(res_dir.rglob("*Segoe*Bold*.ttf"))
            candidates += list(res_dir.rglob("*Inter*Regular*.ttf"))
            candidates += list(res_dir.rglob("*.ttf"))

    win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    if win_fonts.exists():
        if mono:
            if bold:
                candidates += [win_fonts / "consolab.ttf", win_fonts / "CascadiaMono.ttf"]
            candidates += [win_fonts / "consola.ttf", win_fonts / "lucon.ttf"]
        else:
            if bold:
                candidates += [win_fonts / "segoeuib.ttf", win_fonts / "arialbd.ttf"]
            candidates += [win_fonts / "segoeui.ttf", win_fonts / "arial.ttf"]

    for p in candidates:
        if p.exists():
            return str(p)
    return None


def font(size: int = 10, weight: str = "normal", mono: bool = False) -> Tuple[str, int, str]:
    """Return a Tkinter font tuple using loaded bundled fonts or crisp fallbacks."""
    family = MONO_FONT_FAMILY if mono else UI_FONT_FAMILY
    return (family, size, weight)


class _ACCENT_POLICY(ctypes.Structure):
    _fields_ = [
        ("AccentState", ctypes.c_int),
        ("AccentFlags", ctypes.c_int),
        ("GradientColor", ctypes.c_uint32),
        ("AnimationId", ctypes.c_int),
    ]


class _WINDOWCOMPOSITIONATTRIBDATA(ctypes.Structure):
    _fields_ = [
        ("Attribute", ctypes.c_int),
        ("Data", ctypes.POINTER(_ACCENT_POLICY)),
        ("SizeOfData", ctypes.c_size_t),
    ]


def _get_hwnd(window) -> int:
    window.update_idletasks()
    hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
    if not hwnd:
        hwnd = window.winfo_id()
    return int(hwnd or 0)


def apply_acrylic_backdrop(window, *, enabled: bool = True, tint_hex: str = "0B0E11", tint_alpha: int = 0xCC) -> None:
    """Enable native Windows 10/11 Acrylic / Mica frosted glass backdrop via DWM & User32."""
    if sys.platform != "win32":
        return
    try:
        hwnd = _get_hwnd(window)
        if not hwnd:
            return
        dwmapi = ctypes.windll.dwmapi

        # Dark mode titlebar + caption + rounded corners on Windows 11
        DWMWA_USE_IMMERSIVE_DARK_MODE = 20
        DWMWA_WINDOW_CORNER_PREFERENCE = 33
        DWMWA_BORDER_COLOR = 34
        DWMWA_CAPTION_COLOR = 35
        DWMWA_TEXT_COLOR = 36
        DWMWA_SYSTEMBACKDROP_TYPE = 38

        dark = ctypes.c_int(1)
        dwmapi.DwmSetWindowAttribute(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(dark), ctypes.sizeof(dark))

        round_pref = ctypes.c_int(2)  # DWMWCP_ROUND
        dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(round_pref), ctypes.sizeof(round_pref)
        )

        # COLORREF 0x00BBGGRR for #11161A -> R=11, G=16, B=1A
        caption_color = ctypes.c_int(0x001A1611)
        dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_CAPTION_COLOR, ctypes.byref(caption_color), ctypes.sizeof(caption_color)
        )
        text_color = ctypes.c_int(0x00F8F6F3)
        dwmapi.DwmSetWindowAttribute(hwnd, DWMWA_TEXT_COLOR, ctypes.byref(text_color), ctypes.sizeof(text_color))
        border_color = ctypes.c_int(0x0044352A if enabled else 0x003A3126)
        dwmapi.DwmSetWindowAttribute(hwnd, DWMWA_BORDER_COLOR, ctypes.byref(border_color), ctypes.sizeof(border_color))

        # Windows 11 native backdrop: 3 = Acrylic (DWMSBT_TRANSIENTWINDOW), 1 = None
        backdrop = ctypes.c_int(3 if enabled else 1)
        dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_SYSTEMBACKDROP_TYPE, ctypes.byref(backdrop), ctypes.sizeof(backdrop)
        )

        # Windows 10/11 SetWindowCompositionAttribute fallback for crisp frosted Acrylic blur
        if enabled:
            h = tint_hex.lstrip("#")
            r = int(h[0:2], 16)
            g = int(h[2:4], 16)
            b = int(h[4:6], 16)
            # ABGR packed uint32
            abgr = (tint_alpha << 24) | (b << 16) | (g << 8) | r
            policy = _ACCENT_POLICY(AccentState=4, AccentFlags=2, GradientColor=abgr, AnimationId=0)
            data = _WINDOWCOMPOSITIONATTRIBDATA(
                Attribute=19,  # WCA_ACCENT_POLICY
                Data=ctypes.pointer(policy),
                SizeOfData=ctypes.sizeof(policy),
            )
            ctypes.windll.user32.SetWindowCompositionAttribute(hwnd, ctypes.byref(data))
        else:
            policy = _ACCENT_POLICY(AccentState=0, AccentFlags=0, GradientColor=0, AnimationId=0)
            data = _WINDOWCOMPOSITIONATTRIBDATA(
                Attribute=19,
                Data=ctypes.pointer(policy),
                SizeOfData=ctypes.sizeof(policy),
            )
            ctypes.windll.user32.SetWindowCompositionAttribute(hwnd, ctypes.byref(data))
    except Exception:
        pass


def apply_dark_titlebar(window, *, glass: bool = True, opacity: float = 0.94) -> None:
    """Apply dark frosted glass titlebar, rounded corners, Acrylic backdrop, and smooth translucency."""
    try:
        alpha = max(0.78, min(1.0, float(opacity))) if glass else 1.0
        window.attributes("-alpha", alpha)
    except Exception:
        pass
    apply_acrylic_backdrop(window, enabled=glass)


def set_windows_app_id(app_id: str = "Yazat09.Clango.Desktop") -> None:
    """Set explicit AppUserModelID so Windows taskbar uses Clango's icon cleanly."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception:
        pass
