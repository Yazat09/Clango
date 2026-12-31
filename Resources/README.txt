Bundled fonts & icon sources for Clango
========================================
- AppIcon-Source.png      : Primary frameless emerald microphone emblem (1024x1024 RGBA)
- AppIcon-Dev-Source.png  : Development build deep-teal variant (1024x1024 RGBA)

Drop any open-license TTF/OTF fonts here (for example Inter or JetBrains Mono).
Clango's Windows/theme.py automatically loads bundled fonts via Windows
AddFontResourceExW (FR_PRIVATE) with PyInstaller _MEIPASS-safe path resolution,
and cleanly falls back to Segoe UI / Consolas on Windows 10/11.
