# Clango v1.1

**Clango by Yajat Bhavsar** ([Yazat09/Clango](https://github.com/Yazat09/Clango))  
Professional, fast, cross-platform desktop voice dictation with **Spatial Glass UI** and **Clango Speech Agent (Offline)** — zero API key or rate limits required.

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

- **Spatial Glass UI + 7 Live Themes:** Floating depth-layered Spatial Glass interface with specular rims, subtle 3D tilt, ambient depth lighting, and 7 themes (`Emerald Glass`, `Ocean Blue`, `Royal Violet`, `Amber Sunset`, `Rose Quartz`, `Minimal Mono`, `Light Frost`), plus a labeled top-right **`Theme`** picker and full-screen expanding **`What I said` → `Polished` + `Enhance`** workspace.
- **Clango Speech Agent (Built-in · Offline):** Fast on-device CPU speech engine (~32.5 MB one-time language pack) with **zero API key**, **zero `429` rate limits**, and **100% offline privacy** — plus automatic seamless fallback whenever cloud providers hit rate limits or lose internet.
- **2× Supersampled Dynamic Island Pill:** Non-focusable (`WS_EX_NOACTIVATE`) floating capsule pill showing your active shortcut, glowing status orb, and live equalizer bars. Closes cleanly when Clango exits.
- **AI Scrambled-Word Reconstruction & Smart Polish:** Turns jumbled speech, fillers, and self-corrections into clean, grammatically accurate, punctuated sentences (e.g., *"send the deck to Rohan sorry I mean Priya"* → *"Send the deck to Priya."*). Includes **Formal Letter**, **Informal Letter**, **Story Mode**, and spoken punctuation marks (`comma`, `full stop`, `question mark`, `exclamation mark`, `new line`, etc.).
- **Built-in Universal Offline Engine:** Runs on every Windows PC with zero downloads or GPU needed.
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
