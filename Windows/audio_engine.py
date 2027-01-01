"""Local microphone capture, device enumeration, RMS level metering, and WAV encoding."""

from __future__ import annotations

import io
import threading
import time
import wave
from typing import Callable, Optional

import numpy as np

try:
    import sounddevice as sd
except Exception as exc:  # pragma: no cover
    sd = None
    _SD_IMPORT_ERROR = str(exc)
else:
    _SD_IMPORT_ERROR = ""


def friendly_mic_error(exc: Exception | str) -> str:
    msg = str(exc)
    low = msg.lower()
    if any(k in low for k in ("permission", "access denied", "denied", "privacy", "0x80070005")):
        return (
            "Microphone access is blocked. Open Windows Settings -> Privacy & security -> "
            "Microphone and allow desktop apps to access your microphone."
        )
    if any(k in low for k in ("no input device", "invalid device", "no default input", "-9996", "-9998")):
        return "No working microphone was detected. Connect a microphone and select it in the Voice tab."
    if "-9999" in low or "unanticipated host error" in low:
        return (
            "Windows audio could not open the selected microphone. Make sure another app isn't "
            "exclusively using it, and verify Windows Microphone Privacy permissions."
        )
    return f"Microphone error: {msg}"


def _hostapi_priority(dev_hostapi_name: str) -> int:
    low = (dev_hostapi_name or "").lower()
    if "wasapi" in low:
        return 0
    if "directsound" in low:
        return 1
    if "wdm" in low:
        return 2
    return 3  # MME last (lowest quality internal resampler)


def _best_default_input_index() -> Optional[int]:
    """Pick the cleanest Windows input device (prefer WASAPI / DirectSound over legacy MME)."""
    if sd is None:
        return None
    try:
        hostapis = sd.query_hostapis()
        raw = sd.query_devices()
        try:
            default_in = sd.default.device[0]
        except Exception:
            default_in = None
        default_name = ""
        if default_in is not None and 0 <= int(default_in) < len(raw):
            default_name = str(raw[int(default_in)].get("name", "")).strip().lower()
        # Match MME's truncated 31-char name against full WASAPI/DirectSound names!
        prefix = default_name[:18] if default_name else ""
        candidates: list[tuple[int, int, int]] = []
        for idx, dev in enumerate(raw):
            if int(dev.get("max_input_channels", 0)) <= 0:
                continue
            name = str(dev.get("name", "")).strip().lower()
            if "sound mapper" in name or "primary sound capture" in name:
                continue
            ha_idx = int(dev.get("hostapi", 0))
            ha_name = str(hostapis[ha_idx].get("name", "")) if 0 <= ha_idx < len(hostapis) else ""
            name_match = 0 if (prefix and name.startswith(prefix)) else 1
            candidates.append((name_match, _hostapi_priority(ha_name), idx))
        if candidates:
            candidates.sort()
            return candidates[0][2]
    except Exception:
        pass
    return None


def _resample_to_16k(audio: np.ndarray, src_rate: int, dst_rate: int = 16000) -> np.ndarray:
    """High-quality anti-aliased resampling to 16 kHz mono float32 (no MME distortion!)."""
    if audio.size == 0 or src_rate == dst_rate:
        return audio.astype(np.float32, copy=False)
    # Apply gentle low-pass windowed-sinc filter before downsampling to prevent aliasing!
    if src_rate > dst_rate:
        cutoff = 0.45 * (dst_rate / float(src_rate))  # slightly below Nyquist
        num_taps = 63
        mid = num_taps // 2
        n = np.arange(num_taps) - mid
        h = np.sinc(2.0 * cutoff * n) * np.blackman(num_taps)
        h = h / np.sum(h)
        audio = np.convolve(audio, h.astype(np.float32), mode="same")
    new_len = max(1, int(round(audio.size * (dst_rate / float(src_rate)))))
    x_old = np.linspace(0.0, 1.0, num=audio.size, endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=new_len, endpoint=False)
    return np.interp(x_new, x_old, audio).astype(np.float32)


