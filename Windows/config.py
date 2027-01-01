"""Persistent configuration, run log, letters/notes, and custom vocabulary storage for Clango."""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from theme import get_appdata_dir

DEFAULT_CLEANUP_PROMPT = """You are Clango's intelligent AI dictation editor.
Analyze the user's raw speech — even if it is scrambled, jumbled, fragmented, out of order, or missing words — infer the speaker's true intended meaning, and reconstruct a completely natural, grammatically perfect, well-punctuated sentence or structured text.

Critical Rules:
1. SCRAMBLED / JUMBLED WORDS: If the input is a scramble of keywords, broken phrases, or out-of-order words, logically rearrange them and add natural connecting words (articles, prepositions, pronouns, auxiliaries) to form a crisp, meaningful sentence WITHOUT inventing unrelated facts.
   - "meeting tomorrow Priya 11 AM send deck" -> "Please send the deck to Priya for tomorrow's meeting at 11 AM."
   - "report project Friday review please feedback" -> "Please review the project report and share your feedback by Friday."
   - "yesterday bought laptop new fast very happy" -> "I bought a new laptop yesterday, and I'm very happy with how fast it is."
2. SELF-CORRECTIONS & RETRACTIONS: When the speaker corrects themselves mid-sentence, KEEP ONLY the final intended version and DROP the retracted part.
   - "schedule the review for Monday oh no wait cancel Monday move it to Wednesday" -> "Schedule the review for Wednesday."
   - "send the deck to Rohan sorry I mean Priya" -> "Send the deck to Priya."
   - "meet at 10 am actually make it 11 30 am tomorrow" -> "Meet at 11:30 AM tomorrow."
3. SPELLING, GRAMMAR & PUNCTUATION: Fix every spelling error, subject-verb issue, tense, contraction ("don't", "it's", "we're"), and homophone using context. Add accurate commas, periods, question marks, exclamation marks, and apostrophes.
4. STRUCTURED FORMATTING:
   - Multi-item tasks/steps/points -> clean numbered list (1) ...\\n2) ...) or bullet points (- ...).
   - Email/message cues ("hi <name> ... thanks <name>") -> greeting line, paragraph body, sign-off on separate lines.
   - Multiple distinct topics -> clean paragraphs separated by blank lines.
5. FILLER REMOVAL: Drop hesitation fillers ("um", "uh", "er", "ah", "hmm", "like", "you know", "basically", "I mean") unless meaningful.
6. SPOKEN PUNCTUATION: Honor explicit commands ("comma", "full stop", "period", "question mark", "exclamation mark", "colon", "semicolon", "new line", "new paragraph").
7. CUSTOM VOCABULARY & INDIAN NAMES: Preserve exact spellings and capitalization of custom vocabulary words and Indian names listed below.
8. OUTPUT: Return ONLY the final polished sentence or structured text. Do NOT wrap in quotes, explain changes, or add preambles."""

DEFAULT_EDIT_PROMPT = """You are Clango's text-editing assistant.
Apply the user's spoken instruction to the selected text and return ONLY the revised text.
- Preserve exact spellings of any custom vocabulary words provided.
- Do NOT add explanations, preambles, or surrounding quotes."""

