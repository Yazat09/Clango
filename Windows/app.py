"""Clango v2 — Glassmorphism Windows voice dictation app by Yajat Bhavsar (Yazat09/Clango)."""

from __future__ import annotations

import base64
import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any, Optional

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

import webview

from audio_engine import AudioRecorder, InputLevelMonitor, list_input_devices
from config import ConfigStore, DEFAULT_CLEANUP_PROMPT, DEFAULT_EDIT_PROMPT, PROVIDER_PRESETS
from dictionary import get_dictionary
from floating_bar import FloatingStatusBar
from providers import (
    ProviderError,
    chat_completion,
    cleanup_transcript,
    edit_selected_text,
    enhance_text,
    format_writing_mode,
    request_visual_json,
    test_connection,
    transcribe_audio,
    transcribe_audio_with_meta,
)
from theme import (
    get_exports_dir,
    get_icon_ico_path,
    get_icon_png_path,
    get_resource_path,
    set_windows_app_id,
)
from tray import SystemTray
from visuals_engine import (
    detect_visual_trigger,
    parse_flowchart_local,
    parse_pie_local,
    parse_table_local,
    render_visual_result,
)
from win_integration import (
    GlobalHotkeyManager,
    classify_target_app,
    get_clipboard_text,
    get_foreground_hwnd,
    get_window_info,
    insert_text_at_cursor,
    is_win_key_down,
    read_selected_text,
    send_backspaces,
    set_clipboard_image,
    set_clipboard_text,
)

APP_TITLE = "Clango"
IS_WINDOWS = sys.platform == "win32"
_MUTEX_HANDLE = None


def _ensure_single_instance() -> bool:
    """Prevent duplicate Clango instances from stacking floating status bars on desktop."""
    global _MUTEX_HANDLE
    if not IS_WINDOWS:
        return True
    try:
        ERROR_ALREADY_EXISTS = 183
        _MUTEX_HANDLE = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\Yazat09_Clango_SingleInstance")
        if ctypes.windll.kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
            existing = ctypes.windll.user32.FindWindowW(None, APP_TITLE)
            if existing:
                ctypes.windll.user32.ShowWindow(existing, 9)  # SW_RESTORE
                ctypes.windll.user32.SetForegroundWindow(existing)
            return False
    except Exception:
        pass
    return True


