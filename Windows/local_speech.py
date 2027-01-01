"""Clango Intelligence Model — fast, private, offline CPU speech recognition engine.

Runs 100% locally with zero API keys and zero rate limits. Language packs download once
on demand into %APPDATA%\\Clango\\models (with SHA-256 verification) and run purely on CPU.
"""

from __future__ import annotations

import gzip
import hashlib
import importlib.util
import io
import os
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

# Verified speech packs (downloaded once on demand, cached under %APPDATA%\Clango\models)
_PACK_DEFS: dict[str, dict[str, Any]] = {
    "vad": {
        "file": "clango-vad.bin",
        "label": "Voice Activity Detector",
        "url": "https://raw.githubusercontent.com/dkaraush/tinyasr/c2e03f26442ab2e4b9e14c3919a85eede2f86d84/models/silero_vad.onnx.gz",
        "size": 1936861,
        "sha256": "4f4fd094f7d05a852d037c5c190c91fd2c0b87047f4f788da63ad7322e7fbc13",
    },
    "en": {
        "file": "clango-en-pack.bin",
        "label": "English / European Pack",
        "langs": ("en", "es", "it", "pt"),
        "url": "https://raw.githubusercontent.com/dkaraush/tinyasr/c2e03f26442ab2e4b9e14c3919a85eede2f86d84/models/en-es-it-pt.tzf.gz",
        "size": 32201841,
        "sha256": "7f2dcfcf16abd076769291aff538afa48ae08697c1ec69b90c7b9896f28b2e20",
    },
    "hi": {
        "file": "clango-hi-pack.bin",
        "label": "Hindi / Marathi / Urdu Pack",
        "langs": ("hi", "mr", "ur"),
        "url": "https://raw.githubusercontent.com/dkaraush/tinyasr/c2e03f26442ab2e4b9e14c3919a85eede2f86d84/models/hi-mr-ur.tzf.gz",
        "size": 31845599,
        "sha256": "5f537351717b1770462a9d5b5c073e02a8f861b7610afcf517f7b7127cff3840",
    },
}

_LANG_TO_PACK = {
    "en": "en",
    "auto": "en",
    "es": "en",
    "it": "en",
    "pt": "en",
    "hi": "hi",
    "mr": "hi",
    "ur": "hi",
}


class SpeechAgentError(RuntimeError):
    """User-friendly error raised by Clango Intelligence Model."""


def get_models_dir() -> Path:
    d = get_appdata_dir() / "models"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _resolve_pack_key(language: str = "en") -> str:
    low = (language or "en").strip().lower().split("-")[0]
    return _LANG_TO_PACK.get(low, "en")


def _resolve_pack_file(key: str) -> Path:
    """Find a speech pack file — prefer bundled files inside the app/installer FIRST (zero download!)."""
    fname = _PACK_DEFS[key]["file"]
    base = get_base_dir()
    candidates = [
        base / "speech_models" / fname,
        Path(sys.executable).resolve().parent / "models" / fname,
        Path(__file__).resolve().parent.parent / "build" / "speech_models" / fname,
        get_models_dir() / fname,
    ]
    for c in candidates:
        if c.exists() and c.stat().st_size > 10000:
            return c
    return get_models_dir() / fname


def _find_native_binary() -> Optional[Path]:
    """Locate the compiled Clango Speech Agent native extension without importing PyAV."""
    exts = (".pyd", ".so", ".dylib")
    base = get_base_dir()
    search_dirs = [
        base / "speech_native",
        base / "Resources" / "speech_native",
        Path(__file__).resolve().parent / "speech_native",
        Path(__file__).resolve().parent.parent / "Resources" / "speech_native",
    ]
    # Also support running straight from a dev virtualenv without copying the binary
    for sp in sys.path:
        if sp and "site-packages" in sp:
            search_dirs.append(Path(sp) / "tinyasr")
    for d in search_dirs:
        if not d.exists():
            continue
        for ext in exts:
            for candidate in sorted(d.glob(f"_native*{ext}")):
                if candidate.is_file():
                    return candidate
    return None