def list_input_devices() -> list[tuple[Optional[int], str]]:
    """Return list of (device_index, display_name) preferring WASAPI / DirectSound over MME."""
    devices: list[tuple[Optional[int], str]] = [(None, "System Default")]
    if sd is None:
        return devices
    try:
        hostapis = sd.query_hostapis()
        raw = sd.query_devices()
        ranked: list[tuple[int, int, str]] = []
        for idx, dev in enumerate(raw):
            if int(dev.get("max_input_channels", 0)) <= 0:
                continue
            name = str(dev.get("name", f"Device {idx}")).strip()
            low = name.lower()
            if "sound mapper" in low or "primary sound capture" in low:
                continue
            ha_idx = int(dev.get("hostapi", 0))
            ha_name = str(hostapis[ha_idx].get("name", "")) if 0 <= ha_idx < len(hostapis) else ""
            ranked.append((_hostapi_priority(ha_name), idx, name))
        ranked.sort()
        seen_prefixes: set[str] = set()
        for _prio, idx, name in ranked:
            key = name.lower()[:22]
            if key in seen_prefixes:
                continue
            seen_prefixes.add(key)
            devices.append((idx, name))
    except Exception:
        pass
    return devices


def pcm_to_wav_bytes(audio_float32: np.ndarray, sample_rate: int = 16000, pad_silence_sec: float = 0.0) -> bytes:
    """Encode mono float32 numpy array [-1, 1] into 16-bit PCM WAV bytes with optional silence padding."""
    if audio_float32.size == 0:
        return b""
    samples = audio_float32.reshape(-1).astype(np.float32, copy=False)
    if pad_silence_sec > 0:
        pad_n = max(0, int(round(pad_silence_sec * sample_rate)))
        if pad_n > 0:
            z = np.zeros(pad_n, dtype=np.float32)
            samples = np.concatenate([z, samples, z], axis=0)
    clipped = np.clip(samples, -1.0, 1.0)
    int16 = (clipped * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(int16.tobytes())
    return buf.getvalue()


class AudioRecorder:
    """Thread-safe local microphone recorder supporting live chunk reads and input metering."""

    def __init__(self, sample_rate: int = 16000) -> None:
        self.sample_rate = sample_rate
        self._capture_rate = 16000
        self._lock = threading.Lock()
        self._frames: list[np.ndarray] = []
        self._stream: Optional[object] = None
        self._recording = False
        self._started_at = 0.0
        self._level = 0.0
        self._device_index: Optional[int] = None
        self._max_duration = 120.0
        self._timeout_cb: Optional[Callable[[], None]] = None
        self._timeout_timer: Optional[threading.Timer] = None

    @property
    def is_recording(self) -> bool:
        return self._recording

    @property
    def level(self) -> float:
        return self._level

    @property
    def elapsed_sec(self) -> float:
        if not self._recording:
            return 0.0
        return max(0.0, time.monotonic() - self._started_at)

    def _callback(self, indata, frames, time_info, status) -> None:  # noqa: ARG002
        if getattr(indata, "ndim", 1) > 1 and indata.shape[1] > 1:
            chunk = np.mean(indata, axis=1, dtype=np.float32).copy()
        else:
            chunk = np.array(indata[:, 0], dtype=np.float32, copy=True)
        rms = float(np.sqrt(np.mean(np.square(chunk)))) if chunk.size else 0.0
        # Normalize gently for UI meter visibility
        norm = min(1.0, rms * 8.5)
        with self._lock:
            self._level = norm
            if self._recording:
                self._frames.append(chunk)

    def start(
        self,
        device_index: Optional[int] = None,
        sample_rate: int = 16000,
        max_duration_sec: float = 120.0,
        on_timeout: Optional[Callable[[], None]] = None,
    ) -> tuple[bool, str]:
        if sd is None:
            return False, f"Audio library unavailable: {_SD_IMPORT_ERROR}"
        if self._recording:
            return True, ""

        self.sample_rate = int(sample_rate or 16000)
        self._device_index = device_index
        self._max_duration = max(5.0, float(max_duration_sec or 120.0))
        self._timeout_cb = on_timeout

        with self._lock:
            self._frames = []
            self._level = 0.0

        # When using System Default, try Windows' native 16 kHz beamformed stream FIRST (matching v1.1.0)
        # so Microphone Array DSP / noise suppression / AGC remain active instead of raw 1-capsule WASAPI.
        open_attempts: list[tuple[Optional[int], int, int]] = []
        if device_index is None:
            open_attempts.append((None, self.sample_rate, 1))
        else:
            try:
                dev_info = sd.query_devices(device_index)
                max_ch = max(1, min(2, int(dev_info.get("max_input_channels", 1) or 1)))
                native_sr = int(round(float(dev_info.get("default_samplerate", 48000) or 48000)))
                open_attempts.append((device_index, self.sample_rate, 1))
                if (native_sr, max_ch) != (self.sample_rate, 1):
                    open_attempts.append((device_index, native_sr, max_ch))
            except Exception:
                open_attempts.append((device_index, self.sample_rate, 1))
        best_idx = _best_default_input_index()
        if best_idx is not None:
            try:
                b_info = sd.query_devices(best_idx)
                b_ch = max(1, min(2, int(b_info.get("max_input_channels", 1) or 1)))
                b_sr = int(round(float(b_info.get("default_samplerate", 48000) or 48000)))
                open_attempts.append((best_idx, b_sr, b_ch))
            except Exception:
                open_attempts.append((best_idx, 48000, 1))

        last_exc: Optional[Exception] = None
        self._stream = None
        for dev_i, sr, ch_cnt in open_attempts:
            try:
                self._capture_rate = sr
                stream = sd.InputStream(
                    samplerate=sr,
                    channels=ch_cnt,
                    dtype="float32",
                    device=dev_i,
                    blocksize=max(512, int(round(sr * 0.032))),
                    callback=self._callback,
                )
                stream.start()
                self._stream = stream
                self._device_index = dev_i
                break
            except Exception as exc:
                last_exc = exc
                self._stream = None
        if self._stream is None:
            return False, friendly_mic_error(last_exc or "Could not open microphone")

        self._recording = True
        self._started_at = time.monotonic()

        if self._timeout_timer:
            self._timeout_timer.cancel()
        if self._timeout_cb:
            self._timeout_timer = threading.Timer(self._max_duration, self._handle_timeout)
            self._timeout_timer.daemon = True
            self._timeout_timer.start()
        return True, ""

    def _handle_timeout(self) -> None:
        if self._recording and self._timeout_cb:
            self._timeout_cb()

    def get_snapshot_wav(self) -> tuple[bytes, float, float]:
        """Return (wav_bytes, duration_sec, peak_rms) of audio captured so far without stopping."""
        with self._lock:
            if not self._frames:
                return b"", 0.0, 0.0
            combined = np.concatenate(self._frames, axis=0)
        combined = _resample_to_16k(combined, self._capture_rate, 16000)
        duration = combined.size / 16000.0
        peak = float(np.max(np.abs(combined))) if combined.size else 0.0
        return pcm_to_wav_bytes(combined, 16000, pad_silence_sec=0.25), duration, peak

    def stop(self) -> tuple[bytes, float, float]:
        """Stop recording (with 0.30s post-roll so final syllables never clip) and return clean 16 kHz WAV."""
        if self._timeout_timer:
            self._timeout_timer.cancel()
            self._timeout_timer = None

        # Generous post-roll captures trailing syllables cleanly before processing starts
        if self._recording and self._stream is not None:
            time.sleep(0.30)

        self._recording = False
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass

        with self._lock:
            frames = self._frames
            self._frames = []
            self._level = 0.0

        if not frames:
            return b"", 0.0, 0.0

        combined = np.concatenate(frames, axis=0)
        combined = _resample_to_16k(combined, self._capture_rate, 16000)
        duration = combined.size / 16000.0
        peak = float(np.max(np.abs(combined))) if combined.size else 0.0
        # Pad 0.35s leading/trailing silence so VAD & speech models decode first/last consonants cleanly
        return pcm_to_wav_bytes(combined, 16000, pad_silence_sec=0.35), duration, peak


class InputLevelMonitor:
    """Lightweight temporary mic level monitor for the Voice tab."""

    def __init__(self) -> None:
        self._stream = None
        self._level = 0.0
        self._running = False

    @property
    def level(self) -> float:
        return self._level

    @property
    def running(self) -> bool:
        return self._running

    def start(self, device_index: Optional[int] = None) -> tuple[bool, str]:
        if sd is None:
            return False, f"Audio library unavailable: {_SD_IMPORT_ERROR}"
        self.stop()

        def _cb(indata, frames, time_info, status) -> None:  # noqa: ARG002
            chunk = np.asarray(indata[:, 0], dtype=np.float32)
            rms = float(np.sqrt(np.mean(np.square(chunk)))) if chunk.size else 0.0
            self._level = min(1.0, rms * 9.0)

        try:
            self._stream = sd.InputStream(
                samplerate=16000,
                channels=1,
                dtype="float32",
                device=device_index,
                blocksize=1024,
                callback=_cb,
            )
            self._stream.start()
            self._running = True
            return True, ""
        except Exception as exc:
            self._stream = None
            return False, friendly_mic_error(exc)

    def stop(self) -> None:
        self._running = False
        self._level = 0.0
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
