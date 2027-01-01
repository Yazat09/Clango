# Clango v1.3

**Clango by Yajat Bhavsar** ([Yazat09/Clango](https://github.com/Yazat09/Clango))  
Professional, fast, **100% offline-bundled** cross-platform desktop voice dictation with **Solid-Color Neumorphism UI**, **Custom Theme Color Maker**, and pre-installed speech model + English & Indian names dictionaries — zero external downloads, zero API key required. Optional Groq / OpenAI cloud mode remains available inside **Settings → Providers**.

Zero Python, Node.js, or external runtime installations required by the end user.

---

## Download & Install (GitHub Release)

| File | Description |
|---|---|
| **`ClangoSetup.exe`** | **Recommended:** Single-file installer. Asks for your name, Groq API key (blank by default, with direct link + Test Key), and function-key shortcuts, installs Clango with Desktop & Start Menu shortcuts, and includes a built-in uninstaller registered in Windows **Settings → Apps → Installed apps**. |
| **`Clango.exe`** | Standalone portable executable — run directly from anywhere. |

To uninstall later, open Windows **Settings → Apps → Installed apps → Clango → Uninstall** (or run `Uninstall Clango.exe` inside the install folder). You can choose whether to keep or delete your saved settings in `%APPDATA%\Clango`.

---

## Key Features

- **Spatial Frost Glassmorphism + Custom Theme Color Maker:** Crisp frosted-glass UI (`backdrop-filter: blur(24px) saturate(180%)` with layered edge, contact, and lift shadows), 8 built-in themes (`Spatial Frost`, `Emerald Glass`, `Ocean Blue`, `Royal Violet`, `Amber Sunset`, `Rose Quartz`, `Minimal Mono`, `Light Frost`), plus live **Custom Theme Color Maker** pickers (Accent, Glass Surface, Ink) saved automatically.
- **Clango X2 (Bundled Offline Pro Engine):** Pre-installed on-device CPU speech model with native hotword biasing for Indian names, surnames, and custom vocabulary — **zero API key**, **zero internet**, and **zero `429` rate limits**.
- **Clango X1 & Clango X2M:** Optional lightweight fast English pack (**Clango X1**, ~57 MB) and multilingual Hindi/Marathi/Urdu pack (**Clango X2M**, ~181 MB).
- **Clango X3 (Optional Cloud Hybrid):** Optional Groq cloud key for AI grammar/format polish with automatic **Clango X2** offline fallback and a deliberate process-first settle buffer (~1.1s).
- **iOS & Android Mobile Apps + System Freeform Keyboard (`Mobile/`):** High-resolution iOS & Android mobile companion apps plus native system keyboards (`ClangoKeyboardService` on Android `InputMethodService`, `KeyboardViewController` on iOS `UIInputViewController`) for freeform dictation in every mobile app.
- **Optional Cloud AI Key (Groq / OpenAI / Custom):** Tucked cleanly inside an optional collapsed section if you ever want cloud Whisper or LLM polishing.
- **Bundled Dictionaries:** Pre-installed with a **complete English dictionary from A to Z** (`Resources/words_alpha.txt`) and **all four categorized Indian names files** (`Resources/indian_names/`: male first names, female first names, unisex first names, and Indian last names — an Indian names dictionary from A to Z), plus custom vocabulary in the **`Words`** tab.
- **Interactive Shortcut & Function-Key Editor:** Bind any key or combination (`1–4` keys or modifier-only) with live capture and **`Set`** confirmation, plus custom `F1`–`F12` AI macros.
- **Visuals Studio (Flowcharts, Tables, Pie Charts):** Turn speech or text into interactive SVG previews + high-DPI PNG exports (`F7` Flowchart, `F8` Table, `F9` Pie Chart, `F10` Auto-Detect).
- **Clipboard-Safe Insertion:** Types directly via Unicode `SendInput` (up to 400 chars) and verifies clipboard contents before any `Ctrl+V` — preventing stale clipboard values (like copied API keys) from ever leaking into output. Automatically appends a trailing space after each dictation.
- **Bring-Your-Own-Key Privacy:** Supports **Groq** (`whisper-large-v3-turbo` / `whisper-large-v3` + `llama-3.1-8b-instant` with automatic deprecation fallback), **OpenAI**, or any custom OpenAI-compatible URL. No subscriptions, no telemetry.

---

## Default Shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl + Shift + Space` | Hold-to-type (customizable) |
| `Ctrl + Alt + Space` | Hands-free toggle |
| `Ctrl + Alt + V` | Paste again |
| `F7` | Flowchart |
| `F8` | Table |
| `F9` | Pie chart |
| `F10` | Auto-detect visual |

---

## Automated Builds (GitHub Actions)

Every push to `main` builds all three platforms automatically (and pushing a `v*` tag attaches them to a GitHub Release):

| Platform | Workflow | Output |
|---|---|---|
| **Windows 10/11** | [build-windows.yml](.github/workflows/build-windows.yml) | `ClangoSetup.exe`, `Clango.exe` |
| **macOS** | [build-macos.yml](.github/workflows/build-macos.yml) | `Clango-v1.0-macOS.dmg`, `Clango-v1.0-macOS.zip` |
| **Linux (x86_64)** | [build-linux.yml](.github/workflows/build-linux.yml) | `Clango-v1.0-Linux-x86_64.tar.gz` |

> **Platform note:** Global system-wide hotkeys (`WH_KEYBOARD_LL`), `SendInput` cursor typing, and the native installer/uninstaller are Windows-specific right now. On macOS and Linux, the full Clango GUI, microphone capture, AI cleanup, dictionaries, Letters/Notes, and Visuals Studio work out of the box.

## Build From Source (Windows)

```powershell
.\build.ps1
```

Outputs both `dist\Clango.exe` and `dist\ClangoSetup.exe`.

---

## Privacy

Audio is captured locally and sent **only** to the transcription endpoint you configure. All config, custom vocabulary, Letters/Notes, Run logs, and exported PNGs stay locally under `%APPDATA%\Clango`.

## License

MIT License © 2026 **Yajat Bhavsar** (`Yazat09/Clango`)
