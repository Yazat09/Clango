"""Clango v1.0 Professional Single-File Windows Installer (by Yajat Bhavsar, Yazat09/Clango)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path
from typing import Any

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

import webview

from config import ConfigStore
from providers import test_connection
from theme import get_icon_ico_path, get_resource_path, set_windows_app_id
from win_integration import get_clipboard_text, set_clipboard_text

IS_WINDOWS = sys.platform == "win32"
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0


def _get_special_folder(name: str) -> Path:
    """Resolve REAL Windows Desktop / Start Menu folder (supports OneDrive Desktop redirection!)."""
    if IS_WINDOWS:
        try:
            r = subprocess.run(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", f"[Environment]::GetFolderPath('{name}')"],
                capture_output=True,
                text=True,
                timeout=10,
                creationflags=_NO_WINDOW,
            )
            p = (r.stdout or "").strip()
            if p:
                return Path(p)
        except Exception:
            pass
    if name == "Desktop":
        return Path.home() / "Desktop"
    return Path(os.environ.get("APPDATA", str(Path.home()))) / "Microsoft" / "Windows" / "Start Menu" / "Programs"


def _create_windows_shortcut(target_exe: str, shortcut_path: Path, work_dir: str, icon_path: str) -> tuple[bool, str]:
    if not IS_WINDOWS:
        return False, "Not Windows"
    try:
        shortcut_path.parent.mkdir(parents=True, exist_ok=True)
        lnk = str(shortcut_path).replace("'", "''")
        tgt = target_exe.replace("'", "''")
        wd = work_dir.replace("'", "''")
        ico = icon_path.replace("'", "''")
        ps = (
            "$ws = New-Object -ComObject WScript.Shell; "
            f"$s = $ws.CreateShortcut('{lnk}'); "
            f"$s.TargetPath = '{tgt}'; "
            f"$s.WorkingDirectory = '{wd}'; "
            f"$s.IconLocation = '{ico},0'; "
            "$s.Description = 'Clango v1.0 - Voice Dictation by Yajat Bhavsar'; "
            "$s.Save()"
        )
        r = subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
            capture_output=True,
            text=True,
            timeout=15,
            creationflags=_NO_WINDOW,
        )
        if shortcut_path.exists():
            return True, str(shortcut_path)
        return False, (r.stderr or r.stdout or "Shortcut file not created").strip()
    except Exception as exc:
        return False, str(exc)


UNINSTALL_REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Clango"


def _dir_size_kb(path: Path) -> int:
    total = 0
    try:
        for p in path.rglob("*"):
            if p.is_file():
                total += p.stat().st_size
    except Exception:
        pass
    return max(1, total // 1024)


def _register_uninstaller(install_dir: Path, dest_uninst: Path, icon_path: str) -> tuple[bool, str]:
    if not IS_WINDOWS:
        return False, "Not Windows"
    try:
        import winreg

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_KEY) as key:
            winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, "Clango")
            winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, "1.4.1")
            winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, "Yajat Bhavsar")
            winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, f"{icon_path},0")
            winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(install_dir))
            winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, f'"{dest_uninst}"')
            winreg.SetValueEx(key, "QuietUninstallString", 0, winreg.REG_SZ, f'"{dest_uninst}" /S')
            winreg.SetValueEx(key, "URLInfoAbout", 0, winreg.REG_SZ, "https://github.com/Yazat09/Clango")
            winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(key, "EstimatedSize", 0, winreg.REG_DWORD, _dir_size_kb(install_dir))
        return True, f"HKCU\\{UNINSTALL_REG_KEY}"
    except Exception as exc:
        return False, str(exc)


def _refresh_icon_cache() -> None:
    if not IS_WINDOWS:
        return
    try:
        subprocess.run(["ie4uinit.exe", "-show"], capture_output=True, timeout=5, creationflags=_NO_WINDOW)
    except Exception:
        pass


class InstallerAPI:
    def __init__(self) -> None:
        self._window = None
        self._store = ConfigStore()

    def _attach(self, win) -> None:
        self._window = win

    def get_defaults(self) -> dict[str, Any]:
        local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        install_dir = str(Path(local_app) / "Programs" / "Clango")
        # ALWAYS start completely blank — never pre-fill any existing API key or name in Setup!
        return {
            "install_dir": install_dir,
            "user_name": "",
            "api_key": "",
            "desktop_dir": str(_get_special_folder("Desktop")),
            "start_menu_dir": str(_get_special_folder("Programs")),
        }

    def browse_folder(self, current_dir: str) -> str:
        if self._window is None:
            return current_dir
        try:
            dialog_type = getattr(getattr(webview, "FileDialog", None), "FOLDER", None)
            if dialog_type is None:
                dialog_type = webview.FOLDER_DIALOG
            res = self._window.create_file_dialog(dialog_type, directory=current_dir or "")
            if res and len(res) > 0:
                return str(res[0])
        except Exception:
            pass
        return current_dir

    def open_url(self, url: str) -> bool:
        try:
            webbrowser.open(str(url))
            return True
        except Exception:
            return False

    def read_clipboard(self) -> str:
        return get_clipboard_text() or ""

    def copy_text(self, text: str) -> bool:
        return set_clipboard_text(str(text), keep_in_history=True)

    def test_groq_key(self, api_key: str) -> dict[str, Any]:
        ok, msg = test_connection(
            {
                "provider": "groq",
                "api_key": str(api_key or "").strip(),
                "base_url": "https://api.groq.com/openai/v1",
                "request_timeout_sec": 15,
            }
        )
        return {"ok": ok, "message": msg}

    def perform_install(self, data: dict[str, Any]) -> dict[str, Any]:
        log_steps: list[str] = []
        try:
            local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
            install_dir = Path(str(data.get("install_dir", "")).strip() or str(Path(local_app) / "Programs" / "Clango"))
            install_dir.mkdir(parents=True, exist_ok=True)
            log_steps.append(f"Created directory: {install_dir}")

            # Close any existing Clango process so upgrade overwrites cleanly
            if IS_WINDOWS:
                subprocess.run(["taskkill", "/F", "/IM", "Clango.exe"], capture_output=True, timeout=5, creationflags=_NO_WINDOW)

            payload = get_resource_path("payload", "Clango.exe")
            if not payload.exists():
                payload = Path(__file__).resolve().parent.parent / "dist" / "Clango.exe"
            if not payload.exists():
                return {"ok": False, "error": f"Bundled Clango.exe payload not found at {payload}", "log": log_steps}

            dest_exe = install_dir / "Clango.exe"
            shutil.copy2(payload, dest_exe)
            log_steps.append(f"Installed Clango.exe -> {dest_exe}")

            # Copy standalone .ico right alongside Clango.exe so Explorer / Desktop / Start Menu always show it
            ico_src = get_icon_ico_path()
            dest_ico = install_dir / "clango.ico"
            if ico_src.exists():
                shutil.copy2(ico_src, dest_ico)
                icon_target = str(dest_ico)
                log_steps.append(f"Installed icon -> {dest_ico}")
            else:
                icon_target = str(dest_exe)

            # Write v1.4.0 config: Clango Intelligence 3 (auto) + process-first settle delay
            user_name = str(data.get("user_name", "")).strip()
            api_key = str(data.get("api_key", "")).strip()
            self._store.set("user_name", user_name)
            self._store.set("provider", "groq")
            self._store.set("base_url", "https://api.groq.com/openai/v1")
            if api_key:
                self._store.set("api_key", api_key)
            self._store.set("speech_engine", "auto")
            self._store.set("cleanup_engine", "llm")
            self._store.set("live_typing_while_holding", False)
            self._store.set("process_settle_ms", 1100)
            self._store.set("v11_speech_restored", True)
            self._store.set("process_first_v14", True)
            self._store.set("transcription_model", str(data.get("transcription_model", "whisper-large-v3")))
            self._store.set("cleanup_model", "llama-3.1-8b-instant")
            self._store.set("setup_completed", True)
            self._store.set("v141_whisper_v3", True)
            shortcuts = data.get("shortcuts", {})
            if isinstance(shortcuts, dict):
                for k, v in shortcuts.items():
                    if v:
                        self._store.set(k, str(v).strip())
            self._store.save_config()
            log_steps.append(f"Saved config -> {self._store.config_path}")

            desk_ok, start_ok = False, False
            desk_path_str, start_path_str = "", ""

            # Create Start Menu shortcut inside REAL Programs folder
            if data.get("start_menu_shortcut", True):
                sm_root = _get_special_folder("Programs")
                sm_lnk = sm_root / "Clango.lnk"
                ok, info = _create_windows_shortcut(str(dest_exe), sm_lnk, str(install_dir), icon_target)
                start_ok = ok
                start_path_str = info
                log_steps.append(f"Start Menu shortcut: {'OK -> ' + info if ok else 'Failed (' + info + ')'}")

            # Create Desktop shortcut inside REAL Desktop folder (supports OneDrive!)
            if data.get("desktop_shortcut", True):
                desk_root = _get_special_folder("Desktop")
                desk_lnk = desk_root / "Clango.lnk"
                ok, info = _create_windows_shortcut(str(dest_exe), desk_lnk, str(install_dir), icon_target)
                desk_ok = ok
                desk_path_str = info
                log_steps.append(f"Desktop shortcut: {'OK -> ' + info if ok else 'Failed (' + info + ')'}")

            _refresh_icon_cache()

            # Install native uninstaller & register in Windows Settings -> Apps -> Installed apps
            uninst_ok = False
            uninst_path_str = ""
            uninst_src = get_resource_path("payload", "Uninstall Clango.exe")
            if not uninst_src.exists():
                uninst_src = Path(__file__).resolve().parent.parent / "build" / "Uninstall Clango.exe"
            if uninst_src.exists():
                dest_uninst = install_dir / "Uninstall Clango.exe"
                shutil.copy2(uninst_src, dest_uninst)
                uninst_path_str = str(dest_uninst)
                ini_lines = [
                    "# Clango uninstall metadata",
                    f"desktop_shortcut={desk_path_str if desk_ok else ''}",
                    f"start_menu_shortcut={start_path_str if start_ok else ''}",
                    f"data_dir={self._store.config_path.parent}",
                    f"registry_key={UNINSTALL_REG_KEY}",
                ]
                (install_dir / "uninstall.ini").write_text("\n".join(ini_lines) + "\n", encoding="utf-8")
                reg_ok, reg_info = _register_uninstaller(install_dir, dest_uninst, icon_target)
                uninst_ok = reg_ok
                log_steps.append(f"Uninstaller installed -> {dest_uninst}")
                log_steps.append(f"Windows Installed apps entry: {'OK -> ' + reg_info if reg_ok else 'Failed (' + reg_info + ')'}")
            else:
                log_steps.append("Uninstaller payload not found (skipped)")

            return {
                "ok": True,
                "exe_path": str(dest_exe),
                "desktop_ok": desk_ok,
                "desktop_path": desk_path_str,
                "start_menu_ok": start_ok,
                "start_menu_path": start_path_str,
                "uninstall_ok": uninst_ok,
                "uninstall_path": uninst_path_str,
                "log": log_steps,
            }
        except Exception as exc:
            log_steps.append(f"ERROR: {exc}")
            return {"ok": False, "error": str(exc), "log": log_steps}

    def cancel_setup(self) -> None:
        if self._window is not None:
            try:
                self._window.destroy()
            except Exception:
                pass
        os._exit(0)

    def launch_and_close(self, exe_path: str, launch: bool = True) -> None:
        if launch:
            try:
                if exe_path and Path(exe_path).exists():
                    subprocess.Popen([exe_path], cwd=str(Path(exe_path).parent))
            except Exception:
                pass
        if self._window is not None:
            try:
                self._window.destroy()
            except Exception:
                pass
        os._exit(0)


def main() -> None:
    set_windows_app_id("Yazat09.Clango.Setup")
    api = InstallerAPI()
    html_path = get_resource_path("Windows", "ui", "installer.html")
    if not html_path.exists():
        html_path = Path(__file__).resolve().parent / "ui" / "installer.html"

    win = webview.create_window(
        "Setup - Clango v1.4.1",
        url=html_path.as_uri(),
        js_api=api,
        width=740,
        height=540,
        resizable=False,
        background_color="#0D1418",
    )
    api._attach(win)

    ico = get_icon_ico_path()
    webview.start(
        gui="edgechromium" if IS_WINDOWS else None,
        icon=str(ico) if ico.exists() else None,
        debug=False,
    )


if __name__ == "__main__":
    main()