DEFAULT_CONFIG: dict[str, Any] = {
    "version": "2.0.0",
    "user_name": "",
    "setup_completed": False,
    # v2.0.0: Bundled OpenAI Whisper Small offline (Clango Intelligence 2) requires ZERO API key.
    # Optional Groq Cloud key enables Clango Intelligence 3 (Whisper Large v3 + AI Polish) with automatic offline fallback.
    "provider": "groq",  # groq | openai | custom (optional)
    "speech_engine": "auto",  # auto (Cloud if key saved, else Whisper Small Offline) | local (Offline only) | cloud
    "offline_model_tier": "small",  # small (Clango Intelligence 2 bundled) | base (Clango Intelligence 1 fast)
    "api_key": "",
    "base_url": "https://api.groq.com/openai/v1",
    "transcription_model": "whisper-large-v3",
    "cleanup_model": "llama-3.1-8b-instant",
    "cleanup_engine": "llm",  # llm (uses optional key, automatic builtin fallback) | builtin
    "request_timeout_sec": 30,
    "enable_cleanup": True,
    "process_settle_ms": 1100,  # Capture -> transcribe -> format -> polish -> output (no premature scramble!)
    # Shortcuts
    "shortcut_hold": "Ctrl+Shift+Space",
    "shortcut_toggle": "Ctrl+Alt+Space",
    "shortcut_paste_again": "Ctrl+Alt+V",
    "shortcut_flowchart": "F7",
    "shortcut_table": "F8",
    "shortcut_pie": "F9",
    "shortcut_auto_visual": "F10",
    "custom_fn_keys": [
        {"id": "fn_f6", "key": "F6", "label": "Polish & Fix Grammar", "action": "ai_prompt", "prompt": "Polish this text into clear, well-punctuated English while resolving any self-corrections."},
    ],
    "toggle_global_scope": True,
    "fn_lock_aware": True,
    # Dictation behavior (hold-and-release default prevents Whisper 429 rate limits & maximizes accuracy!)
    "live_typing_while_holding": False,
    "live_words_preview": False,
    "show_recording_pill": True,
    "pill_position": "bottom-center",  # top-left | top-center | top-right | bottom-left | bottom-center | bottom-right
    "insertion_method": "automatic",  # automatic | clipboard | typing
    "return_to_original_field": False,
    "preserve_clipboard": True,
    "keep_in_clipboard_history": False,
    "edit_mode_enabled": True,
    "edit_mode_trigger": "automatic",  # automatic | win
    # Audio / Voice
    "microphone_name": "System Default",
    "microphone_index": None,
    "sample_rate": 16000,
    "audio_timeout_sec": 120,
    "live_chunk_sec": 6.0,
    "silence_threshold": 0.004,
    "rate_limit_safe_v1": True,
    # Visuals & Triggers
    "visual_triggers_enabled": True,
    "visual_auto_export_png": True,
    "visual_default_flowchart_format": "mermaid",  # mermaid | ascii
    "visual_default_table_format": "markdown",  # markdown | tsv
    "visual_default_pie_format": "mermaid",  # mermaid | summary
    # Meetings
    "meetings_auto_save_notes": True,
    "meetings_include_timestamps": True,
    "meetings_summary_prompt": "Summarize the meeting transcript with key decisions, action items (owner + due date), and open questions.",
    # Prompts
    "cleanup_prompt": DEFAULT_CLEANUP_PROMPT,
    "edit_prompt": DEFAULT_EDIT_PROMPT,
    # Advanced & Solid Neumorphism UI
    "theme": "cloud",  # cloud | obsidian | emerald | ocean | violet | amber | rose | mono | custom
    "custom_theme": {
        "accent": "#6D4AFF",
        "bg": "#E8ECF3",
        "ink": "#1C2130",
    },
    "glass_ui_enabled": False,
    "glass_opacity": 1.0,
    "language": "en",
    "minimize_to_tray_on_close": False,
    "last_dictation": "",
    "debug_logging": False,
}

PROVIDER_PRESETS: dict[str, dict[str, str]] = {
    "groq": {
        "label": "Groq",
        "base_url": "https://api.groq.com/openai/v1",
        "transcription_model": "whisper-large-v3",
        "cleanup_model": "llama-3.1-8b-instant",
    },
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "transcription_model": "whisper-1",
        "cleanup_model": "gpt-4o-mini",
    },
    "custom": {
        "label": "Custom OpenAI-Compatible URL",
        "base_url": "https://api.openai.com/v1",
        "transcription_model": "whisper-1",
        "cleanup_model": "gpt-4o-mini",
    },
}


def _read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        with path.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    tmp.replace(path)


