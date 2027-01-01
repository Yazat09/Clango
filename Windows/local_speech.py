"""Clango X — offline neural speech recognition engine (no API key required).

Versions:
- Clango X1: Fast Offline English (~57 MiB, optional download, <1s).
- Clango X2: High-Accuracy Offline English (~181 MiB, bundled pre-installed default)
  with native neural hotword biasing for user names, Indian surnames/names, and Words.
- Clango X2M: Offline Multilingual (~181 MiB, optional download for Hindi / Marathi / Urdu).
"""

from __future__ import annotations

import hashlib
import io
import os
import re
import sys
import threading
import wave
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np
import requests

try:
    import certifi

    _VERIFY_SSL: str | bool = certifi.where()
except Exception:
    _VERIFY_SSL = True

from theme import get_appdata_dir, get_base_dir

# Register bundled DLL search directories for PyInstaller --onefile before importing native modules
if sys.platform == "win32" and hasattr(os, "add_dll_directory"):
    for _dll_dir in (get_base_dir(), get_base_dir() / "speech_native", Path(sys.executable).resolve().parent):
        try:
            if _dll_dir.exists():
                os.add_dll_directory(str(_dll_dir))
        except Exception:
            pass

# Verified Whisper GGUF packs (Whisper Small English is bundled inside Clango.exe — zero download!)
_PACK_DEFS: dict[str, dict[str, Any]] = {
    "base": {
        "file": "clango-whisper-base-en.bin",
        "label": "Clango X1 (Offline Fast English)",
        "lang": "en",
        "url": "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.en-q5_1.bin",
        "size": 59721011,
        "sha256": "4baf70dd0d7c4247ba2b81fafd9c01005ac77c2f9ef064e00dcf195d0e2fdd2f",
    },
    "en": {
        "file": "clango-whisper-small-en.bin",
        "label": "Clango X2 (Offline Pro English · Bundled)",
        "lang": "en",
        "url": "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.en-q5_1.bin",
        "size": 190098681,
        "sha256": "bfdff4894dcb76bbf647d56263ea2a96645423f1669176f4844a1bf8e478ad30",
    },
    "hi": {
        "file": "clango-whisper-small-multi.bin",
        "label": "Clango X2M (Multilingual · hi/mr/ur)",
        "lang": "",
        "url": "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small-q5_1.bin",
        "size": 190085487,
        "sha256": "ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb",
    },
}

_BRACKET_ARTIFACT_RE = re.compile(
    r"\[(?:BLANK_AUDIO|MUSIC|APPLAUSE|LAUGHTER|SILENCE|NOISE|INAUDIBLE)\]|"
    r"\((?:music|applause|laughter|sighs?|silence|buzzing|clicking)\)",
    flags=re.IGNORECASE,
)

_HALLUCINATION_RES = (
    re.compile(r"\b(?:patreon\.com|amara\.org|subtitles by|subscribe|thanks for watching)\b", re.IGNORECASE),
)


class SpeechAgentError(RuntimeError):
    """User-friendly error raised by Clango Intelligence."""


def get_models_dir() -> Path:
    d = get_appdata_dir() / "models"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _resolve_pack_key(language: str = "en", model_tier: str = "") -> str:
    low = (language or "en").strip().lower().split("-")[0]
    if low in ("hi", "mr", "ur", "auto"):
        return "hi" if low != "auto" else "en"
    if (model_tier or "").strip().lower() in ("1", "base", "fast"):
        return "base"
    return "en"


def _resolve_pack_file(key: str) -> Path:
    """Find a Whisper GGUF model — prefer bundled files inside the app/installer FIRST (zero download!)."""
    fname = _PACK_DEFS[key]["file"]
    base = get_base_dir()
    candidates = [
        base / "speech_models" / fname,
        Path(sys.executable).resolve().parent / "models" / fname,
        Path(__file__).resolve().parent.parent / "build" / "speech_models" / fname,
    ]
    for c in candidates:
        if c.exists() and c.stat().st_size > 1_000_000:
            return c
    return get_models_dir() / fname