def _wav_to_float32_pcm16k(wav_bytes: bytes) -> bytes:
    """Decode WAV bytes into 16 kHz mono little-endian float32 PCM (pure stdlib + numpy)."""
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

    # Remove DC offset, apply gentle clipping-safe gain, and pad 0.35s silence for clean VAD/end-of-word decode
    if audio.size > 0:
        audio = audio - float(np.mean(audio))
        peak = float(np.max(np.abs(audio)))
        if 0.01 < peak < 0.35:
            gain = min(4.0, 0.70 / peak)
            audio = np.clip(audio * gain, -0.96, 0.96)
        pad = np.zeros(2400, dtype=np.float32)  # 0.15s extra guard at 16 kHz
        audio = np.concatenate([pad, audio, pad], axis=0)

    return np.ascontiguousarray(audio, dtype="<f4").tobytes()


class ClangoSpeechAgent:
    """Thread-safe offline speech agent wrapper (zero cloud API key, zero rate limits)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._native_mod: Any = None
        self._loaded_models: dict[str, Any] = {}
        self._downloading: set[str] = set()
        self._progress: dict[str, float] = {}

    def is_runtime_available(self) -> bool:
        return _find_native_binary() is not None

    def is_pack_downloaded(self, language: str = "en") -> bool:
        key = _resolve_pack_key(language)
        vad_p = _resolve_pack_file("vad")
        asr_p = _resolve_pack_file(key)
        return vad_p.exists() and vad_p.stat().st_size > 10000 and asr_p.exists() and asr_p.stat().st_size > 10000

    def get_status(self, language: str = "en") -> dict[str, Any]:
        key = _resolve_pack_key(language)
        pack = _PACK_DEFS[key]
        runtime_ok = self.is_runtime_available()
        ready = runtime_ok and self.is_pack_downloaded(key)
        downloading = key in self._downloading or "vad" in self._downloading
        total_mb = round((_PACK_DEFS["vad"]["size"] + pack["size"]) / (1024 * 1024), 1)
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

    def _load_native_mod(self) -> Any:
        if self._native_mod is not None:
            return self._native_mod
        bin_path = _find_native_binary()
        if not bin_path:
            raise SpeechAgentError("Clango Intelligence Model runtime is missing in this build.")
        spec = importlib.util.spec_from_file_location("_native", str(bin_path))
        if spec is None or spec.loader is None:
            raise SpeechAgentError("Could not initialize Clango Intelligence Model runtime.")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self._native_mod = mod
        return mod

    def _download_pack_file(
        self,
        key: str,
        on_progress: Optional[Callable[[float, str], None]] = None,
    ) -> Path:
        existing = _resolve_pack_file(key)
        if existing.exists() and existing.stat().st_size > 10000:
            return existing
        info = _PACK_DEFS[key]
        dest = get_models_dir() / info["file"]

        self._downloading.add(key)
        tmp_gz = dest.with_suffix(".gz.tmp")
        tmp_out = dest.with_suffix(".tmp")
        try:
            if on_progress:
                on_progress(0.02, f"Downloading Clango Intelligence Model ({info['label']})...")
            with requests.get(info["url"], stream=True, timeout=60, verify=_VERIFY_SSL) as resp:
                resp.raise_for_status()
                total = int(resp.headers.get("content-length") or info["size"] or 1)
                done = 0
                h = hashlib.sha256()
                with tmp_gz.open("wb") as fh:
                    for chunk in resp.iter_content(chunk_size=131072):
                        if not chunk:
                            continue
                        fh.write(chunk)
                        h.update(chunk)
                        done += len(chunk)
                        pct = min(0.95, done / max(1, total))
                        self._progress[key] = pct
                        if on_progress:
                            on_progress(pct, f"Downloading {info['label']} ({int(pct * 100)}%)...")

            if h.hexdigest().lower() != info["sha256"].lower():
                raise SpeechAgentError(f"Checksum mismatch for {info['label']}. Please retry.")

            if on_progress:
                on_progress(0.97, f"Unpacking {info['label']}...")
            with gzip.open(tmp_gz, "rb") as gz, tmp_out.open("wb") as out:
                while True:
                    buf = gz.read(262144)
                    if not buf:
                        break
                    out.write(buf)
            tmp_out.replace(dest)
            self._progress[key] = 1.0
            if on_progress:
                on_progress(1.0, "Clango Intelligence Model ready offline.")
            return dest
        except Exception as exc:
            if isinstance(exc, SpeechAgentError):
                raise
            raise SpeechAgentError(f"Could not download offline speech pack ({info['label']}): {exc}") from exc
        finally:
            self._downloading.discard(key)
            for p in (tmp_gz, tmp_out):
                try:
                    if p.exists():
                        p.unlink()
                except Exception:
                    pass

    def ensure_pack(
        self,
        language: str = "en",
        on_progress: Optional[Callable[[float, str], None]] = None,
    ) -> str:
        key = _resolve_pack_key(language)
        if not self.is_runtime_available():
            raise SpeechAgentError("Clango Intelligence Model runtime is not available on this build.")
        self._download_pack_file("vad", on_progress=on_progress)
        self._download_pack_file(key, on_progress=on_progress)
        return key

    def _get_model(self, pack_key: str) -> Any:
        if pack_key in self._loaded_models:
            return self._loaded_models[pack_key]
        mod = self._load_native_mod()
        vad_bytes = _resolve_pack_file("vad").read_bytes()
        asr_bytes = _resolve_pack_file(pack_key).read_bytes()
        threads = max(1, min(4, (os.cpu_count() or 2)))
        model = mod.NativeModel(asr_bytes, vad_bytes, threads)
        self._loaded_models[pack_key] = model
        return model

    def prewarm_async(self, language: str = "en") -> None:
        """Load the cached model pack in the background at launch for instant first dictation."""
        pack_key = _resolve_pack_key(language)
        if not self.is_runtime_available() or not self.is_pack_downloaded(pack_key):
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
        auto_download: bool = True,
        on_progress: Optional[Callable[[float, str], None]] = None,
    ) -> str:
        if not wav_bytes:
            return ""
        pack_key = _resolve_pack_key(language)
        if not self.is_pack_downloaded(pack_key):
            if not auto_download:
                raise SpeechAgentError("Offline speech pack not downloaded yet. Click 'Download Speech Pack' in Settings -> Providers.")
            self.ensure_pack(pack_key, on_progress=on_progress)

        lang_code = (language or "en").strip().lower().split("-")[0]
        if lang_code not in _PACK_DEFS[pack_key]["langs"]:
            lang_code = _PACK_DEFS[pack_key]["langs"][0]

        pcm = _wav_to_float32_pcm16k(wav_bytes)
        if not pcm:
            return ""

        # Feed clean 1-second float32 chunks matching the runtime's streaming buffer expectations
        chunk_bytes = 16000 * 4
        chunks = [pcm[i : i + chunk_bytes] for i in range(0, len(pcm), chunk_bytes)]
        with self._lock:
            model = self._get_model(pack_key)
            pieces = model.transcribe(iter(chunks), [lang_code], None)

        out_words: list[str] = []
        for piece in pieces or ():
            # piece is (lang_code, [(word_text, start, end), ...])
            words = piece[1] if len(piece) > 1 else ()
            for w in words:
                txt = str(w[0] if isinstance(w, (tuple, list)) else w).strip()
                if txt:
                    out_words.append(txt)
        return " ".join(out_words).strip()


_AGENT: Optional[ClangoSpeechAgent] = None


def get_speech_agent() -> ClangoSpeechAgent:
    global _AGENT
    if _AGENT is None:
        _AGENT = ClangoSpeechAgent()
    return _AGENT
