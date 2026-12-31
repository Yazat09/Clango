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


def list_input_devices() -> list[tuple[Optional[int], str]]:
    """Return list of (device_index, display_name) for available input devices."""
    devices: list[tuple[Optional[int], str]] = [(None, "System Default")]
    if sd is None:
        return devices
    try:
        raw = sd.query_devices()
        seen_names: set[str] = set()
        for idx, dev in enumerate(raw):
            if int(dev.get("max_input_channels", 0)) > 0:
                name = str(dev.get("name", f"Device {idx}")).strip()
                # Keep default host API duplicates clean
                if name in seen_names:
                    continue
                seen_names.add(name)
                devices.append((idx, name))
    except Exception:
        pass
    return devices


def pcm_to_wav_bytes(audio_float32: np.ndarray, sample_rate: int = 16000) -> bytes:
    """Encode mono float32 numpy array [-1, 1] into 16-bit PCM WAV bytes in memory."""
    if audio_float32.size == 0:
        return b""
    clipped = np.clip(audio_float32.reshape(-1), -1.0, 1.0)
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

        try:
            self._stream = sd.InputStream(
                samplerate=self.sample_rate,
                channels=1,
                dtype="float32",
                device=device_index,
                blocksize=1024,
                callback=self._callback,
            )
            self._stream.start()
        except Exception as exc:
            # Fallback to system default device if specific device failed
            if device_index is not None:
                try:
                    self._stream = sd.InputStream(
                        samplerate=self.sample_rate,
                        channels=1,
                        dtype="float32",
                        device=None,
                        blocksize=1024,
                        callback=self._callback,
                    )
                    self._stream.start()
                except Exception as exc2:
                    self._stream = None
                    return False, friendly_mic_error(exc2)
            else:
                self._stream = None
                return False, friendly_mic_error(exc)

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
        duration = combined.size / float(self.sample_rate)
        peak = float(np.max(np.abs(combined))) if combined.size else 0.0
        return pcm_to_wav_bytes(combined, self.sample_rate), duration, peak

    def stop(self) -> tuple[bytes, float, float]:
        """Stop recording and return (wav_bytes, duration_sec, peak_amplitude)."""
        if self._timeout_timer:
            self._timeout_timer.cancel()
            self._timeout_timer = None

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
        duration = combined.size / float(self.sample_rate)
        peak = float(np.max(np.abs(combined))) if combined.size else 0.0
        return pcm_to_wav_bytes(combined, self.sample_rate), duration, peak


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