class ConfigStore:
    """Manages config.json, words.json, run_log.json, and docs.json under %APPDATA%\\Clango."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = base_dir or get_appdata_dir()
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.config_path = self.base_dir / "config.json"
        self.words_path = self.base_dir / "words.json"
        self.log_path = self.base_dir / "run_log.json"
        self.docs_path = self.base_dir / "docs.json"

        self.config_existed = self.config_path.exists()
        self.config: dict[str, Any] = self._load_config()
        self.words: list[dict[str, str]] = self._load_words()
        self.run_log: list[dict[str, Any]] = self._load_run_log()
        self.docs: dict[str, list[dict[str, Any]]] = self._load_docs()

    def _load_config(self) -> dict[str, Any]:
        loaded = _read_json(self.config_path, {})
        merged = dict(DEFAULT_CONFIG)
        if isinstance(loaded, dict):
            merged.update(loaded)
        # Auto-heal deprecated/decommissioned Groq cleanup & speech models cleanly
        if str(merged.get("cleanup_model", "")).strip().lower() in (
            "gemma2-9b-it", "llama3-8b-8192", "llama3-70b-8192", "mixtral-8x7b-32768"
        ):
            merged["cleanup_model"] = "llama-3.1-8b-instant"
        if str(merged.get("transcription_model", "")).strip().lower() in (
            "distil-whisper-large-v3-en", "whisper-large-v3-distil"
        ):
            merged["transcription_model"] = "whisper-large-v3-turbo"
        # One-time migration: old installs saved live_typing_while_holding=True / tiny chunk interval,
        # which caused heavy Groq 429 rate-limit errors. Switch to 1-request-per-dictation safely.
        if isinstance(loaded, dict) and not loaded.get("rate_limit_safe_v1", False):
            merged["live_typing_while_holding"] = False
            merged["rate_limit_safe_v1"] = True
        # One-time v1.4.0 migration: enable Clango Intelligence 3 (auto) + process-first settle (no live scramble)
        if isinstance(loaded, dict) and not loaded.get("process_first_v14", False):
            merged["speech_engine"] = "auto"
            merged["cleanup_engine"] = "llm"
            merged["live_typing_while_holding"] = False
            merged["process_settle_ms"] = max(1000, int(merged.get("process_settle_ms", 1100) or 1100))
            merged["version"] = DEFAULT_CONFIG["version"]
            merged["v11_speech_restored"] = True
            merged["process_first_v14"] = True
        # One-time v2.0.0 migration: enable bundled Whisper Small offline engine cleanly (Groq remains optional)
        if isinstance(loaded, dict) and not loaded.get("v20_whisper_small", False):
            merged.setdefault("offline_model_tier", "small")
            if str(merged.get("speech_engine", "")).lower() == "cloud" and not str(merged.get("api_key", "")).strip():
                merged["speech_engine"] = "auto"
            merged["version"] = DEFAULT_CONFIG["version"]
            merged["v20_whisper_small"] = True
        try:
            merged["live_chunk_sec"] = max(6.0, float(merged.get("live_chunk_sec", 6.0) or 6.0))
        except Exception:
            merged["live_chunk_sec"] = 6.0
        return merged

    def save_config(self) -> None:
        _write_json(self.config_path, self.config)
        self.config_existed = True

    def get(self, key: str, default: Any = None) -> Any:
        return self.config.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self.config[key] = value

    def needs_setup(self) -> bool:
        """Return True on first launch when config.json is absent or setup has not completed (no API key required)."""
        if not self.config_existed:
            return True
        if not self.config.get("setup_completed", False):
            return True
        return False

    # --- Custom vocabulary ---
    def _load_words(self) -> list[dict[str, str]]:
        raw = _read_json(self.words_path, None)
        if isinstance(raw, list):
            return raw
        return [
            {"id": str(uuid.uuid4()), "term": "Clango", "hint": "App name"},
            {"id": str(uuid.uuid4()), "term": "Yazat09", "hint": "GitHub handle"},
            {"id": str(uuid.uuid4()), "term": "lakh", "hint": "Indian English unit (100,000)"},
            {"id": str(uuid.uuid4()), "term": "crore", "hint": "Indian English unit (10,000,000)"},
            {"id": str(uuid.uuid4()), "term": "prepone", "hint": "Indian English (move earlier)"},
        ]

    def save_words(self) -> None:
        _write_json(self.words_path, self.words)

    def add_word(self, term: str, hint: str = "") -> dict[str, str]:
        entry = {"id": str(uuid.uuid4()), "term": term.strip(), "hint": hint.strip()}
        self.words.append(entry)
        self.save_words()
        return entry

    def update_word(self, word_id: str, term: str, hint: str = "") -> None:
        for w in self.words:
            if w.get("id") == word_id:
                w["term"] = term.strip()
                w["hint"] = hint.strip()
                break
        self.save_words()

    def delete_word(self, word_id: str) -> None:
        self.words = [w for w in self.words if w.get("id") != word_id]
        self.save_words()

    def vocab_terms(self) -> list[str]:
        return [w["term"] for w in self.words if w.get("term")]

    # --- Run log ---
    def _load_run_log(self) -> list[dict[str, Any]]:
        raw = _read_json(self.log_path, [])
        return raw if isinstance(raw, list) else []

    def add_log(
        self,
        *,
        kind: str = "dictation",
        text: str = "",
        raw_text: str = "",
        duration_sec: float = 0.0,
        status: str = "ok",
        error: str = "",
        target_app: str = "",
        engine: str = "",
        visual_type: str = "",
        visual_code: str = "",
        png_path: str = "",
        source_prompt: str = "",
    ) -> dict[str, Any]:
        entry = {
            "id": str(uuid.uuid4()),
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "kind": kind,  # dictation | live | edit | visual | error | info
            "status": status,  # ok | error | warning
            "duration_sec": round(float(duration_sec), 2),
            "target_app": target_app,
            "engine": engine,
            "text": text,
            "raw_text": raw_text,
            "error": error,
            "visual_type": visual_type,
            "visual_code": visual_code,
            "png_path": png_path,
            "source_prompt": source_prompt,
        }
        self.run_log.insert(0, entry)
        if len(self.run_log) > 300:
            self.run_log = self.run_log[:300]
        _write_json(self.log_path, self.run_log)
        return entry

    def clear_log(self) -> None:
        self.run_log = []
        _write_json(self.log_path, self.run_log)

    # --- Letters & Notes ---
    def _load_docs(self) -> dict[str, list[dict[str, Any]]]:
        raw = _read_json(self.docs_path, None)
        if isinstance(raw, dict) and "letters" in raw and "notes" in raw:
            return raw
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        return {
            "letters": [
                {
                    "id": str(uuid.uuid4()),
                    "title": "Welcome letter",
                    "updated": now,
                    "content": (
                        "Hi there,\n\n"
                        "This is your distraction-free Letters workspace inside Clango. "
                        "Click anywhere in the editor and hold Ctrl + Shift + Space to dictate.\n\n"
                        "Say \"make a flowchart\", \"make a table\", or \"make a pie chart\" to insert structured visuals.\n"
                    ),
                }
            ],
            "notes": [
                {
                    "id": str(uuid.uuid4()),
                    "title": "Scratchpad",
                    "updated": now,
                    "content": (
                        "Quick dictation notes live here.\n\n"
                        "- Use F7 for a Flowchart, F8 for a Table, F9 for a Pie Chart, or F10 to auto-detect.\n"
                        "- All saves stay strictly local on your machine.\n"
                    ),
                }
            ],
        }

    def save_docs(self) -> None:
        _write_json(self.docs_path, self.docs)

    def create_doc(self, bucket: str, title: str = "Untitled", content: str = "") -> dict[str, Any]:
        doc = {
            "id": str(uuid.uuid4()),
            "title": title,
            "updated": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "content": content,
        }
        self.docs.setdefault(bucket, []).insert(0, doc)
        self.save_docs()
        return doc

    def update_doc(self, bucket: str, doc_id: str, title: str, content: str) -> None:
        for d in self.docs.get(bucket, []):
            if d.get("id") == doc_id:
                d["title"] = title
                d["content"] = content
                d["updated"] = datetime.now().strftime("%Y-%m-%d %H:%M")
                break
        self.save_docs()

    def delete_doc(self, bucket: str, doc_id: str) -> None:
        self.docs[bucket] = [d for d in self.docs.get(bucket, []) if d.get("id") != doc_id]
        self.save_docs()
