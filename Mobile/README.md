# Clango Mobile (iOS & Android + Freeform System Keyboard)

High-resolution mobile apps and system-wide Voice Dictation Keyboards for **iPhone / iPad** and **Android**, sharing the bundled **5,040 Indian names**, pan-India surname/first-name recovery, and complete English A–Z dictionary.

## Structure
- `Mobile/shared/clango-mobile.html` — Responsive high-DPI UI (`Home`, `Notes`, `Words`, `Log`, `Settings` with Dark/Cloud/Violet themes & `by Yajat Bhavsar` branding)
- `Mobile/android/` — Native Kotlin Android app + `ClangoKeyboardService` (`InputMethodService`) for freeform dictation inside any Android app
- `Mobile/ios/` — Native SwiftUI iOS app + `ClangoKeyboardExtension` (`UIInputViewController`) for freeform dictation inside any iPhone app

## Using the System Freeform Dictation Keyboard
- **Android (`Clango-v2.1-Android.apk`):**
  1. Install `Clango-v2.1-Android.apk` and open **Clango**, allow Microphone permission, and enter your name under **Settings → Your Name**.
  2. Tap **Enable ↗** on Home (or go to **Android Settings → System → Keyboard → On-screen keyboard**) and toggle on **Clango Voice Keyboard**.
  3. Switch keyboards in WhatsApp, Chrome, Gmail, or Notes and tap **🎙 Tap to Dictate (Clango X)** for clean formatted typing anywhere.
- **iOS (`Mobile/ios/` via Xcode / CI archive):**
  1. Open `Mobile/ios` (`xcodegen generate` → `ClangoMobile.xcodeproj`), select your Team/Signing in Xcode for `Clango` and `ClangoKeyboard`, and run on iPhone.
  2. In **iOS Settings → General → Keyboard → Keyboards → Add New Keyboard**, add **Clango** and enable **Allow Full Access** (required for microphone access).
  3. Switch via the Globe key `🌐` in Messages, WhatsApp, Safari, or Notes and tap **🎙 Tap to Dictate (Clango X)**.
