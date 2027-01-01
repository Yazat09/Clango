"""Download and SHA-256 verify the bundled Whisper Small offline model for Clango builds."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

import requests

MODEL_FILE = Path("build/speech_models/clango-whisper-small-en.bin")
MODEL_URL = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.en-q5_1.bin"
MODEL_SIZE = 190098681
MODEL_SHA256 = "bfdff4894dcb76bbf647d56263ea2a96645423f1669176f4844a1bf8e478ad30"


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1048576)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def main() -> None:
    MODEL_FILE.parent.mkdir(parents=True, exist_ok=True)
    if MODEL_FILE.exists() and MODEL_FILE.stat().st_size == MODEL_SIZE:
        if _file_sha256(MODEL_FILE) == MODEL_SHA256:
            print(f"Cached model verified: {MODEL_FILE} ({MODEL_SIZE} bytes)")
            return

    tmp = MODEL_FILE.with_suffix(".tmp")
    last_err: Exception | None = None
    for attempt in range(1, 4):
        try:
            print(f"Downloading {MODEL_FILE.name} (attempt {attempt}/3)...")
            with requests.get(MODEL_URL, stream=True, timeout=180) as resp:
                resp.raise_for_status()
                sha = hashlib.sha256()
                got = 0
                with tmp.open("wb") as fh:
                    for chunk in resp.iter_content(chunk_size=1048576):
                        if not chunk:
                            continue
                        fh.write(chunk)
                        sha.update(chunk)
                        got += len(chunk)
                digest = sha.hexdigest().lower()
                if got != MODEL_SIZE or digest != MODEL_SHA256:
                    raise RuntimeError(
                        f"Verification failed: got {got} bytes (expected {MODEL_SIZE}), sha256={digest}"
                    )
            tmp.replace(MODEL_FILE)
            print(f"Bundled model verified: {MODEL_FILE} ({got} bytes)")
            return
        except Exception as exc:
            last_err = exc
            tmp.unlink(missing_ok=True)
            if attempt < 3:
                time.sleep(3)
    raise SystemExit(f"Failed to download bundled model: {last_err}")


if __name__ == "__main__":
    main()
