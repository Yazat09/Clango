"""Windows desktop integration: 64-bit safe global hotkeys (WH_KEYBOARD_LL) supporting ANY key combo,
Unicode SendInput, non-destructive clipboard (text + PNG image + history toggle), and window detection."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import io
import sys
import threading
import time
from typing import Callable, Optional

from PIL import Image

IS_WINDOWS = sys.platform == "win32"

# Comprehensive Virtual-Key table (supports letters, digits, F1-F12, punctuation, numpad, navigation, modifiers)
VK_MAP: dict[str, int] = {
    "space": 0x20,
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "esc": 0x1B,
    "escape": 0x1B,
    "backspace": 0x08,
    "delete": 0x2E,
    "insert": 0x2D,
    "home": 0x24,
    "end": 0x23,
    "pgup": 0x21,
    "pageup": 0x21,
    "pgdn": 0x22,
    "pagedown": 0x22,
    "up": 0x26,
    "arrowup": 0x26,
    "down": 0x28,
    "arrowdown": 0x28,
    "left": 0x25,
    "arrowleft": 0x25,
    "right": 0x27,
    "arrowright": 0x27,
    "capslock": 0x14,
    "numlock": 0x90,
    "scrolllock": 0x91,
    "pause": 0x13,
    "printscreen": 0x2C,
    # Punctuation / OEM keys
    "`": 0xC0, "backquote": 0xC0, "tilde": 0xC0,
    "-": 0xBD, "minus": 0xBD,
    "=": 0xBB, "equal": 0xBB, "plus": 0xBB,
    "[": 0xDB, "bracketleft": 0xDB,
    "]": 0xDD, "bracketright": 0xDD,
    "\\": 0xDC, "backslash": 0xDC,
    ";": 0xBA, "semicolon": 0xBA,
    "'": 0xDE, "quote": 0xDE,
    ",": 0xBC, "comma": 0xBC,
    ".": 0xBE, "period": 0xBE,
    "/": 0xBF, "slash": 0xBF,
    # Numpad
    "num0": 0x60, "numpad0": 0x60,
    "num1": 0x61, "numpad1": 0x61,
    "num2": 0x62, "numpad2": 0x62,
    "num3": 0x63, "numpad3": 0x63,
    "num4": 0x64, "numpad4": 0x64,
    "num5": 0x65, "numpad5": 0x65,
    "num6": 0x66, "numpad6": 0x66,
    "num7": 0x67, "numpad7": 0x67,
    "num8": 0x68, "numpad8": 0x68,
    "num9": 0x69, "numpad9": 0x69,
    "numpadmultiply": 0x6A, "num*": 0x6A,
    "numpadadd": 0x6B, "num+": 0x6B,
    "numpadsubtract": 0x6D, "num-": 0x6D,
    "numpaddecimal": 0x6E, "num.": 0x6E,
    "numpaddivide": 0x6F, "num/": 0x6F,
}
for _c in "abcdefghijklmnopqrstuvwxyz":
    VK_MAP[_c] = ord(_c.upper())
for _d in "0123456789":
    VK_MAP[_d] = ord(_d)
for _f in range(1, 25):
    VK_MAP[f"f{_f}"] = 0x70 + (_f - 1)

VK_LSHIFT, VK_RSHIFT, VK_SHIFT = 0xA0, 0xA1, 0x10
VK_LCONTROL, VK_RCONTROL, VK_CONTROL = 0xA2, 0xA3, 0x11
VK_LMENU, VK_RMENU, VK_MENU = 0xA4, 0xA5, 0x12
VK_LWIN, VK_RWIN = 0x5B, 0x5C

MOD_KEYS = {
    "ctrl": (VK_CONTROL, VK_LCONTROL, VK_RCONTROL),
    "shift": (VK_SHIFT, VK_LSHIFT, VK_RSHIFT),
    "alt": (VK_MENU, VK_LMENU, VK_RMENU),
    "win": (VK_LWIN, VK_RWIN),
}


def parse_shortcut(shortcut: str) -> tuple[frozenset[str], frozenset[int]]:
    """Parse ANY shortcut string ('Ctrl+Shift+Space', 'F7', 'Ctrl+Alt', 'Alt+;', 'Ctrl+Shift+K+M')
    into (required_mods, required_non_mod_vks)."""
    raw = (shortcut or "").strip()
    if not raw:
        return frozenset(), frozenset()
    parts = [p.strip().lower() for p in raw.split("+") if p.strip()]
    mods: set[str] = set()
    vks: set[int] = set()
    for part in parts:
        if part in ("ctrl", "control", "leftctrl", "rightctrl", "controlleft", "controlright"):
            mods.add("ctrl")
        elif part in ("shift", "leftshift", "rightshift", "shiftleft", "shiftright"):
            mods.add("shift")
        elif part in ("alt", "option", "leftalt", "rightalt", "altleft", "altright", "altgraph"):
            mods.add("alt")
        elif part in ("win", "meta", "super", "cmd", "metaleft", "metaright", "osleft", "osright"):
            mods.add("win")
        elif part in VK_MAP:
            vks.add(VK_MAP[part])
    return frozenset(mods), frozenset(vks)


def format_shortcut_parts(shortcut: str) -> list[str]:
    """Return display keycap tokens like ['Ctrl', 'Shift', 'Space']."""
    raw = [p.strip() for p in (shortcut or "").split("+") if p.strip()]
    out = []
    for p in raw:
        low = p.lower()
        if low in ("ctrl", "control"):
            out.append("Ctrl")
        elif low == "shift":
            out.append("Shift")
        elif low == "alt":
            out.append("Alt")
        elif low in ("win", "meta", "super"):
            out.append("Win")
        elif low == "space":
            out.append("Space")
        elif low.startswith("f") and low[1:].isdigit():
            out.append(low.upper())
        else:
            out.append(p.upper() if len(p) == 1 else p.title())
    return out


# --- Windows 64-bit safe API wrappers ---
if IS_WINDOWS:
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wt.HMODULE
    kernel32.GetCurrentThreadId.argtypes = []
    kernel32.GetCurrentThreadId.restype = wt.DWORD
    kernel32.GlobalAlloc.argtypes = [wt.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wt.HGLOBAL
    kernel32.GlobalLock.argtypes = [wt.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wt.HGLOBAL]
    kernel32.GlobalUnlock.restype = wt.BOOL
    kernel32.GlobalSize.argtypes = [wt.HGLOBAL]
    kernel32.GlobalSize.restype = ctypes.c_size_t
    kernel32.GlobalFree.argtypes = [wt.HGLOBAL]
    kernel32.GlobalFree.restype = wt.HGLOBAL

    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short
    user32.SetClipboardData.argtypes = [wt.UINT, wt.HANDLE]
    user32.SetClipboardData.restype = wt.HANDLE
    user32.GetClipboardData.argtypes = [wt.UINT]
    user32.GetClipboardData.restype = wt.HANDLE
    user32.RegisterClipboardFormatW.argtypes = [wt.LPCWSTR]
    user32.RegisterClipboardFormatW.restype = wt.UINT
    user32.PostThreadMessageW.argtypes = [wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM]
    user32.PostThreadMessageW.restype = wt.BOOL

    CF_UNICODETEXT = 13
    CF_DIB = 8
    GMEM_MOVEABLE = 0x0002
    GMEM_ZEROINIT = 0x0040

    INPUT_KEYBOARD = 1
    KEYEVENTF_KEYUP = 0x0002
    KEYEVENTF_UNICODE = 0x0004

    ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wt.WORD),
            ("wScan", wt.WORD),
            ("dwFlags", wt.DWORD),
            ("time", wt.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wt.LONG),
            ("dy", wt.LONG),
            ("mouseData", wt.DWORD),
            ("dwFlags", wt.DWORD),
            ("time", wt.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wt.DWORD), ("union", _INPUTUNION)]

    class KBDLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [
            ("vkCode", wt.DWORD),
            ("scanCode", wt.DWORD),
            ("flags", wt.DWORD),
            ("time", wt.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wt.WPARAM, wt.LPARAM)
    user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD]
    user32.SetWindowsHookExW.restype = wt.HHOOK
    user32.CallNextHookEx.argtypes = [wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM]
    user32.CallNextHookEx.restype = ctypes.c_ssize_t
    user32.UnhookWindowsHookEx.argtypes = [wt.HHOOK]
    user32.UnhookWindowsHookEx.restype = wt.BOOL

    _EXCLUDE_HIST_FMT = user32.RegisterClipboardFormatW("ExcludeClipboardContentFromMonitorProcessing")
    _CAN_INCLUDE_HIST_FMT = user32.RegisterClipboardFormatW("CanIncludeInClipboardHistory")
    _CAN_CLOUD_FMT = user32.RegisterClipboardFormatW("CanUploadToCloudClipboard")


def get_foreground_hwnd() -> int:
    if not IS_WINDOWS:
        return 0
    try:
        return int(user32.GetForegroundWindow() or 0)
    except Exception:
        return 0


def set_foreground_hwnd(hwnd: int) -> None:
    if not IS_WINDOWS or not hwnd:
        return
    try:
        user32.SetForegroundWindow(wt.HWND(hwnd))
    except Exception:
        pass


def get_window_info(hwnd: int | None = None) -> tuple[str, str]:
    if not IS_WINDOWS:
        return ("", "")
    h = wt.HWND(hwnd if hwnd else user32.GetForegroundWindow())
    if not h:
        return ("", "")
    try:
        t_len = user32.GetWindowTextLengthW(h)
        title_buf = ctypes.create_unicode_buffer(t_len + 1)
        user32.GetWindowTextW(h, title_buf, t_len + 1)
        cls_buf = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(h, cls_buf, 256)
        return (title_buf.value or "", cls_buf.value or "")
    except Exception:
        return ("", "")


def classify_target_app(title: str, class_name: str) -> str:
    t = (title or "").lower()
    c = (class_name or "").lower()
    if any(k in t for k in ("excel", "google sheets", "libreoffice calc", "spreadsheet")) or c in ("xlmain",):
        return "spreadsheet"
    if any(k in t for k in ("notepad", "command prompt", "powershell", "windows terminal", "cmd.exe")) or c in (
        "notepad",
        "consolewindowclass",
        "cascadia_hosting_window_class",
    ):
        return "plain"
    if any(k in t for k in ("chrome", "brave", "edge", "firefox", "opera", "arc")) or "chrome_widgetwin" in c:
        return "browser"
    return "rich"


def make_window_non_focusable(tk_window) -> None:
    if not IS_WINDOWS:
        return
    try:
        tk_window.update_idletasks()
        hwnd = user32.GetParent(tk_window.winfo_id()) or tk_window.winfo_id()
        GWL_EXSTYLE = -20
        WS_EX_NOACTIVATE = 0x08000000
        WS_EX_TOOLWINDOW = 0x00000080
        WS_EX_TOPMOST = 0x00000008
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST)
        user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0002 | 0x0001 | 0x0010)
    except Exception:
        pass


def get_clipboard_text() -> Optional[str]:
    if not IS_WINDOWS:
        return None
    opened = False
    for _ in range(15):
        if user32.OpenClipboard(None):
            opened = True
            break
        time.sleep(0.02)
    if opened:
        try:
            if user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
                handle = user32.GetClipboardData(CF_UNICODETEXT)
                if handle:
                    ptr = kernel32.GlobalLock(handle)
                    if ptr:
                        try:
                            return ctypes.wstring_at(ptr)
                        finally:
                            kernel32.GlobalUnlock(handle)
        except Exception:
            pass
        finally:
            user32.CloseClipboard()
    # Bulletproof fallback using Windows PowerShell Get-Clipboard if OpenClipboard was locked/empty
    try:
        import subprocess
        r = subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", "Get-Clipboard -Raw"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if r.returncode == 0 and r.stdout:
            return r.stdout
    except Exception:
        pass
    return None


def _set_dword_format(fmt_id: int, value: int) -> None:
    if not fmt_id:
        return
    h = kernel32.GlobalAlloc(GMEM_MOVEABLE | GMEM_ZEROINIT, 4)
    if not h:
        return
    ptr = kernel32.GlobalLock(h)
    if not ptr:
        kernel32.GlobalFree(h)
        return
    ctypes.memmove(ptr, ctypes.byref(ctypes.c_uint32(value)), 4)
    kernel32.GlobalUnlock(h)
    user32.SetClipboardData(fmt_id, h)


def set_clipboard_text(text: str, keep_in_history: bool = True) -> bool:
    if not IS_WINDOWS:
        return False
    for _ in range(15):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.02)
    else:
        return False
    try:
        user32.EmptyClipboard()
        encoded = (text or "").encode("utf-16-le") + b"\x00\x00"
        h = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(encoded))
        if not h:
            return False
        ptr = kernel32.GlobalLock(h)
        if not ptr:
            kernel32.GlobalFree(h)
            return False
        ctypes.memmove(ptr, encoded, len(encoded))
        kernel32.GlobalUnlock(h)
        res = user32.SetClipboardData(CF_UNICODETEXT, h)
        if not res:
            return False
        if not keep_in_history:
            _set_dword_format(_EXCLUDE_HIST_FMT, 0)
            _set_dword_format(_CAN_INCLUDE_HIST_FMT, 0)
            _set_dword_format(_CAN_CLOUD_FMT, 0)
        return True
    except Exception:
        return False
    finally:
        user32.CloseClipboard()


def set_clipboard_image(image_path: str) -> bool:
    if not IS_WINDOWS:
        return False
    try:
        img = Image.open(image_path).convert("RGB")
        buf = io.BytesIO()
        img.save(buf, "BMP")
        dib_data = buf.getvalue()[14:]
    except Exception:
        return False
    for _ in range(6):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.02)
    else:
        return False
    try:
        user32.EmptyClipboard()
        h = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(dib_data))
        if not h:
            return False
        ptr = kernel32.GlobalLock(h)
        if not ptr:
            kernel32.GlobalFree(h)
            return False
        ctypes.memmove(ptr, dib_data, len(dib_data))
        kernel32.GlobalUnlock(h)
        user32.SetClipboardData(CF_DIB, h)
        return True
    except Exception:
        return False
    finally:
        user32.CloseClipboard()


def _send_vk(vk: int, keyup: bool = False) -> None:
    if not IS_WINDOWS:
        return
    flags = KEYEVENTF_KEYUP if keyup else 0
    inp = INPUT(type=INPUT_KEYBOARD)
    inp.union.ki = KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0)
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def send_ctrl_combo(vk: int) -> None:
    if not IS_WINDOWS:
        return
    for mod in (VK_SHIFT, VK_MENU, VK_LWIN, VK_RWIN):
        if user32.GetAsyncKeyState(mod) & 0x8000:
            _send_vk(mod, keyup=True)
    _send_vk(VK_CONTROL, keyup=False)
    _send_vk(vk, keyup=False)
    time.sleep(0.015)
    _send_vk(vk, keyup=True)
    _send_vk(VK_CONTROL, keyup=True)


def send_backspaces(count: int) -> None:
    """Send N backspace keystrokes quickly so live-typed draft gets cleanly replaced with polished text."""
    if not IS_WINDOWS or count <= 0:
        return
    VK_BACK = 0x08
    inputs: list[INPUT] = []
    for _ in range(min(int(count), 600)):
        d = INPUT(type=INPUT_KEYBOARD)
        d.union.ki = KEYBDINPUT(wVk=VK_BACK, wScan=0, dwFlags=0, time=0, dwExtraInfo=0)
        u = INPUT(type=INPUT_KEYBOARD)
        u.union.ki = KEYBDINPUT(wVk=VK_BACK, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)
        inputs.extend((d, u))
    batch = 40
    for i in range(0, len(inputs), batch):
        chunk = inputs[i : i + batch]
        arr = (INPUT * len(chunk))(*chunk)
        user32.SendInput(len(chunk), arr, ctypes.sizeof(INPUT))
        time.sleep(0.004)


def type_unicode_text(text: str) -> None:
    if not IS_WINDOWS or not text:
        return
    inputs: list[INPUT] = []
    for ch in text:
        if ch == "\r":
            continue
        if ch == "\n":
            inp_d = INPUT(type=INPUT_KEYBOARD)
            inp_d.union.ki = KEYBDINPUT(wVk=0x0D, wScan=0, dwFlags=0, time=0, dwExtraInfo=0)
            inp_u = INPUT(type=INPUT_KEYBOARD)
            inp_u.union.ki = KEYBDINPUT(wVk=0x0D, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)
            inputs.extend((inp_d, inp_u))
            continue
        code = ord(ch)
        if code <= 0xFFFF:
            inp_d = INPUT(type=INPUT_KEYBOARD)
            inp_d.union.ki = KEYBDINPUT(wVk=0, wScan=code, dwFlags=KEYEVENTF_UNICODE, time=0, dwExtraInfo=0)
            inp_u = INPUT(type=INPUT_KEYBOARD)
            inp_u.union.ki = KEYBDINPUT(
                wVk=0, wScan=code, dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, time=0, dwExtraInfo=0
            )
            inputs.extend((inp_d, inp_u))
        else:
            encoded = ch.encode("utf-16-le")
            for idx in (0, 2):
                unit = int.from_bytes(encoded[idx : idx + 2], "little")
                inp_d = INPUT(type=INPUT_KEYBOARD)
                inp_d.union.ki = KEYBDINPUT(wVk=0, wScan=unit, dwFlags=KEYEVENTF_UNICODE, time=0, dwExtraInfo=0)
                inp_u = INPUT(type=INPUT_KEYBOARD)
                inp_u.union.ki = KEYBDINPUT(
                    wVk=0, wScan=unit, dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, time=0, dwExtraInfo=0
                )
                inputs.extend((inp_d, inp_u))

    batch_size = 40
    for i in range(0, len(inputs), batch_size):
        chunk = inputs[i : i + batch_size]
        arr = (INPUT * len(chunk))(*chunk)
        user32.SendInput(len(chunk), arr, ctypes.sizeof(INPUT))
        time.sleep(0.004)


def read_selected_text(preserve_clipboard: bool = True) -> str:
    if not IS_WINDOWS:
        return ""
    prev = get_clipboard_text() if preserve_clipboard else None
    sentinel = f"__CLANGO_SEL_{time.monotonic_ns()}__"
    set_clipboard_text(sentinel, keep_in_history=False)
    time.sleep(0.03)
    send_ctrl_combo(ord("C"))
    selected = ""
    for _ in range(12):
        time.sleep(0.03)
        val = get_clipboard_text()
        if val is not None and val != sentinel:
            selected = val
            break
    if preserve_clipboard and prev is not None:
        set_clipboard_text(prev, keep_in_history=False)
    elif selected == "" and preserve_clipboard:
        set_clipboard_text("", keep_in_history=False)
    return selected


def insert_text_at_cursor(
    text: str,
    *,
    method: str = "automatic",
    target_hwnd: int = 0,
    return_focus: bool = False,
    preserve_clipboard: bool = True,
    keep_in_history: bool = False,
) -> None:
    if not text or not IS_WINDOWS:
        return
    if return_focus and target_hwnd:
        set_foreground_hwnd(target_hwnd)
        time.sleep(0.05)

    # Prefer direct Unicode SendInput for up to 400 chars so the clipboard (and any copied API key!) is NEVER touched.
    use_typing = method == "typing" or (method == "automatic" and len(text) <= 400)
    if use_typing:
        type_unicode_text(text)
        return

    prev = get_clipboard_text() if preserve_clipboard else None
    wrote_ok = set_clipboard_text(text, keep_in_history=keep_in_history)
    if wrote_ok:
        time.sleep(0.05)
        # Verify the clipboard genuinely holds our text before pressing Ctrl+V so a stale API key can NEVER paste!
        current = get_clipboard_text()
        if current == text:
            send_ctrl_combo(ord("V"))
            if preserve_clipboard:
                def _restore() -> None:
                    time.sleep(0.32)
                    if prev is not None:
                        set_clipboard_text(prev, keep_in_history=False)

                threading.Thread(target=_restore, daemon=True).start()
            return

    # Clipboard busy or mismatched -> safe direct SendInput fallback (NEVER sends stale Ctrl+V!)
    type_unicode_text(text)


def is_win_key_down() -> bool:
    if not IS_WINDOWS:
        return False
    return bool((user32.GetAsyncKeyState(VK_LWIN) & 0x8000) or (user32.GetAsyncKeyState(VK_RWIN) & 0x8000))


class GlobalHotkeyManager:
    """64-bit safe low-level Windows keyboard hook supporting ANY 1/2/3/4-key or modifier-only shortcut."""

    def __init__(self) -> None:
        self._thread: Optional[threading.Thread] = None
        self._thread_id: int = 0
        self._hook = None
        self._hook_proc = None
        self._running = False
        self._paused = False
        self._lock = threading.Lock()
        self.hook_active = False

        self._hold_spec: tuple[frozenset[str], frozenset[int]] = (frozenset({"ctrl", "shift"}), frozenset({VK_MAP["space"]}))
        self._tap_bindings: list[tuple[str, frozenset[str], frozenset[int]]] = []
        self._callbacks: dict[str, Callable[[], None]] = {}
        self._pressed_mods: set[str] = set()
        self._pressed_vks: set[int] = set()
        self._hold_active = False
        self._tap_fired: set[str] = set()

    def set_paused(self, paused: bool) -> None:
        """Temporarily pause global hotkeys while the user is recording a new shortcut in Settings."""
        self._paused = bool(paused)
        if self._paused and self._hold_active:
            self._hold_active = False

    def configure(
        self,
        *,
        hold_shortcut: str,
        tap_shortcuts: dict[str, str],
        callbacks: dict[str, Callable[[], None]],
    ) -> None:
        with self._lock:
            self._hold_spec = parse_shortcut(hold_shortcut)
            taps: list[tuple[str, frozenset[str], frozenset[int]]] = []
            for action, sc in tap_shortcuts.items():
                mods, vks = parse_shortcut(sc)
                if mods or vks:
                    taps.append((action, mods, vks))
            self._tap_bindings = taps
            self._callbacks = dict(callbacks)

    def _dispatch(self, action: str) -> None:
        cb = self._callbacks.get(action)
        if cb:
            threading.Thread(target=cb, daemon=True).start()

    def _mod_for_vk(self, vk: int) -> Optional[str]:
        for name, vks in MOD_KEYS.items():
            if vk in vks:
                return name
        return None

    def _current_mods(self) -> set[str]:
        if not IS_WINDOWS:
            return set(self._pressed_mods)
        active = set()
        for mod, vks in MOD_KEYS.items():
            if any(bool(user32.GetAsyncKeyState(v) & 0x8000) for v in vks):
                active.add(mod)
        return active | self._pressed_mods

    def _handle_event(self, ncode: int, wparam: int, lparam: int) -> int:
        try:
            if ncode >= 0 and lparam:
                info = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                # Skip Clango's own SendInput events
                if info.flags & 0x10:
                    return user32.CallNextHookEx(self._hook, ncode, wparam, lparam)

                vk = int(info.vkCode)
                is_down = wparam in (0x0100, 0x0104)
                is_up = wparam in (0x0101, 0x0105)

                mod_name = self._mod_for_vk(vk)
                if mod_name:
                    if is_down:
                        self._pressed_mods.add(mod_name)
                    elif is_up:
                        self._pressed_mods.discard(mod_name)
                else:
                    if is_down:
                        self._pressed_vks.add(vk)
                    elif is_up:
                        self._pressed_vks.discard(vk)

                if self._paused:
                    return user32.CallNextHookEx(self._hook, ncode, wparam, lparam)

                with self._lock:
                    hold_mods, hold_vks = self._hold_spec
                    taps = list(self._tap_bindings)

                mods_now = self._current_mods()
                vks_now = set(self._pressed_vks)

                # Stop Hold-to-Talk as soon as any required modifier or key is released
                if self._hold_active and is_up:
                    if (mod_name and mod_name in hold_mods) or (vk in hold_vks):
                        self._hold_active = False
                        self._dispatch("hold_stop")
                        if vk in hold_vks:
                            return 1

                # Start Hold-to-Talk when exact combo matches (supports 1, 2, 3, 4 keys OR mod-only!)
                if is_down and (hold_mods or hold_vks):
                    if hold_mods.issubset(mods_now) and hold_vks.issubset(vks_now):
                        extra_mods = mods_now - set(hold_mods)
                        if not extra_mods or extra_mods == {"win"}:
                            if not self._hold_active:
                                self._hold_active = True
                                self._dispatch("hold_start")
                            if vk in hold_vks:
                                return 1

                # Tap shortcuts (fires once per press, resets on keyup)
                for action, req_mods, req_vks in taps:
                    match = (mods_now == set(req_mods)) and (req_vks.issubset(vks_now))
                    if is_down and match and not self._hold_active:
                        if action not in self._tap_fired:
                            self._tap_fired.add(action)
                            self._dispatch(action)
                            if vk in req_vks:
                                return 1
                    elif is_up and (not match or vk in req_vks or (mod_name and mod_name in req_mods)):
                        self._tap_fired.discard(action)
        except Exception:
            pass

        return user32.CallNextHookEx(self._hook, ncode, wparam, lparam)

    def start(self) -> None:
        if not IS_WINDOWS or self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def _run_loop(self) -> None:
        WH_KEYBOARD_LL = 13
        self._thread_id = int(kernel32.GetCurrentThreadId())
        self._hook_proc = HOOKPROC(self._handle_event)
        # Pass hMod=None for WH_KEYBOARD_LL (safe on 64-bit Windows & PyInstaller!)
        self._hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._hook_proc, None, 0)
        self.hook_active = bool(self._hook)
        msg = wt.MSG()
        while self._running and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        if self._hook:
            user32.UnhookWindowsHookEx(self._hook)
            self._hook = None
        self.hook_active = False

    def stop(self) -> None:
        self._running = False
        if IS_WINDOWS and self._thread_id:
            WM_QUIT = 0x0012
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