def _apply_native_win_style(hwnd: int, *, glass: bool = True, opacity: float = 0.96) -> None:
    """Apply Windows 11 dark title bar, rounded corners, Acrylic backdrop, and custom taskbar icon."""
    if not IS_WINDOWS or not hwnd:
        return
    try:
        dwmapi = ctypes.windll.dwmapi
        dark = ctypes.c_int(1)
        dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))
        round_pref = ctypes.c_int(2)
        dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(round_pref), ctypes.sizeof(round_pref))
        cap = ctypes.c_int(0x0014100A)  # #0A1014 dark obsidian caption
        dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(cap), ctypes.sizeof(cap))
        backdrop = ctypes.c_int(3 if glass else 1)  # DWMSBT_TRANSIENTWINDOW Acrylic
        dwmapi.DwmSetWindowAttribute(hwnd, 38, ctypes.byref(backdrop), ctypes.sizeof(backdrop))

        # Apply alpha translucency gently
        user32 = ctypes.windll.user32
        GWL_EXSTYLE = -20
        WS_EX_LAYERED = 0x00080000
        LWA_ALPHA = 0x2
        ex = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex | WS_EX_LAYERED)
        alpha_byte = max(205, min(255, int(round(opacity * 255)))) if glass else 255
        user32.SetLayeredWindowAttributes(hwnd, 0, alpha_byte, LWA_ALPHA)

        # Force Explorer/Taskbar window icon from bundled clango.ico
        ico = get_icon_ico_path()
        if ico.exists():
            IMAGE_ICON = 1
            LR_LOADFROMFILE = 0x0010
            WM_SETICON = 0x0080
            h_big = user32.LoadImageW(None, str(ico), IMAGE_ICON, 64, 64, LR_LOADFROMFILE)
            h_small = user32.LoadImageW(None, str(ico), IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
            if h_big:
                user32.SendMessageW(hwnd, WM_SETICON, 1, h_big)
            if h_small:
                user32.SendMessageW(hwnd, WM_SETICON, 0, h_small)
    except Exception:
        pass


def _find_window_hwnd(title: str = APP_TITLE) -> int:
    if not IS_WINDOWS:
        return 0
    try:
        return int(ctypes.windll.user32.FindWindowW(None, title) or 0)
    except Exception:
        return 0


def _icon_data_url() -> str:
    p = get_icon_png_path()
    if p.exists():
        b64 = base64.b64encode(p.read_bytes()).decode("ascii")
        return f"data:image/png;base64,{b64}"
    return ""


class ClangoBridge:
    """Thread-safe backend exposed to the Glassmorphism WebView2 UI via window.pywebview.api."""

    def __init__(self) -> None:
        self._store = ConfigStore()
        self._dict = get_dictionary()
        self._recorder = AudioRecorder(sample_rate=int(self._store.get("sample_rate", 16000)))
        self._monitor = InputLevelMonitor()
        self._hotkeys = GlobalHotkeyManager()
        self._floating_bar = FloatingStatusBar()
        self._window: Optional[webview.Window] = None
        self._hwnd = 0
        self._tray: Optional[SystemTray] = None
        self._quitting = False

        self._active_mode: Optional[str] = None
        self._processing = False
        self._target_hwnd = 0
        self._target_title = ""
        self._target_kind = "rich"
        self._edit_sel = ""
        self._live_stop = threading.Event()
        self._live_typed = ""
        self._last_table_spec: Optional[dict[str, Any]] = None
        self._level_timer_running = False

        self._dict.preload_async(
            lambda ok, count: self._emit(
                "dict_ready",
                {
                    "ok": ok,
                    "count": count,
                    "indian_count": self._dict.indian_name_count,
                    "indian_breakdown": self._dict.indian_counts,
                },
            )
        )
        # Pre-warm bundled Clango X2 offline speech engine asynchronously
        try:
            from local_speech import get_speech_agent

            get_speech_agent().prewarm_async(
                str(self._store.get("language", "en") or "en"),
                model_tier=str(self._store.get("offline_model_tier", "small") or "small"),
            )
        except Exception:
            pass

    def _attach_window(self, win: webview.Window) -> None:
        self._window = win
        self._tray = SystemTray(
            on_open=self._show_window,
            on_toggle_dictation=self.toggle_dictation,
            on_paste_again=self.paste_again,
            on_quit=self._quit_app,
        )
        self._tray.start()
        self._register_hotkeys()
        self._hotkeys.start()
        if self._store.get("show_recording_pill", True):
            self._floating_bar.start(
                str(self._store.get("shortcut_hold", "Ctrl+Shift+Space")),
                theme=str(self._store.get("theme", "cloud")),
                position=str(self._store.get("pill_position", "bottom-center")),
                on_position_change=self._save_pill_position,
                on_click_open=self._show_window,
            )

    def _on_loaded(self) -> None:
        self._hwnd = _find_window_hwnd(APP_TITLE)
        _apply_native_win_style(
            self._hwnd,
            glass=bool(self._store.get("glass_ui_enabled", True)),
            opacity=float(self._store.get("glass_opacity", 0.96)),
        )
        # Push initial state directly from Python so UI ALWAYS hydrates (logo, saved shortcuts, wizard!)
        self._emit("init_state", self.get_initial_state())
        hold_sc = str(self._store.get("shortcut_hold", "Ctrl+Shift+Space"))
        if self._store.get("show_recording_pill", True):
            self._floating_bar.set_shortcut_label(hold_sc)
        if not self._level_timer_running:
            self._level_timer_running = True
            threading.Thread(target=self._level_pump, daemon=True).start()

    def _level_pump(self) -> None:
        while not self._quitting:
            if self._recorder.is_recording:
                lvl = self._recorder.level
                self._emit("level", {"level": lvl})
                if self._store.get("show_recording_pill", True):
                    el = self._recorder.elapsed_sec
                    msg = f"Edit Mode · {el:.1f}s" if self._edit_sel else f"Listening... {el:.1f}s"
                    self._floating_bar.update(visible=True, state="listening", text=msg, level=lvl)
                time.sleep(0.06)
            elif self._monitor.running:
                self._emit("level", {"level": self._monitor.level})
                time.sleep(0.06)
            else:
                time.sleep(0.25)

    def _save_pill_position(self, pos: str) -> None:
        self._store.set("pill_position", str(pos))
        self._store.save_config()

    def _emit(self, evt: str, payload: Any) -> None:
        if self._window is None or self._quitting:
            return
        try:
            js = f"window.clangoEvent && window.clangoEvent({json.dumps(evt)}, {json.dumps(payload)})"
            self._window.evaluate_js(js)
        except Exception:
            pass

    def _set_status(self, message: str, state: str = "", header: str = "Ready") -> None:
        self._emit("status", {"message": message, "state": state, "header": header})
        if self._store.get("show_recording_pill", True):
            hold_sc = str(self._store.get("shortcut_hold", "Ctrl+Shift+Space"))
            if state == "listening":
                self._floating_bar.update(visible=True, state="listening", text=message, level=self._recorder.level)
            elif state == "working":
                self._floating_bar.update(visible=True, state="working", text=message, level=0.0)
            elif state == "error":
                self._floating_bar.update(visible=True, state="error", text=message[:44], level=0.0)
            else:
                self._floating_bar.update(visible=True, state="ready", text=f"Ready · {hold_sc}", level=0.0)
        else:
            self._floating_bar.update(visible=False)

    def _show_window(self) -> None:
        if self._window is not None:
            try:
                self._window.show()
                self._window.restore()
            except Exception:
                pass
        if IS_WINDOWS:
            try:
                hwnd = self._hwnd or _find_window_hwnd(APP_TITLE)
                if hwnd:
                    self._hwnd = hwnd
                    ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                    ctypes.windll.user32.SetForegroundWindow(hwnd)
            except Exception:
                pass
        if self._store.get("show_recording_pill", True):
            hold_sc = str(self._store.get("shortcut_hold", "Ctrl+Shift+Space"))
            self._floating_bar.set_shortcut_label(hold_sc)

    def _on_closing(self) -> bool:
        if self._quitting:
            return True
        if self._store.get("minimize_to_tray_on_close", False):
            # Hide the floating status pill whenever main window is closed to tray
            self._floating_bar.update(visible=False)
            try:
                self._window.hide()
            except Exception:
                pass
            if self._tray:
                self._tray.notify("Clango", "Running in system tray. Press your shortcut anytime.")
            return False
        self._quit_app()
        return True

    def _quit_app(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        try:
            self._monitor.stop()
            if self._recorder.is_recording:
                self._recorder.stop()
            self._hotkeys.stop()
            self._floating_bar.stop()
            if self._tray:
                self._tray.stop()
            if self._window is not None:
                self._window.destroy()
        except Exception:
            pass
        # Guarantee background Tk pill / hook threads never keep the process alive
        def _force_exit() -> None:
            time.sleep(0.35)
            os._exit(0)

        threading.Thread(target=_force_exit, daemon=True).start()

    # ------------------------------------------------------------------
    # Hotkeys & Custom Function Key Macros
    # ------------------------------------------------------------------
    def _register_hotkeys(self) -> None:
        hold = str(self._store.get("shortcut_hold", "Ctrl+Shift+Space"))
        taps: dict[str, str] = {
            "paste_again": str(self._store.get("shortcut_paste_again", "Ctrl+Alt+V")),
            "visual_flowchart": str(self._store.get("shortcut_flowchart", "F7")),
            "visual_table": str(self._store.get("shortcut_table", "F8")),
            "visual_pie": str(self._store.get("shortcut_pie", "F9")),
            "visual_auto": str(self._store.get("shortcut_auto_visual", "F10")),
        }
        if self._store.get("toggle_global_scope", True):
            taps["toggle"] = str(self._store.get("shortcut_toggle", "Ctrl+Alt+Space"))

        callbacks = {
            "hold_start": lambda: self._start_dictation("hold"),
            "hold_stop": self._stop_dictation,
            "toggle": self.toggle_dictation,
            "paste_again": self.paste_again,
            "visual_flowchart": lambda: self._trigger_visual_hotkey("flowchart"),
            "visual_table": lambda: self._trigger_visual_hotkey("table"),
            "visual_pie": lambda: self._trigger_visual_hotkey("pie"),
            "visual_auto": lambda: self._trigger_visual_hotkey("auto"),
        }

        # Register user's custom F1-F12 macros
        custom_fns = self._store.get("custom_fn_keys", [])
        if isinstance(custom_fns, list):
            for idx, item in enumerate(custom_fns):
                key = str(item.get("key", "")).strip()
                if not key:
                    continue
                act_name = f"custom_fn_{idx}"
                taps[act_name] = key
                callbacks[act_name] = lambda cfg=dict(item): self._run_custom_fn(cfg)

        self._hotkeys.configure(hold_shortcut=hold, tap_shortcuts=taps, callbacks=callbacks)

    def _run_custom_fn(self, macro: dict[str, Any]) -> None:
        action = str(macro.get("action", "ai_prompt"))
        if action == "toggle":
            self.toggle_dictation()
        elif action == "paste_again":
            self.paste_again()
        elif action in ("flowchart", "table", "pie"):
            self._trigger_visual_hotkey(action)
        elif action == "ai_prompt":
            hwnd = get_foreground_hwnd()
            sel = read_selected_text(bool(self._store.get("preserve_clipboard", True)))
            if not sel.strip():
                self._emit("toast", {"msg": f"{macro.get('key')}: Select text first", "err": True})
                return
            prompt = str(macro.get("prompt", "Polish and fix punctuation.")).strip()
            self._set_status(f"Running {macro.get('label', 'macro')}...", "working", "Macro")
            try:
                out = edit_selected_text(sel, prompt, self._store.config, self._store.vocab_terms())
                insert_text_at_cursor(
                    out,
                    method="clipboard",
                    target_hwnd=hwnd,
                    return_focus=bool(self._store.get("return_to_original_field", False)),
                    preserve_clipboard=bool(self._store.get("preserve_clipboard", True)),
                )
                self._emit("toast", {"msg": f"Applied {macro.get('label', macro.get('key'))}"})
                self._set_status("Ready to dictate", "", "Ready")
            except Exception as exc:
                self._emit("toast", {"msg": str(exc), "err": True})
                self._set_status(str(exc), "error", "Error")

    # ------------------------------------------------------------------
    # Dictation Pipeline
    # ------------------------------------------------------------------
    def _start_dictation(self, mode: str) -> None:
        if self._active_mode is not None or self._processing:
            return
        self._target_hwnd = get_foreground_hwnd()
        title, cls = get_window_info(self._target_hwnd)
        self._target_title = title
        self._target_kind = classify_target_app(title, cls)

        self._edit_sel = ""
        if self._store.get("edit_mode_enabled", True):
            trig = str(self._store.get("edit_mode_trigger", "automatic")).lower()
            if trig == "win" and is_win_key_down():
                self._edit_sel = read_selected_text(bool(self._store.get("preserve_clipboard", True)))
            elif trig == "automatic" and mode == "hold" and self._target_hwnd and self._target_hwnd != self._hwnd:
                sel = read_selected_text(bool(self._store.get("preserve_clipboard", True)))
                if sel and len(sel) < 8000:
                    self._edit_sel = sel

        ok, err = self._recorder.start(
            device_index=self._store.get("microphone_index", None),
            sample_rate=int(self._store.get("sample_rate", 16000)),
            max_duration_sec=float(self._store.get("audio_timeout_sec", 120)),
            on_timeout=self._stop_dictation,
        )
        if not ok:
            self._set_status(err, "error", "Mic error")
            self._emit("toast", {"msg": err, "err": True})
            entry = self._store.add_log(kind="error", status="error", error=err, target_app=title)
            self._emit("runlog_add", entry)
            return

        self._active_mode = mode
        self._live_typed = ""
        self._live_stop.clear()
        if self._tray:
            self._tray.set_recording(True)
        self._set_status("Edit Mode — listening..." if self._edit_sel else "Listening...", "listening", "Listening")

        if mode == "hold" and bool(self._store.get("live_typing_while_holding", False)) and not self._edit_sel:
            threading.Thread(target=self._live_worker, daemon=True).start()

    def _live_worker(self) -> None:
        interval = max(6.0, float(self._store.get("live_chunk_sec", 6.0)))
        hint = ", ".join(self._store.vocab_terms()[:40])
        last_dur = 0.0
        while not self._live_stop.wait(interval):
            if not self._recorder.is_recording:
                break
            wav, dur, peak = self._recorder.get_snapshot_wav()
            # Avoid spamming Whisper (prevents 429 rate limits & incomplete fragment hallucinations)
            if dur < 2.2 or (dur - last_dur) < 3.0 or peak < float(self._store.get("silence_threshold", 0.004)):
                continue
            last_dur = dur
            try:
                text = transcribe_audio(wav, self._store.config, prompt_hint=hint)
            except ProviderError as exc:
                if "429" in str(exc):
                    break  # Back off cleanly on rate limit instead of retrying in a loop
                continue
            except Exception:
                continue
            if not text or self._live_stop.is_set():
                continue
            if self._store.get("visual_triggers_enabled", True) and detect_visual_trigger(
                text, has_existing_table=self._last_table_spec is not None
            ):
                continue
            delta = self._compute_delta(self._live_typed, text)
            if delta:
                self._live_typed += delta
                insert_text_at_cursor(
                    delta,
                    method=str(self._store.get("insertion_method", "automatic")),
                    target_hwnd=self._target_hwnd,
                    return_focus=False,
                    preserve_clipboard=bool(self._store.get("preserve_clipboard", True)),
                    keep_in_history=bool(self._store.get("keep_in_clipboard_history", False)),
                )
                if self._store.get("live_words_preview", False):
                    self._emit("dictation", {"raw": text, "final": text})

    @staticmethod
    def _compute_delta(prev: str, curr: str) -> str:
        p, c = (prev or "").strip(), (curr or "").strip()
        if not c:
            return ""
        if not p:
            return c
        if c.lower().startswith(p.lower()):
            return c[len(p) :]
        pw, cw = p.split(), c.split()
        if len(cw) > len(pw):
            return " " + " ".join(cw[len(pw) :])
        return ""

    def _stop_dictation(self) -> None:
        if self._active_mode is None:
            return
        mode = self._active_mode
        self._active_mode = None
        self._live_stop.set()
        if self._tray:
            self._tray.set_recording(False)

        wav, duration, peak = self._recorder.stop()
        if not wav or duration < 0.25 or peak < float(self._store.get("silence_threshold", 0.004)):
            self._set_status("No speech detected — ready to dictate", "", "Ready")
            return

        self._processing = True
        self._set_status("Capturing complete — transcribing...", "working", "Transcribing")
        live_so_far = self._live_typed
        edit_sel = self._edit_sel
        hwnd, title, tkind = self._target_hwnd, self._target_title, self._target_kind
        process_started = time.monotonic()
        settle_target_sec = max(0.0, min(3.0, float(self._store.get("process_settle_ms", 1100) or 0) / 1000.0))

        def _worker() -> None:
            try:
                vocab = self._store.vocab_terms()
                user_name = str(self._store.get("user_name", "")).strip()
                hint_terms = ["Clango"]
                if user_name:
                    hint_terms.append(user_name)
                for term in vocab[:35]:
                    if term and term not in hint_terms:
                        hint_terms.append(term)
                ind_seed = self._dict.indian_prompt_seed()
                if user_name:
                    prompt_ctx = f"Speaker: {user_name}. Terms: {', '.join(hint_terms)}. Indian names: {ind_seed}."
                else:
                    prompt_ctx = f"Terms: {', '.join(hint_terms)}. Indian names: {ind_seed}."
                vocab_for_ai = ([user_name] + vocab) if user_name else vocab
                # Step 1: Full-utterance transcription (tracks exact Cloud vs Offline engine — never silent)
                raw, engine_used, fallback_reason = transcribe_audio_with_meta(
                    wav, self._store.config, prompt_hint=prompt_ctx
                )
                if not raw:
                    self._set_status("Ready to dictate", "", "Ready")
                    return

                # Surface an honest notice if user had an API key in Auto mode and Cloud fell back offline
                if fallback_reason and str(self._store.get("api_key", "")).strip():
                    self._emit("toast", {"msg": f"Cloud error -> Offline fallback: {fallback_reason}", "err": True})

                # Step 2: Format, polish, fix grammar/punctuation, and resolve Indian names before output
                self._set_status("Formatting & polishing...", "working", "Polishing")

                if edit_sel:
                    rewritten = edit_selected_text(edit_sel, raw, self._store.config, vocab_for_ai)
                    final = self._dict.apply_custom_casing(rewritten, vocab, user_name=user_name)
                    kind = "edit"
                    insert_txt = final
                elif self._store.get("visual_triggers_enabled", True) and (
                    trig := detect_visual_trigger(raw, has_existing_table=self._last_table_spec is not None)
                ):
                    vtype = "table" if trig == "table_update" else trig
                    res = self._build_visual_sync(
                        vtype, raw, is_update=(trig == "table_update"), insert_to_cursor=True, hwnd=hwnd, title=title, tkind=tkind, dur=duration
                    )
                    if res.get("ok"):
                        self._emit("visual", res)
                        self._set_status(f"Created {vtype}", "", "Ready")
                    else:
                        self._set_status(res.get("error", ""), "error", "Visual")
                        self._emit("toast", {"msg": res.get("error", ""), "err": True})
                    return
                elif mode == "hold" and live_so_far:
                    # ALWAYS replace the live draft in the active field with the EXACT polished text!
                    cleaned = cleanup_transcript(raw, self._store.config, vocab_for_ai)
                    final = self._dict.apply_custom_casing(cleaned, vocab, user_name=user_name)
                    if hwnd and final != live_so_far:
                        send_backspaces(len(live_so_far))
                        time.sleep(0.04)
                        insert_txt = final
                    else:
                        insert_txt = ""
                    kind = "live"
                else:
                    cleaned = cleanup_transcript(raw, self._store.config, vocab_for_ai)
                    final = self._dict.apply_custom_casing(cleaned, vocab, user_name=user_name)
                    insert_txt = final
                    kind = "dictation"

                # Step 3: Calm settle buffer so output never dumps abruptly before full formatting finishes
                elapsed_proc = time.monotonic() - process_started
                if elapsed_proc < settle_target_sec:
                    time.sleep(settle_target_sec - elapsed_proc)

                if final:
                    self._store.set("last_dictation", final)
                    self._store.save_config()
                if insert_txt:
                    # Hard safety guard: NEVER allow the user's secret API key to be pasted as dictation output!
                    secret_key = str(self._store.get("api_key", "")).strip()
                    if secret_key and secret_key in insert_txt:
                        insert_txt = insert_txt.replace(secret_key, "").strip()
                    # Keep a trailing blank space after every dictation so the next spoken/typed text stays separated
                    if insert_txt and not insert_txt.endswith((" ", "\n", "\t")):
                        insert_txt = insert_txt + " "
                    if insert_txt:
                        insert_text_at_cursor(
                            insert_txt,
                            method=str(self._store.get("insertion_method", "automatic")),
                            target_hwnd=hwnd,
                            return_focus=bool(self._store.get("return_to_original_field", False)),
                            preserve_clipboard=bool(self._store.get("preserve_clipboard", True)),
                            keep_in_history=bool(self._store.get("keep_in_clipboard_history", False)),
                        )
                if duration >= 20.0 and self._store.get("meetings_auto_save_notes", True) and final:
                    ts = f"[{time.strftime('%Y-%m-%d %H:%M')}]\n" if self._store.get("meetings_include_timestamps", True) else ""
                    self._store.create_doc("notes", f"Session {time.strftime('%H:%M')}", ts + final)

                entry = self._store.add_log(
                    kind=kind,
                    status="ok",
                    text=final,
                    raw_text=raw,
                    duration_sec=duration,
                    target_app=title,
                    engine=f"{engine_used}: {fallback_reason}" if fallback_reason else engine_used,
                )
                self._emit("dictation", {"raw": raw, "final": final, "engine": engine_used, "fallback_reason": fallback_reason, "log_entry": entry})
                self._set_status("Ready to dictate", "", "Ready")
            except ProviderError as exc:
                entry = self._store.add_log(kind="error", status="error", error=str(exc), duration_sec=duration, target_app=title)
                self._emit("runlog_add", entry)
                self._set_status(str(exc), "error", "Error")
                self._emit("toast", {"msg": str(exc), "err": True})
            except Exception as exc:
                entry = self._store.add_log(kind="error", status="error", error=str(exc), duration_sec=duration, target_app=title)
                self._emit("runlog_add", entry)
                self._set_status(str(exc), "error", "Error")
            finally:
                self._processing = False

        threading.Thread(target=_worker, daemon=True).start()

    def _trigger_visual_hotkey(self, mode: str) -> None:
        hwnd = get_foreground_hwnd()
        title, cls = get_window_info(hwnd)
        tkind = classify_target_app(title, cls)
        sel = read_selected_text(bool(self._store.get("preserve_clipboard", True)))
        src = sel.strip() or str(self._store.get("last_dictation", "")).strip()
        if not src:
            self._emit("toast", {"msg": "Select text or dictate first, then press F7–F10", "err": True})
            return
        res = self._build_visual_sync(mode, src, insert_to_cursor=True, hwnd=hwnd, title=title, tkind=tkind)
        if res.get("ok"):
            self._emit("visual", res)
            self._emit("toast", {"msg": f"Created & copied {res['type']}"})
        else:
            self._emit("toast", {"msg": res.get("error", ""), "err": True})

    def _build_visual_sync(
        self,
        visual_type: str,
        prompt: str,
        *,
        is_update: bool = False,
        insert_to_cursor: bool = False,
        hwnd: int = 0,
        title: str = "",
        tkind: str = "rich",
        dur: float = 0.0,
    ) -> dict[str, Any]:
        if visual_type == "auto":
            det = detect_visual_trigger(prompt, has_existing_table=self._last_table_spec is not None)
            if det == "pie" or ("%" in prompt or "percent" in prompt.lower()):
                visual_type = "pie"
            elif det in ("table", "table_update") or ("|" in prompt) or (prompt.count(",") >= 4):
                visual_type = "table"
            else:
                visual_type = "flowchart"

        existing = self._last_table_spec if (visual_type == "table" and is_update) else None
        spec = request_visual_json(visual_type, prompt, self._store.config, existing_table=existing)
        if not spec:
            if visual_type == "flowchart":
                spec = parse_flowchart_local(prompt)
            elif visual_type == "table":
                spec = parse_table_local(prompt, existing_table=existing)
            elif visual_type == "pie":
                spec = parse_pie_local(prompt)

        if not spec or spec.get("error") == "no_numbers":
            err = "Pie chart needs numeric values or percentages (e.g. 'Coding 50%, Design 30%, Testing 20%')."
            self._store.add_log(kind="visual", status="warning", visual_type=visual_type, text=err, source_prompt=prompt)
            return {"ok": False, "error": err}

        if visual_type == "table":
            self._last_table_spec = spec

        rendered = render_visual_result(
            visual_type,
            spec,
            flowchart_format=str(self._store.get("visual_default_flowchart_format", "mermaid")),
            table_format=str(self._store.get("visual_default_table_format", "markdown")),
            pie_format=str(self._store.get("visual_default_pie_format", "mermaid")),
            export_png=bool(self._store.get("visual_auto_export_png", True)),
        )
        if insert_to_cursor:
            text_out = rendered["code_alt"] if (
                (tkind == "spreadsheet" and visual_type == "table")
                or (tkind == "plain" and visual_type == "flowchart")
            ) else rendered["code"]
            insert_text_at_cursor(
                text_out,
                method="clipboard",
                target_hwnd=hwnd,
                return_focus=bool(self._store.get("return_to_original_field", False)),
                preserve_clipboard=bool(self._store.get("preserve_clipboard", True)),
            )
            if rendered["png_path"] and Path(rendered["png_path"]).exists() and tkind in ("rich", "browser"):
                set_clipboard_image(rendered["png_path"])

        entry = self._store.add_log(
            kind="visual",
            status="ok",
            visual_type=visual_type,
            visual_code=rendered["code"],
            text=rendered["title"],
            png_path=rendered["png_path"],
            source_prompt=prompt,
            target_app=title,
            duration_sec=dur,
        )
        rendered["ok"] = True
        rendered["log_entry"] = entry
        return rendered

    # ------------------------------------------------------------------
    # Public JS API methods (called from index.html)
    # ------------------------------------------------------------------
    def get_initial_state(self) -> dict[str, Any]:
        return {
            "config": self._store.config,
            "presets": PROVIDER_PRESETS,
            "devices": [[i, n] for i, n in list_input_devices()],
            "docs": self._store.docs,
            "words": self._store.words,
            "run_log": self._store.run_log[:100],
            "needs_setup": self._store.needs_setup(),
            "icon_data_url": _icon_data_url(),
            "dict_count": self._dict.count,
            "indian_count": self._dict.indian_name_count,
            "indian_breakdown": self._dict.indian_counts,
            "speech_agent": self.get_speech_agent_status(),
            "defaults": {
                "cleanup_prompt": DEFAULT_CLEANUP_PROMPT,
                "edit_prompt": DEFAULT_EDIT_PROMPT,
            },
        }

    def toggle_dictation(self) -> None:
        if self._active_mode is not None:
            self._stop_dictation()
        else:
            self._start_dictation("toggle")

    def paste_again(self) -> None:
        txt = str(self._store.get("last_dictation", "")).strip()
        if not txt:
            self._emit("toast", {"msg": "Nothing to paste yet", "err": True})
            return
        if not txt.endswith((" ", "\n")):
            txt = txt + " "
        insert_text_at_cursor(
            txt,
            method="automatic",
            preserve_clipboard=bool(self._store.get("preserve_clipboard", True)),
            keep_in_history=bool(self._store.get("keep_in_clipboard_history", False)),
        )
        self._emit("toast", {"msg": "Re-pasted last dictation"})

    def polish_preview(self, raw_text: str) -> dict[str, str]:
        vocab = self._store.vocab_terms()
        user_name = str(self._store.get("user_name", "")).strip()
        polished = cleanup_transcript(raw_text, self._store.config, vocab)
        polished = self._dict.apply_custom_casing(polished, vocab, user_name=user_name)
        enhanced = enhance_text(polished or raw_text, self._store.config, vocab)
        enhanced = self._dict.apply_custom_casing(enhanced, vocab, user_name=user_name)
        return {"polished": polished, "enhanced": enhanced}

    def enhance_only(self, text: str) -> dict[str, str]:
        vocab = self._store.vocab_terms()
        user_name = str(self._store.get("user_name", "")).strip()
        enhanced = enhance_text(text, self._store.config, vocab)
        enhanced = self._dict.apply_custom_casing(enhanced, vocab, user_name=user_name)
        return {"enhanced": enhanced}

    def set_hotkey_paused(self, paused: bool) -> bool:
        self._hotkeys.set_paused(bool(paused))
        return True

    def open_url(self, url: str) -> bool:
        try:
            target = str(url or "").strip()
            if target.startswith(("https://", "http://")):
                webbrowser.open(target)
                return True
        except Exception:
            pass
        return False

    def save_shortcut(self, key: str, value: str) -> dict[str, Any]:
        clean_val = str(value).strip()
        self._store.set(key, clean_val)
        self._store.save_config()
        self._register_hotkeys()
        hold_sc = str(self._store.get("shortcut_hold", "Ctrl+Shift+Space"))
        if self._store.get("show_recording_pill", True):
            self._floating_bar.set_shortcut_label(hold_sc)
        self._emit("shortcut_updated", {"key": key, "value": clean_val, "hold": hold_sc})
        return {"ok": True, "key": key, "value": clean_val, "hold": hold_sc}

    def read_clipboard(self) -> str:
        """Read Windows clipboard directly so Paste button in Setup Wizard & Settings always works."""
        return get_clipboard_text() or ""

    def generate_visual(self, visual_type: str, prompt: str) -> dict[str, Any]:
        return self._build_visual_sync(visual_type, prompt, insert_to_cursor=False)

    def set_config_key(self, key: str, value: Any) -> bool:
        self._store.set(key, value)
        self._store.save_config()
        if key == "theme" and self._store.get("show_recording_pill", True):
            self._floating_bar.set_theme(str(value))
        elif key == "pill_position" and self._store.get("show_recording_pill", True):
            self._floating_bar.set_position(str(value))
        return True

    def save_full_config(self, cfg: dict[str, Any]) -> bool:
        if isinstance(cfg, dict):
            self._store.config.update(cfg)
            sel_name = str(cfg.get("microphone_name", "System Default"))
            self._store.set("microphone_index", next((i for i, n in list_input_devices() if n == sel_name), None))
            self._store.save_config()
            self._register_hotkeys()
            hold_sc = str(self._store.get("shortcut_hold", "Ctrl+Shift+Space"))
            if self._store.get("show_recording_pill", True):
                self._floating_bar.set_shortcut_label(hold_sc)
            else:
                self._floating_bar.update(visible=False)
            _apply_native_win_style(
                self._hwnd,
                glass=bool(self._store.get("glass_ui_enabled", True)),
                opacity=float(self._store.get("glass_opacity", 0.96)),
            )
        return True

    def preview_glass(self, enabled: bool, opacity: float) -> None:
        _apply_native_win_style(self._hwnd, glass=bool(enabled), opacity=float(opacity))

    def test_key(self, cfg: dict[str, Any]) -> dict[str, Any]:
        ok, msg = test_connection(
            {
                "provider": cfg.get("provider", "groq"),
                "api_key": cfg.get("api_key", ""),
                "base_url": cfg.get("base_url", ""),
                "request_timeout_sec": 15,
            }
        )
        return {"ok": ok, "message": msg}

    def copy_text(self, text: str) -> bool:
        return set_clipboard_text(str(text), keep_in_history=True)

    def copy_image(self, path: str) -> bool:
        return set_clipboard_image(str(path))

    def open_path(self, path: str) -> None:
        try:
            if IS_WINDOWS:
                os.startfile(path)
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception:
            pass

    def open_folder(self, which: str) -> None:
        target = str(get_exports_dir()) if which == "exports" else str(self._store.base_dir)
        self.open_path(target)

    # Docs
    def get_docs(self) -> dict[str, Any]:
        return self._store.docs

    def create_doc(self, bucket: str, title: str, content: str) -> dict[str, Any]:
        return self._store.create_doc(bucket, title, content)

    def update_doc(self, bucket: str, doc_id: str, title: str, content: str) -> bool:
        self._store.update_doc(bucket, doc_id, title, content)
        return True

    def delete_doc(self, bucket: str, doc_id: str) -> bool:
        self._store.delete_doc(bucket, doc_id)
        return True

    # Log
    def clear_log(self) -> bool:
        self._store.clear_log()
        return True

    # Voice
    def list_mics(self) -> list[list[Any]]:
        return [[idx, name] for idx, name in list_input_devices()]

    def start_mic_test(self, mic_name: str) -> dict[str, Any]:
        idx = next((i for i, n in list_input_devices() if n == mic_name), None)
        ok, err = self._monitor.start(idx)
        return {"ok": ok, "error": err}

    def stop_mic_test(self) -> None:
        self._monitor.stop()

    def save_voice(self, mic_name: str, timeout_sec: int, chunk_sec: float) -> bool:
        idx = next((i for i, n in list_input_devices() if n == mic_name), None)
        self._store.set("microphone_name", mic_name)
        self._store.set("microphone_index", idx)
        self._store.set("audio_timeout_sec", max(10, int(timeout_sec)))
        self._store.set("live_chunk_sec", max(6.0, float(chunk_sec)))
        self._store.save_config()
        return True

    # Clango Intelligence (Offline Whisper Packs 1, 2 & 2M)
    def get_speech_agent_status(self) -> dict[str, Any]:
        try:
            from local_speech import get_speech_agent

            lang = str(self._store.get("language", "en") or "en")
            tier = str(self._store.get("offline_model_tier", "small") or "small")
            return get_speech_agent().get_status(lang, model_tier=tier)
        except Exception as exc:
            return {"runtime_available": False, "ready": False, "downloading": False, "progress": 0.0, "size_mb": 181.3, "error": str(exc)}

    def download_speech_pack(self, selection: str = "") -> dict[str, Any]:
        from local_speech import get_speech_agent

        sel = str(selection or self._store.get("language", "en") or "en").strip().lower()
        target_tier = "base" if sel == "base" else str(self._store.get("offline_model_tier", "small") or "small")
        target_lang = "en" if sel == "base" else sel
        agent = get_speech_agent()

        def _bg() -> None:
            try:
                agent.ensure_pack(
                    target_lang,
                    model_tier=target_tier,
                    on_progress=lambda pct, msg: self._emit(
                        "speech_pack_progress", {"progress": pct, "message": msg, "done": False, "ok": True}
                    ),
                )
                self._emit(
                    "speech_pack_progress",
                    {"progress": 1.0, "message": "Clango X model is ready offline!", "done": True, "ok": True, "status": agent.get_status(target_lang, model_tier=target_tier)},
                )
                self._emit("toast", {"msg": "Clango X model ready offline"})
            except Exception as exc:
                self._emit(
                    "speech_pack_progress",
                    {"progress": 0.0, "message": str(exc), "done": True, "ok": False},
                )
                self._emit("toast", {"msg": str(exc), "err": True})

        threading.Thread(target=_bg, daemon=True).start()
        return {"started": True}

    # Dictionary & Words
    def format_mode(self, raw_text: str, mode: str, recipient: str = "") -> dict[str, str]:
        vocab = self._store.vocab_terms()
        user_name = str(self._store.get("user_name", "")).strip()
        out = format_writing_mode(raw_text, mode, self._store.config, vocab, recipient=recipient)
        out = self._dict.apply_custom_casing(out, vocab, user_name=user_name)
        return {"text": out}

    def dict_check(self, word: str) -> dict[str, Any]:
        self._dict.ensure_loaded()
        found = self._dict.contains(word)
        return {
            "found": found,
            "indian_categories": self._dict.indian_name_categories(word),
            "prefixes": self._dict.prefix_search(word, 12) if found else [],
            "suggestions": [] if found else self._dict.suggest(word, 6),
        }

    def add_word(self, term: str, hint: str = "") -> dict[str, str]:
        return self._store.add_word(term, hint)

    def delete_word(self, word_id: str) -> bool:
        self._store.delete_word(word_id)
        return True


def main() -> None:
    set_windows_app_id()
    if not _ensure_single_instance():
        return
    bridge = ClangoBridge()
    html_path = get_resource_path("Windows", "ui", "index.html")
    if not html_path.exists():
        html_path = Path(__file__).resolve().parent / "ui" / "index.html"

    win = webview.create_window(
        APP_TITLE,
        url=html_path.as_uri(),
        js_api=bridge,
        width=1160,
        height=760,
        min_size=(940, 640),
        background_color="#05090C",
    )
    bridge._attach_window(win)
    win.events.loaded += bridge._on_loaded
    win.events.closing += bridge._on_closing

    icon_path = get_icon_ico_path() if IS_WINDOWS else get_icon_png_path()
    webview.start(
        gui="edgechromium" if IS_WINDOWS else None,
        icon=str(icon_path) if icon_path.exists() else None,
        debug=False,
    )


if __name__ == "__main__":
    main()