def _wav_to_float32_array(wav_bytes: bytes) -> np.ndarray:
    """Decode WAV bytes into 16 kHz mono float32 numpy array [-1, 1]."""
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        rate = wf.getframerate()
        frames = wf.readframes(wf.getnframes())

    if sampwidth == 2:
        audio = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
    elif sampwidth == 4:
        audio = np.frombuffer(frames, dtype="<i4").astype(np.float32) / 2147483648.0
    elif sampwidth == 1:
        audio = (np.frombuffer(frames, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    else:
        raise SpeechAgentError(f"Unsupported audio sample width: {sampwidth * 8}-bit")

    if channels > 1:
        audio = audio.reshape(-1, channels).mean(axis=1)

    if rate != 16000 and audio.size > 0:
        new_len = max(1, int(round(audio.size * (16000.0 / rate))))
        x_old = np.linspace(0.0, 1.0, num=audio.size, endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=new_len, endpoint=False)
        audio = np.interp(x_new, x_old, audio).astype(np.float32)

    if audio.size > 0:
        audio = audio - float(np.mean(audio))
        peak = float(np.max(np.abs(audio)))
        if 0.005 < peak < 0.25:
            gain = min(2.2, 0.55 / peak)
            audio = np.clip(audio * gain, -0.90, 0.90)

    return np.ascontiguousarray(audio, dtype=np.float32)


class ClangoSpeechAgent:
    """Thread-safe offline OpenAI Whisper GGUF engine (zero API key, native prompt biasing)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._model_cls: Any = None
        self._loaded_models: dict[str, Any] = {}
        self._downloading: set[str] = set()
        self._progress: dict[str, float] = {}

    def _ensure_runtime(self) -> Any:
        if self._model_cls is not None:
            return self._model_cls
        try:
            from pywhispercpp.model import Model

            self._model_cls = Model
            return Model
        except Exception as exc:
            raise SpeechAgentError(f"Offline speech runtime unavailable: {exc}") from exc

    def is_runtime_available(self) -> bool:
        try:
            import importlib.util

            return importlib.util.find_spec("pywhispercpp") is not None
        except Exception:
            return False

    def is_pack_downloaded(self, language: str = "en", model_tier: str = "") -> bool:
        key = _resolve_pack_key(language, model_tier=model_tier)
        p = _resolve_pack_file(key)
        return p.exists() and p.stat().st_size > 1_000_000

    def get_status(self, language: str = "en", model_tier: str = "") -> dict[str, Any]:
        key = _resolve_pack_key(language, model_tier=model_tier)
        pack = _PACK_DEFS[key]
        runtime_ok = self.is_runtime_available()
        ready = runtime_ok and self.is_pack_downloaded(language, model_tier=model_tier)
        downloading = key in self._downloading
        total_mb = round(pack["size"] / (1024 * 1024), 1)
        return {
            "runtime_available": runtime_ok,
            "pack_key": key,
            "pack_label": pack["label"],
            "ready": ready,
            "downloading": downloading,
            "progress": round(self._progress.get(key, 0.0), 2),
            "size_mb": total_mb,
            "models_dir": str(get_models_dir()),
        }

    def _download_pack_file(
        self,
        key: str,
        on_progress: Optional[Callable[[float, str], None]] = None,
    ) -> Path:
        existing = _resolve_pack_file(key)
        if existing.exists() and existing.stat().st_size > 1_000_000:
            return existing
        info = _PACK_DEFS[key]
        dest = get_models_dir() / info["file"]

        self._downloading.add(key)
        tmp_out = dest.with_suffix(".tmp")
        try:
            if on_progress:
                on_progress(0.02, f"Downloading {info['label']}...")
            with requests.get(info["url"], stream=True, timeout=60, verify=_VERIFY_SSL) as resp:
                resp.raise_for_status()
                total = int(resp.headers.get("content-length") or info["size"] or 1)
                got = 0
                sha = hashlib.sha256()
                with tmp_out.open("wb") as fh:
                    for chunk in resp.iter_content(chunk_size=1024 * 512):
                        if not chunk:
                            continue
                        fh.write(chunk)
                        sha.update(chunk)
                        got += len(chunk)
                        frac = min(0.95, got / max(1, total))
                        self._progress[key] = frac
                        if on_progress:
                            on_progress(frac, f"Downloading {info['label']} ({int(frac * 100)}%)...")
            if info.get("sha256") and sha.hexdigest().lower() != info["sha256"].lower():
                raise SpeechAgentError(f"Checksum mismatch while downloading {info['label']}.")
            tmp_out.replace(dest)
            self._progress[key] = 1.0
            if on_progress:
                on_progress(1.0, "Clango Intelligence ready offline.")
            return dest
        except Exception as exc:
            if isinstance(exc, SpeechAgentError):
                raise
            raise SpeechAgentError(f"Download failed ({exc}). Connect to the internet once to fetch {info['label']}.") from exc
        finally:
            self._downloading.discard(key)
            tmp_out.unlink(missing_ok=True)

    def ensure_pack(
        self,
        language: str = "en",
        model_tier: str = "",
        on_progress: Optional[Callable[[float, str], None]] = None,
    ) -> str:
        key = _resolve_pack_key(language, model_tier=model_tier)
        if not self.is_runtime_available():
            raise SpeechAgentError("Offline Whisper runtime is missing in this build.")
        self._download_pack_file(key, on_progress=on_progress)
        return key

    def _get_model(self, pack_key: str) -> Any:
        if pack_key in self._loaded_models:
            return self._loaded_models[pack_key]
        ModelCls = self._ensure_runtime()
        model_path = _resolve_pack_file(pack_key)
        if not model_path.exists():
            raise SpeechAgentError(f"Offline speech pack '{pack_key}' is not installed yet.")
        threads = max(2, min(8, (os.cpu_count() or 4)))
        model = ModelCls(
            str(model_path),
            params_sampling_strategy=1,
            beam_search={"beam_size": 3, "patience": 1.0},
            n_threads=threads,
            print_progress=False,
            print_realtime=False,
            print_timestamps=False,
            redirect_whispercpp_logs_to=None,
            suppress_blank=True,
            suppress_nst=True,
        )
        self._loaded_models[pack_key] = model
        return model

    def prewarm_async(self, language: str = "en", model_tier: str = "") -> None:
        """Pre-load the bundled Whisper model in background at startup for instant dictation."""
        pack_key = _resolve_pack_key(language, model_tier=model_tier)
        if not self.is_runtime_available() or not self.is_pack_downloaded(language, model_tier=model_tier):
            return

        def _warm() -> None:
            try:
                with self._lock:
                    self._get_model(pack_key)
            except Exception:
                pass

        threading.Thread(target=_warm, daemon=True).start()

    def transcribe_wav(
        self,
        wav_bytes: bytes,
        language: str = "en",
        *,
        prompt_hint: str = "",
        model_tier: str = "",
        auto_download: bool = True,
        on_progress: Optional[Callable[[float, str], None]] = None,
    ) -> str:
        if not wav_bytes:
            return ""
        pack_key = _resolve_pack_key(language, model_tier=model_tier)
        if not self.is_pack_downloaded(language, model_tier=model_tier):
            if not auto_download:
                raise SpeechAgentError("Offline speech pack not downloaded yet. Click 'Download Pack' in Settings -> Providers.")
            self.ensure_pack(language, model_tier=model_tier, on_progress=on_progress)

        audio = _wav_to_float32_array(wav_bytes)
        if audio.size == 0:
            return ""
        rms = float(np.sqrt(np.mean(np.square(audio))))
        peak = float(np.max(np.abs(audio)))
        if rms < 0.0025 or peak < 0.008:
            return ""

        prompt_clean = (prompt_hint or "").strip()[:520]
        low_lang = (language or "en").strip().lower().split("-")[0]
        decode_kw: dict[str, Any] = {
            "n_threads": max(2, min(8, (os.cpu_count() or 4))),
            "initial_prompt": prompt_clean or None,
            "carry_initial_prompt": bool(prompt_clean),
            "no_context": not bool(prompt_clean),
            "no_speech_thold": 0.55,
            "temperature": 0.0,
            "suppress_blank": True,
            "suppress_nst": True,
        }
        if pack_key == "hi" and low_lang in ("hi", "mr", "ur"):
            decode_kw["language"] = low_lang

        with self._lock:
            model = self._get_model(pack_key)
            segments = model.transcribe(audio, **decode_kw)

        raw_parts = [str(getattr(seg, "text", "") or "").strip() for seg in (segments or ())]
        joined = " ".join(p for p in raw_parts if p).strip()
        joined = _BRACKET_ARTIFACT_RE.sub("", joined)
        joined = re.sub(r"\s{2,}", " ", joined).strip()
        if peak < 0.03 and any(r.search(joined) for r in _HALLUCINATION_RES):
            return ""
        return joined


_AGENT: Optional[ClangoSpeechAgent] = None


def get_speech_agent() -> ClangoSpeechAgent:
    global _AGENT
    if _AGENT is None:
        _AGENT = ClangoSpeechAgent()
    return _AGENT
