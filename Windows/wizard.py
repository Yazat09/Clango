"""Mandatory First-Run Setup Wizard for Clango (solid-color dark matte, zero gradients)."""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import ttk
from typing import Callable

from audio_engine import list_input_devices
from config import ConfigStore, PROVIDER_PRESETS
from providers import test_connection
from theme import (
    ACCENT,
    ACCENT_DEEP,
    BG_CARD,
    BG_INPUT,
    BG_PRIMARY,
    BG_SECONDARY,
    BORDER_EMERALD,
    BORDER_SUBTLE,
    DANGER,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    apply_dark_titlebar,
    font,
    get_icon_ico_path,
)
from widgets import Card, FlatButton, make_input, make_keycap


class SetupWizard(tk.Toplevel):
    """4-step First-Run Setup Wizard shown when config.json does not exist or API key is empty."""

    def __init__(self, parent: tk.Tk, store: ConfigStore, on_complete: Callable[[], None]) -> None:
        super().__init__(parent)
        self.store = store
        self.on_complete = on_complete
        self.step = 0

        self.title("Clango — Setup")
        self.configure(bg=BG_PRIMARY)
        self.geometry("680x560")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self._skip_for_now)

        ico = get_icon_ico_path()
        if ico.exists():
            try:
                self.iconbitmap(str(ico))
            except Exception:
                pass

        # Center on screen
        self.update_idletasks()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"+{(sw - 680) // 2}+{(sh - 560) // 2}")
        apply_dark_titlebar(
            self,
            glass=bool(store.get("glass_ui_enabled", True)),
            opacity=float(store.get("glass_opacity", 0.94)),
        )

        # State vars
        self.provider_var = tk.StringVar(value=str(store.get("provider", "groq")))
        self.api_key_var = tk.StringVar(value=str(store.get("api_key", "")))
        self.base_url_var = tk.StringVar(value=str(store.get("base_url", PROVIDER_PRESETS["groq"]["base_url"])))
        self.transcribe_model_var = tk.StringVar(
            value=str(store.get("transcription_model", PROVIDER_PRESETS["groq"]["transcription_model"]))
        )
        self.cleanup_model_var = tk.StringVar(
            value=str(store.get("cleanup_model", PROVIDER_PRESETS["groq"]["cleanup_model"]))
        )
        self.show_key_var = tk.BooleanVar(value=False)
        self.test_status_var = tk.StringVar(value="")
        self.test_color_var = tk.StringVar(value=TEXT_SECONDARY)

        self.hold_var = tk.StringVar(value=str(store.get("shortcut_hold", "Ctrl+Shift+Space")))
        self.toggle_var = tk.StringVar(value=str(store.get("shortcut_toggle", "Ctrl+Alt+Space")))
        self.devices = list_input_devices()
        self.mic_var = tk.StringVar(value=str(store.get("microphone_name", "System Default")))
        self.live_typing_var = tk.BooleanVar(value=bool(store.get("live_typing_while_holding", False)))
        self.preserve_clip_var = tk.BooleanVar(value=bool(store.get("preserve_clipboard", True)))

        # Configure dark ttk Combobox style
        style = ttk.Style(self)
        style.configure(
            "Clango.TCombobox",
            fieldbackground=BG_INPUT,
            background=BG_CARD,
            foreground=TEXT_PRIMARY,
            bordercolor=BORDER_SUBTLE,
            arrowcolor=ACCENT,
        )

        # Header
        header = tk.Frame(self, bg=BG_SECONDARY, padx=28, pady=18)
        header.pack(fill="x")
        tk.Label(header, text="clango", bg=BG_SECONDARY, fg=TEXT_PRIMARY, font=font(16, "bold")).pack(side="left")
        self.step_badge = tk.Label(header, text="Step 1 of 4", bg=BG_SECONDARY, fg=TEXT_SECONDARY, font=font(9, "bold"))
        self.step_badge.pack(side="right")

        # Solid step progress line
        self.prog_frame = tk.Frame(self, bg=BORDER_SUBTLE, height=3)
        self.prog_frame.pack(fill="x")
        self.prog_bar = tk.Frame(self.prog_frame, bg=ACCENT, height=3, width=170)
        self.prog_bar.place(x=0, y=0)

        # Content area
        self.body = tk.Frame(self, bg=BG_PRIMARY, padx=32, pady=24)
        self.body.pack(fill="both", expand=True)

        # Sticky footer bar
        tk.Frame(self, bg=BORDER_SUBTLE, height=1).pack(fill="x")
        footer = tk.Frame(self, bg=BG_SECONDARY, padx=28, pady=14)
        footer.pack(fill="x")

        self.back_btn = FlatButton(footer, "Back", command=self._prev_step, variant="secondary", bg_override=BG_CARD)
        self.back_btn.pack(side="left")

        self.next_btn = FlatButton(footer, "Continue", command=self._next_step, variant="primary", padx=20)
        self.next_btn.pack(side="right")

        self._render_step()

    def _clear_body(self) -> None:
        for child in self.body.winfo_children():
            child.destroy()

    def _render_step(self) -> None:
        self._clear_body()
        self.step_badge.configure(text=f"Step {self.step + 1} of 4")
        self.prog_bar.configure(width=int(680 * ((self.step + 1) / 4)))
        self.back_btn.set_enabled(self.step > 0)

        if self.step == 0:
            self.next_btn.configure(text="Get started")
            self._build_welcome()
        elif self.step == 1:
            self.next_btn.configure(text="Continue")
            self._build_provider()
        elif self.step == 2:
            self.next_btn.configure(text="Continue")
            self._build_preferences()
        else:
            self.next_btn.configure(text="Finish & Start Clango")
            self._build_finish()

    def _build_welcome(self) -> None:
        tk.Label(self.body, text="Welcome to Clango", bg=BG_PRIMARY, fg=TEXT_PRIMARY, font=font(22, "bold")).pack(
            anchor="w", pady=(8, 6)
        )
        tk.Label(
            self.body,
            text="Fast, private, bring-your-own-key voice dictation for Windows.",
            bg=BG_PRIMARY,
            fg=TEXT_SECONDARY,
            font=font(11),
        ).pack(anchor="w", pady=(0, 22))

        features = [
            ("Works everywhere", "Hold a global shortcut to dictate directly into browsers, Notepad, VS Code, Slack, Gmail, and terminals."),
            ("Zero external runtimes", "Standalone Windows executable — no Python, Node.js, or background servers required."),
            ("Bring your own API key", "Direct calls to Groq, OpenAI, or any OpenAI-compatible endpoint. No subscriptions, no telemetry."),
            ("Spoken visuals included", "Say \"make a flowchart\", \"make a table\", or \"make a pie chart\" — or press F7, F8, F9, F10."),
            ("Offline English dictionary", "Pre-installed dwyl/english-words dictionary (370k+ words) bundled directly inside Clango.exe."),
        ]
        card = Card(self.body, padx=20, pady=14)
        card.pack(fill="x")
        for idx, (title, desc) in enumerate(features):
            row = tk.Frame(card, bg=BG_CARD)
            row.pack(fill="x", pady=(0 if idx == 0 else 10, 0))
            tk.Frame(row, bg=ACCENT, width=4, height=34).pack(side="left", padx=(0, 14), anchor="n", pady=(3, 0))
            col = tk.Frame(row, bg=BG_CARD)
            col.pack(side="left", fill="x", expand=True)
            tk.Label(col, text=title, bg=BG_CARD, fg=TEXT_PRIMARY, font=font(10, "bold")).pack(anchor="w")
            tk.Label(col, text=desc, bg=BG_CARD, fg=TEXT_SECONDARY, font=font(9), wraplength=520, justify="left").pack(
                anchor="w", pady=(2, 0)
            )

        tk.Label(
            self.body,
            text="Your configuration is stored locally at %APPDATA%\\Clango\\config.json",
            bg=BG_PRIMARY,
            fg=TEXT_MUTED,
            font=font(8, mono=True),
        ).pack(anchor="w", pady=(20, 0))

    def _on_provider_change(self, _e=None) -> None:
        key = self.provider_var.get()
        preset = PROVIDER_PRESETS.get(key)
        if preset:
            self.base_url_var.set(preset["base_url"])
            self.transcribe_model_var.set(preset["transcription_model"])
            self.cleanup_model_var.set(preset["cleanup_model"])
        self.test_status_var.set("")

    def _build_provider(self) -> None:
        tk.Label(self.body, text="Provider & API Key", bg=BG_PRIMARY, fg=TEXT_PRIMARY, font=font(18, "bold")).pack(
            anchor="w", pady=(0, 4)
        )
        tk.Label(
            self.body,
            text="No API keys are hardcoded. Paste your own key below — Groq offers a fast free tier for Whisper.",
            bg=BG_PRIMARY,
            fg=TEXT_SECONDARY,
            font=font(9),
        ).pack(anchor="w", pady=(0, 16))

        card = Card(self.body, padx=20, pady=16)
        card.pack(fill="x")

        tk.Label(card, text="Provider", bg=BG_CARD, fg=TEXT_SECONDARY, font=font(9, "bold")).pack(anchor="w")
        cb = ttk.Combobox(
            card,
            textvariable=self.provider_var,
            values=["groq", "openai", "custom"],
            state="readonly",
            style="Clango.TCombobox",
            width=30,
        )
        cb.pack(anchor="w", pady=(4, 12))
        cb.bind("<<ComboboxSelected>>", self._on_provider_change)

        tk.Label(card, text="API Key (masked)", bg=BG_CARD, fg=TEXT_SECONDARY, font=font(9, "bold")).pack(anchor="w")
        key_row = tk.Frame(card, bg=BG_CARD)
        key_row.pack(fill="x", pady=(4, 12))
        self.key_entry = make_input(key_row, self.api_key_var, show="•", width=44, mono=True)
        self.key_entry.pack(side="left", fill="x", expand=True, ipady=5)

        def _toggle_show() -> None:
            self.show_key_var.set(not self.show_key_var.get())
            self.key_entry.configure(show="" if self.show_key_var.get() else "•")
            show_btn.configure(text="Hide" if self.show_key_var.get() else "Show")

        show_btn = FlatButton(key_row, "Show", command=_toggle_show, variant="secondary", padx=10, pady=5)
        show_btn.pack(side="left", padx=(8, 0))

        tk.Label(card, text="Base URL", bg=BG_CARD, fg=TEXT_SECONDARY, font=font(9, "bold")).pack(anchor="w")
        make_input(card, self.base_url_var, width=52, mono=True).pack(fill="x", pady=(4, 12), ipady=4)

        models_row = tk.Frame(card, bg=BG_CARD)
        models_row.pack(fill="x")
        left = tk.Frame(models_row, bg=BG_CARD)
        left.pack(side="left", fill="x", expand=True, padx=(0, 8))
        tk.Label(left, text="Transcription Model", bg=BG_CARD, fg=TEXT_SECONDARY, font=font(9, "bold")).pack(anchor="w")
        make_input(left, self.transcribe_model_var, width=26, mono=True).pack(fill="x", pady=(4, 0), ipady=4)

        right = tk.Frame(models_row, bg=BG_CARD)
        right.pack(side="left", fill="x", expand=True, padx=(8, 0))
        tk.Label(right, text="Cleanup / Visuals Model", bg=BG_CARD, fg=TEXT_SECONDARY, font=font(9, "bold")).pack(
            anchor="w"
        )
        make_input(right, self.cleanup_model_var, width=26, mono=True).pack(fill="x", pady=(4, 0), ipady=4)

        test_row = tk.Frame(self.body, bg=BG_PRIMARY)
        test_row.pack(fill="x", pady=(14, 0))
        FlatButton(test_row, "Test Key", command=self._test_key, variant="emerald_soft", padx=16, pady=7).pack(
            side="left"
        )
        self.test_lbl = tk.Label(
            test_row,
            textvariable=self.test_status_var,
            bg=BG_PRIMARY,
            fg=TEXT_SECONDARY,
            font=font(9),
            wraplength=450,
            justify="left",
        )
        self.test_lbl.pack(side="left", padx=(12, 0))

    def _test_key(self) -> None:
        self.test_status_var.set("Testing connection...")
        self.test_lbl.configure(fg=TEXT_SECONDARY)
        cfg = {
            "provider": self.provider_var.get(),
            "api_key": self.api_key_var.get().strip(),
            "base_url": self.base_url_var.get().strip(),
            "request_timeout_sec": 15,
        }

        def _worker() -> None:
            ok, msg = test_connection(cfg)
            self.after(0, lambda: self._show_test_result(ok, msg))

        threading.Thread(target=_worker, daemon=True).start()

    def _show_test_result(self, ok: bool, msg: str) -> None:
        self.test_status_var.set(msg)
        self.test_lbl.configure(fg=ACCENT if ok else DANGER)

    def _build_preferences(self) -> None:
        tk.Label(self.body, text="Preferences", bg=BG_PRIMARY, fg=TEXT_PRIMARY, font=font(18, "bold")).pack(
            anchor="w", pady=(0, 4)
        )
        tk.Label(
            self.body,
            text="Customize how Clango listens and injects text. You can change these anytime in Settings.",
            bg=BG_PRIMARY,
            fg=TEXT_SECONDARY,
            font=font(9),
        ).pack(anchor="w", pady=(0, 16))

        card = Card(self.body, padx=20, pady=16)
        card.pack(fill="x")

        row1 = tk.Frame(card, bg=BG_CARD)
        row1.pack(fill="x", pady=(0, 12))
        c1 = tk.Frame(row1, bg=BG_CARD)
        c1.pack(side="left", fill="x", expand=True, padx=(0, 8))
        tk.Label(c1, text="Hold-to-type Shortcut", bg=BG_CARD, fg=TEXT_SECONDARY, font=font(9, "bold")).pack(anchor="w")
        make_input(c1, self.hold_var, width=22, mono=True).pack(fill="x", pady=(4, 0), ipady=4)

        c2 = tk.Frame(row1, bg=BG_CARD)
        c2.pack(side="left", fill="x", expand=True, padx=(8, 0))
        tk.Label(c2, text="Hands-free Toggle Shortcut", bg=BG_CARD, fg=TEXT_SECONDARY, font=font(9, "bold")).pack(
            anchor="w"
        )
        make_input(c2, self.toggle_var, width=22, mono=True).pack(fill="x", pady=(4, 0), ipady=4)

        tk.Label(card, text="Microphone", bg=BG_CARD, fg=TEXT_SECONDARY, font=font(9, "bold")).pack(anchor="w")
        mic_names = [name for _, name in self.devices]
        mic_cb = ttk.Combobox(
            card, textvariable=self.mic_var, values=mic_names, state="readonly", style="Clango.TCombobox", width=48
        )
        mic_cb.pack(fill="x", pady=(4, 14))

        chk1 = tk.Checkbutton(
            card,
            text="Live free-form typing while holding the shortcut",
            variable=self.live_typing_var,
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            selectcolor=ACCENT_DEEP,
            activebackground=BG_CARD,
            activeforeground=TEXT_PRIMARY,
            font=font(10),
        )
        chk1.pack(anchor="w", pady=(0, 6))

        chk2 = tk.Checkbutton(
            card,
            text="Preserve clipboard after paste",
            variable=self.preserve_clip_var,
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            selectcolor=ACCENT_DEEP,
            activebackground=BG_CARD,
            activeforeground=TEXT_PRIMARY,
            font=font(10),
        )
        chk2.pack(anchor="w")

        hint = Card(self.body, bg=BG_SECONDARY, border=BORDER_EMERALD, padx=16, pady=12)
        hint.pack(fill="x", pady=(16, 0))
        tk.Label(hint, text="Visuals & Triggers hotkeys ready:", bg=BG_SECONDARY, fg=ACCENT, font=font(9, "bold")).pack(
            anchor="w"
        )
        krow = tk.Frame(hint, bg=BG_SECONDARY)
        krow.pack(anchor="w", pady=(6, 0))
        for k, lbl in [("F7", "Flowchart"), ("F8", "Table"), ("F9", "Pie chart"), ("F10", "Auto-detect")]:
            make_keycap(krow, k, accent=True).pack(side="left", padx=(0, 6))
            tk.Label(krow, text=lbl, bg=BG_SECONDARY, fg=TEXT_SECONDARY, font=font(9)).pack(side="left", padx=(0, 14))

    def _build_finish(self) -> None:
        tk.Label(self.body, text="You're all set", bg=BG_PRIMARY, fg=TEXT_PRIMARY, font=font(22, "bold")).pack(
            anchor="w", pady=(10, 6)
        )
        tk.Label(
            self.body,
            text="Clango will save your setup locally and run quietly in your Windows system tray.",
            bg=BG_PRIMARY,
            fg=TEXT_SECONDARY,
            font=font(10),
        ).pack(anchor="w", pady=(0, 20))

        card = Card(self.body, padx=20, pady=16)
        card.pack(fill="x")
        key_state = "Configured" if self.api_key_var.get().strip() else "Not set yet (can add in Settings -> Providers)"
        summary = [
            ("Provider", self.provider_var.get().upper()),
            ("API Key", key_state),
            ("Hold-to-type", self.hold_var.get()),
            ("Hands-free toggle", self.toggle_var.get()),
            ("Microphone", self.mic_var.get()),
            ("Live typing", "Enabled" if self.live_typing_var.get() else "Hold-and-release (polished)"),
            ("Preserve clipboard", "Yes" if self.preserve_clip_var.get() else "No"),
        ]
        for label, val in summary:
            r = tk.Frame(card, bg=BG_CARD)
            r.pack(fill="x", pady=4)
            tk.Label(r, text=label, bg=BG_CARD, fg=TEXT_SECONDARY, font=font(9, "bold"), width=18, anchor="w").pack(
                side="left"
            )
            tk.Label(r, text=val, bg=BG_CARD, fg=TEXT_PRIMARY, font=font(9, mono=True), anchor="w").pack(side="left")

        tk.Label(
            self.body,
            text="Tip: Close the main window anytime to keep Clango listening in the system tray.",
            bg=BG_PRIMARY,
            fg=TEXT_MUTED,
            font=font(9),
        ).pack(anchor="w", pady=(18, 0))

    def _prev_step(self) -> None:
        if self.step > 0:
            self.step -= 1
            self._render_step()

    def _next_step(self) -> None:
        if self.step < 3:
            self.step += 1
            self._render_step()
            return
        self._save_and_finish()

    def _save_and_finish(self) -> None:
        self.store.set("provider", self.provider_var.get().strip().lower())
        self.store.set("api_key", self.api_key_var.get().strip())
        self.store.set("base_url", self.base_url_var.get().strip())
        self.store.set("transcription_model", self.transcribe_model_var.get().strip())
        self.store.set("cleanup_model", self.cleanup_model_var.get().strip())
        self.store.set("shortcut_hold", self.hold_var.get().strip() or "Ctrl+Shift+Space")
        self.store.set("shortcut_toggle", self.toggle_var.get().strip() or "Ctrl+Alt+Space")
        self.store.set("live_typing_while_holding", bool(self.live_typing_var.get()))
        self.store.set("preserve_clipboard", bool(self.preserve_clip_var.get()))

        selected_name = self.mic_var.get()
        selected_idx = None
        for idx, name in self.devices:
            if name == selected_name:
                selected_idx = idx
                break
        self.store.set("microphone_name", selected_name)
        self.store.set("microphone_index", selected_idx)
        self.store.set("setup_completed", True)
        self.store.save_config()

        self.grab_release()
        self.destroy()
        self.on_complete()

    def _skip_for_now(self) -> None:
        self.store.set("setup_completed", True)
        self.store.save_config()
        self.grab_release()
        self.destroy()
        self.on_complete()
