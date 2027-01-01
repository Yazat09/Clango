"""Groq and OpenAI-compatible transcription, LLM cleanup, edit mode, and visual generation client."""

from __future__ import annotations

import json
import re
import threading
import time
from typing import Any

import requests

try:
    import certifi

    VERIFY_SSL: str | bool = certifi.where()
except Exception:
    VERIFY_SSL = True

# Persistent HTTP session reuses TLS connections -> eliminates ~300ms handshake per dictation!
_SESSION = requests.Session()


class ProviderError(RuntimeError):
    """User-friendly error raised by provider operations."""


def _normalize_base_url(base_url: str) -> str:
    url = (base_url or "").strip().rstrip("/")
    if not url:
        return "https://api.groq.com/openai/v1"
    return url


def _auth_headers(config: dict[str, Any]) -> dict[str, str]:
    api_key = str(config.get("api_key", "")).strip()
    headers: dict[str, str] = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def _is_model_unavailable(resp: requests.Response) -> bool:
    if resp.status_code == 404:
        return True
    if resp.status_code == 400:
        low = (resp.text or "").lower()
        return any(k in low for k in ("decommissioned", "no longer supported", "model_not_found", "does not exist"))
    return False


def _pick_live_groq_chat_model(config: dict[str, Any], base_url: str, timeout: int) -> str | None:
    """Dynamically fetch a currently active Groq chat model if hardcoded fallbacks ever get deprecated."""
    try:
        r = _SESSION.get(f"{base_url}/models", headers=_auth_headers(config), timeout=min(8, timeout), verify=VERIFY_SSL)
        if r.status_code != 200:
            return None
        items = r.json().get("data", []) if isinstance(r.json(), dict) else []
        skip = ("whisper", "tts", "guard", "embed", "vision", "audio", "orpheus", "playai")
        ids = [str(m.get("id", "")) for m in items if m.get("id") and not any(s in str(m["id"]).lower() for s in skip)]
        for pref in ("llama-3.1-8b-instant", "llama-3.3-70b-versatile", "gpt-oss-20b", "qwen", "llama"):
            for mid in ids:
                if pref in mid.lower():
                    return mid
        return ids[0] if ids else None
    except Exception:
        return None


def _pick_live_groq_whisper_model(config: dict[str, Any], base_url: str, timeout: int) -> str | None:
    """Dynamically fetch a currently active Groq Whisper model if hardcoded fallbacks ever change."""
    try:
        r = _SESSION.get(f"{base_url}/models", headers=_auth_headers(config), timeout=min(8, timeout), verify=VERIFY_SSL)
        if r.status_code != 200:
            return None
        items = r.json().get("data", []) if isinstance(r.json(), dict) else []
        ids = [str(m.get("id", "")) for m in items if "whisper" in str(m.get("id", "")).lower()]
        for pref in ("whisper-large-v3-turbo", "whisper-large-v3"):
            for mid in ids:
                if pref == mid.lower():
                    return mid
        return ids[0] if ids else None
    except Exception:
        return None


def _friendly_http_error(exc: Exception, base_url: str) -> str:
    low = str(exc).lower()
    if any(k in low for k in ("name or service not known", "getaddrinfo", "nodename", "connection refused", "unreachable", "failed to establish")):
        return "No internet connection or provider host is unreachable. Check your network and try again."
    if "timed out" in low or "timeout" in low:
        return "Request timed out. Increase the timeout in Settings -> Providers or try a faster model."
    return str(exc)


_RL_LOCK = threading.Lock()
_RATE_LIMIT_UNTIL: dict[str, float] = {}


def _parse_duration_sec(raw: str | None) -> float | None:
    """Parse Retry-After or Groq x-ratelimit-reset-* values ('125', '45s', '1m12s', '2h3m')."""
    if not raw:
        return None
    s = str(raw).strip().lower()
    if not s:
        return None
    try:
        val = float(s)
        return val if val >= 0 else None
    except Exception:
        pass
    total = 0.0
    matched = False
    for num, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(ms|h|m|s)", s):
        matched = True
        v = float(num)
        if unit == "ms":
            total += v / 1000.0
        elif unit == "h":
            total += v * 3600.0
        elif unit == "m":
            total += v * 60.0
        elif unit == "s":
            total += v
    return total if matched else None


def _extract_retry_seconds(resp: requests.Response) -> float | None:
    for hdr in ("retry-after", "x-ratelimit-reset-requests", "x-ratelimit-reset-audio-seconds", "x-ratelimit-reset-tokens"):
        val = _parse_duration_sec(resp.headers.get(hdr))
        if val is not None and val > 0:
            return val
    return None


def _mark_rate_limited(model: str, retry_secs: float | None) -> None:
    wait_s = max(5.0, min(600.0, float(retry_secs) if retry_secs is not None else 20.0))
    with _RL_LOCK:
        _RATE_LIMIT_UNTIL[model.lower()] = time.monotonic() + wait_s


def _cooldown_remaining(model: str) -> float:
    with _RL_LOCK:
        until = _RATE_LIMIT_UNTIL.get(model.lower(), 0.0)
        rem = until - time.monotonic()
        if rem <= 0:
            _RATE_LIMIT_UNTIL.pop(model.lower(), None)
            return 0.0
        return rem


def _order_by_cooldown(models: list[str]) -> list[str]:
    ready = [m for m in models if _cooldown_remaining(m) <= 0]
    cooling = sorted([m for m in models if _cooldown_remaining(m) > 0], key=_cooldown_remaining)
    return ready + cooling


def _format_retry_after(raw: str | None) -> str:
    secs = _parse_duration_sec(raw)
    if secs is None or secs <= 0:
        return ""
    if secs >= 90:
        mins = int(secs // 60)
        rem = int(round(secs % 60))
        return f"Try again in ~{mins}m {rem}s." if rem else f"Try again in ~{mins}m."
    return f"Try again in ~{max(1, int(round(secs)))}s."


def _format_429_error(resp: requests.Response, model: str = "") -> str:
    """Extract Groq/OpenAI's exact 429 reason and Retry-After / reset duration."""
    detail = ""
    try:
        data = resp.json()
        if isinstance(data, dict) and "error" in data:
            err = data["error"]
            detail = err.get("message", str(err)) if isinstance(err, dict) else str(err)
    except Exception:
        detail = (resp.text or "").strip()[:220]
    reset_secs = _extract_retry_seconds(resp)
    retry_hint = _format_retry_after(str(reset_secs) if reset_secs is not None else None)
    parts = ["Rate limit reached (429)"]
    if model:
        parts[0] += f" on {model}"
    if detail:
        parts.append(detail.strip())
    if retry_hint and retry_hint.lower() not in detail.lower():
        parts.append(retry_hint)
    if not detail and not retry_hint:
        parts.append("Keep Live typing OFF in Settings -> General so each dictation uses 1 request.")
    return " — ".join(parts[:2]) + (" " + " ".join(parts[2:]) if len(parts) > 2 else "")


def _check_response(resp: requests.Response) -> None:
    if resp.status_code == 401:
        raise ProviderError("Invalid API key (401). Double-check your key in Settings -> Providers.")
    if resp.status_code == 403:
        raise ProviderError("Access denied (403). Your API key may lack permission for this model.")
    if resp.status_code == 404:
        raise ProviderError(f"Endpoint or model not found (404): {resp.text[:200]}")
    if resp.status_code == 429:
        raise ProviderError(_format_429_error(resp))
    if resp.status_code >= 400:
        detail = ""
        try:
            data = resp.json()
            if isinstance(data, dict) and "error" in data:
                err = data["error"]
                detail = err.get("message", str(err)) if isinstance(err, dict) else str(err)
        except Exception:
            detail = resp.text[:220]
        raise ProviderError(f"Provider error ({resp.status_code}): {detail or resp.reason}")


def test_connection(config: dict[str, Any]) -> tuple[bool, str]:
    """Verify connectivity and API key against /models (OpenAI-compatible)."""
    base_url = _normalize_base_url(config.get("base_url", ""))
    provider = str(config.get("provider", "groq")).lower()
    api_key = str(config.get("api_key", "")).strip()
    timeout = min(15, max(5, int(config.get("request_timeout_sec", 30) or 30)))

    if provider in ("groq", "openai") and not api_key:
        return False, "Please enter an API key first."

    url = f"{base_url}/models"
    try:
        resp = _SESSION.get(url, headers=_auth_headers(config), timeout=timeout, verify=VERIFY_SSL)
        _check_response(resp)
        data = resp.json()
        models = data.get("data", []) if isinstance(data, dict) else []
        count = len(models) if isinstance(models, list) else 0
        if count > 0:
            return True, f"Connected! Found {count} available models."
        return True, "Connected successfully."
    except ProviderError as exc:
        return False, str(exc)
    except Exception as exc:
        return False, _friendly_http_error(exc, base_url)


def transcribe_audio_with_meta(
    wav_bytes: bytes,
    config: dict[str, Any],
    prompt_hint: str = "",
) -> tuple[str, str, str]:
    """Transcribe WAV audio and return (text, engine_used, fallback_reason).

    Never hides why a fallback to Clango Intelligence 1 occurred so the user always knows
    whether Cloud Whisper or the local offline model produced the transcript.
    """
    if not wav_bytes:
        return "", "", ""
    base_url = _normalize_base_url(config.get("base_url", ""))
    provider = str(config.get("provider", "groq")).lower()
    api_key = str(config.get("api_key", "")).strip()
    model = str(config.get("transcription_model", "whisper-large-v3")).strip()
    timeout = max(5, int(config.get("request_timeout_sec", 30) or 30))
    language = str(config.get("language", "en")).strip()
    speech_engine = str(config.get("speech_engine", "auto")).strip().lower()
    offline_tier = str(config.get("offline_model_tier", "small")).strip().lower()

    def _run_local_agent(reason: str = "") -> tuple[str, str, str]:
        from local_speech import SpeechAgentError, get_speech_agent

        agent = get_speech_agent()
        try:
            txt = agent.transcribe_wav(
                wav_bytes,
                language=language,
                prompt_hint=prompt_hint,
                model_tier=offline_tier,
                auto_download=True,
            )
            if str(language).lower().startswith(("hi", "mr", "ur")):
                tier = "Clango Intelligence 2M"
            elif offline_tier in ("1", "base", "fast"):
                tier = "Clango Intelligence 1 · Whisper Base"
            else:
                tier = "Clango Intelligence 2 · Whisper Small"
            label = f"{tier} (Offline Fallback)" if reason else f"{tier} (Offline)"
            return txt, label, reason
        except SpeechAgentError as exc:
            raise ProviderError(str(exc)) from exc

    if speech_engine == "local":
        return _run_local_agent("")
    if provider in ("groq", "openai") and not api_key:
        if speech_engine == "auto":
            return _run_local_agent("")
        raise ProviderError("No API key configured. Use Clango Intelligence 2 (Offline) or add an optional Groq API key in Settings -> Providers.")

    # Keep prompt strictly to clean terms/names — NEVER put filler phrases like "Here is..."
    # because Whisper can echo them into short recordings!
    data: dict[str, str] = {"model": model, "response_format": "json", "temperature": "0"}
    if language and language.lower() != "auto":
        data["language"] = language
    if prompt_hint and prompt_hint.strip():
        data["prompt"] = prompt_hint.strip()[:500]

    url = f"{base_url}/audio/transcriptions"
    models_to_try = [model]
    if "groq.com" in base_url:
        for alt in ("whisper-large-v3", "whisper-large-v3-turbo"):
            if alt not in models_to_try:
                models_to_try.append(alt)
    models_to_try = _order_by_cooldown(models_to_try)

    if models_to_try and all(_cooldown_remaining(m) > 0 for m in models_to_try):
        soonest = min(_cooldown_remaining(m) for m in models_to_try)
        reason = f"Groq rate limit cooldown ({_format_retry_after(str(soonest)) or 'wait a moment'})"
        if speech_engine == "auto":
            return _run_local_agent(reason)
        raise ProviderError(f"All speech models are cooling down from Groq rate limits (429). {_format_retry_after(str(soonest))}")

    last_err: Exception | None = None
    dynamic_tried = False
    idx = 0
    while idx < len(models_to_try):
        attempt_model = models_to_try[idx]
        idx += 1
        data["model"] = attempt_model
        for retry in range(2):
            try:
                resp = _SESSION.post(
                    url,
                    headers=_auth_headers(config),
                    data=data,
                    files={"file": ("dictation.wav", wav_bytes, "audio/wav")},
                    timeout=timeout,
                    verify=VERIFY_SSL,
                )
                if _is_model_unavailable(resp):
                    last_err = ProviderError(f"Speech model '{attempt_model}' unavailable ({resp.status_code}).")
                    if idx == len(models_to_try) and not dynamic_tried and "groq.com" in base_url:
                        dynamic_tried = True
                        live = _pick_live_groq_whisper_model(config, base_url, timeout)
                        if live and live not in models_to_try:
                            models_to_try.append(live)
                    break
                if resp.status_code == 429:
                    retry_secs = _extract_retry_seconds(resp)
                    last_err = ProviderError(_format_429_error(resp, attempt_model))
                    if retry == 0 and retry_secs is not None and retry_secs <= 2.5:
                        time.sleep(max(0.5, retry_secs))
                        continue
                    _mark_rate_limited(attempt_model, retry_secs)
                    break
                _check_response(resp)
                payload = resp.json()
                text = str(payload.get("text", "")).strip()
                hallucinations = {"thank you.", "thank you", "thanks for watching.", "thanks for watching", "you", "bye."}
                if text.lower() in hallucinations and len(wav_bytes) < 28000:
                    return "", f"Cloud · {attempt_model}", ""
                return text, f"Cloud · {attempt_model}", ""
            except ProviderError as exc:
                last_err = exc
                break
            except Exception as exc:
                last_err = ProviderError(_friendly_http_error(exc, base_url))
                break
    if last_err:
        if speech_engine == "auto":
            try:
                return _run_local_agent(str(last_err))
            except ProviderError:
                raise last_err
        raise last_err
    return "", "", ""


def transcribe_audio(
    wav_bytes: bytes,
    config: dict[str, Any],
    prompt_hint: str = "",
) -> str:
    """Transcribe WAV audio using Cloud Whisper / Clango Intelligence fallback."""
    text, _engine, _reason = transcribe_audio_with_meta(wav_bytes, config, prompt_hint=prompt_hint)
    return text


def _resolve_self_corrections(text: str) -> str:
    """Resolve mid-sentence retractions and self-corrections deterministically.

    Examples:
      'schedule the review for Monday oh no wait cancel Monday move it to Wednesday' -> 'move it to Wednesday'
      'send the deck to Rohan sorry I mean Priya'                                     -> 'send the deck to Priya'
      'meet at 10 am actually make it 11 30 am tomorrow'                              -> 'meet at 11 30 am tomorrow'
    """
    t = text.strip()
    if not t:
        return t

    # Pattern 1: "<action X> [oh/no/wait/actually/sorry] do not/don't <X> instead <Y>" -> "<Y>"
    m1 = re.search(
        r"^(.+?)[,;\s]+(?:oh|no|wait|sorry|actually|oops)[,;\s]+(?:no\s+|wait\s+|actually\s+)*"
        r"(?:do not|don't|dont|never mind|scratch that|forget)\b.+?\b(?:instead|rather)[,;\s]+(.+)$",
        t,
        flags=re.IGNORECASE,
    )
    if m1:
        t = m1.group(2).strip()

    # Pattern 2: "<prefix> <word/phrase> [no,] [wait,] [actually,] do not/don't <same>[,] <replacement>"
    m2 = re.search(
        r"(?:^|[,;\s])(?:oh|no|wait|sorry|actually)[,;\s]+(?:do not|don't|dont)\s+(?:do that|bring \w+|send \w+|buy \w+|say \w+)[,;\s]+(?:instead\s+)?(.+)$",
        t,
        flags=re.IGNORECASE,
    )
    if m2:
        t = m2.group(1).strip()

    # Pattern 3: "instead <Y>" after a negation ("oh don't ... instead move it to Wednesday")
    m3 = re.search(
        r"\b(?:do not|don't|dont|not)\b[^.?!]{1,60}\binstead\s+(.+)$",
        t,
        flags=re.IGNORECASE,
    )
    if m3 and re.search(r"\b(oh|no|wait|sorry|actually)\b", t[: m3.start()], re.IGNORECASE):
        t = m3.group(1).strip()

    # Pattern 3b: "<action> oh no wait cancel/skip/drop <X> move/change/switch/use <Y>" -> keep prefix + final clause
    m3b = re.search(
        r"^(.*?)\b(?:for|on|to|at)\b.+?[,;\s]+(?:oh\s+)?(?:no\s+)?wait[,;\s]+(?:cancel|drop|skip|forget)\b.+?\s+((?:move|change|switch|set|send|bring|buy|use|keep)\b.+)$",
        t,
        flags=re.IGNORECASE,
    )
    if m3b:
        head = m3b.group(1).strip()
        tail = m3b.group(2).strip()
        # Extract noun topic ("schedule the review" + "for Wednesday")
        prep_m = re.search(r"\b(?:it|that|this)\s+((?:to|for|on|at)\s+.+)$", tail, flags=re.IGNORECASE)
        if prep_m and head:
            t = f"{head} {prep_m.group(1)}"
        else:
            t = tail

    # Pattern 4: "<prefix> <time/name/noun>[.] sorry/no wait/actually[,] I mean/make it <replacement>"
    m4 = re.search(
        r"^(.*?)\b(\S+(?:\s+(?:am|pm))?)[.,;\s]+(?:sorry|no\s+wait|wait\s+no|oops|actually)[.,;\s]+"
        r"(?:i\s+mean|make\s+it|change\s+it\s+to)\s+(.+)$",
        t,
        flags=re.IGNORECASE,
    )
    if m4:
        prefix = m4.group(1).strip()
        replacement = m4.group(3).strip()
        if len(replacement.split()) <= 5 and prefix:
            t = f"{prefix} {replacement}"
        else:
            t = replacement

    # Pattern 5: "<X> scratch that <Y>" / "<X> forget that <Y>"
    m5 = re.search(r"\b(?:scratch that|forget that|never mind|disregard that)[,;\s]+(.+)$", t, flags=re.IGNORECASE)
    if m5:
        t = m5.group(1).strip()

    # Pattern 6: "cancel the no keep the <rest>" -> "<prefix> keep the <rest>"
    m6 = re.search(r"^(.*?)\b\w+(?:\s+the)?[,;\s]+(?:no|wait)[,;\s]+(keep|use|do|take|make|bring|send)\b\s*(.*)$", t, flags=re.IGNORECASE)
    if m6 and not m6.group(1).strip().endswith((".", "?", "!")):
        prefix = m6.group(1).strip()
        # Trim trailing single verb/article if replaced
        prefix = re.sub(r"\b(?:cancel|drop|skip|remove|delete|bring|send|buy|take|use)\s*$", "", prefix, flags=re.IGNORECASE).strip()
        t = f"{prefix} {m6.group(2)} {m6.group(3)}".strip()

    return t


_SPOKEN_PUNCTUATION: list[tuple[str, str]] = [
    (r"\b(?:new|next)\s+paragraph\b", "\n\n"),
    (r"\b(?:new|next)\s+line\b", "\n"),
    (r"\b(?:question\s+mark)\b", "?"),
    (r"\b(?:exclamation\s+(?:mark|point))\b", "!"),
    (r"\b(?:full\s+stop|period)\b", "."),
    (r"\b(?:semi[\s-]?colon)\b", ";"),
    (r"\b(?:colon)\b", ":"),
    (r"\b(?:comma)\b", ","),
    (r"\b(?:ellipsis|dot\s+dot\s+dot)\b", "..."),
    (r"\b(?:em\s+dash)\b", " — "),
    (r"\b(?:hyphen|dash)\b", "-"),
    (r"\b(?:open(?:ing)?\s+(?:quote|quotation\s+mark))\b", '"'),
    (r"\b(?:close|closing|end)\s+(?:quote|quotation\s+mark)\b", '"'),
    (r"\b(?:open(?:ing)?\s+(?:bracket|parenthes(?:is|es)|paren))\b", "("),
    (r"\b(?:close|closing|end)\s+(?:bracket|parenthes(?:is|es)|paren)\b", ")"),
    (r"\b(?:forward\s+slash|slash)\b", "/"),
    (r"\b(?:apostrophe)\b", "'"),
    (r"\b(?:at\s+(?:sign|symbol))\b", "@"),
    (r"\b(?:hash(?:tag|\s+sign)?)\b", "#"),
    (r"\b(?:percent\s+sign)\b", "%"),
]


def apply_spoken_punctuation(text: str) -> str:
    """Convert spoken punctuation commands ('comma', 'question mark', 'full stop', 'new line', etc.)."""
    s = text or ""
    if not s:
        return s
    for pat, sym in _SPOKEN_PUNCTUATION:
        s = re.sub(pat, sym, s, flags=re.IGNORECASE)
    # Clean spacing around punctuation marks
    s = re.sub(r"[ \t]+([,.!?;:)\]])", r"\1", s)
    s = re.sub(r"([(])[ \t]+", r"\1", s)
    s = re.sub(r"\"[ \t]+", '"', s)
    s = re.sub(r"[ \t]+\"(?=[\s,.!?;:]|$)", '"', s)
    s = re.sub(r"[ \t]{2,}", " ", s)
    # Clean duplicate punctuation produced when Whisper added a mark beside the spoken one
    s = re.sub(r"[.,]+([?!])", r"\1", s)
    s = re.sub(r",,+", ",", s)
    s = re.sub(r"\.\.(?!\.)", ".", s)
    return s.strip()


_REORDER_VERBS = frozenset({
    "send", "schedule", "book", "buy", "bring", "call", "email", "write", "finish",
    "submit", "review", "check", "update", "create", "build", "fix", "prepare",
    "share", "meet", "start", "stop", "open", "close", "make", "need", "want",
    "plan", "move", "cancel", "confirm", "order", "clean", "test", "push",
})
_REORDER_TIME_WORDS = frozenset({
    "today", "tomorrow", "tonight", "yesterday", "monday", "tuesday", "wednesday",
    "thursday", "friday", "saturday", "sunday", "morning", "afternoon", "evening",
    "night", "am", "pm", "noon", "midnight", "later", "soon", "now", "week",
})
_REORDER_PRONOUNS = frozenset({"i", "we", "you", "he", "she", "they", "it"})
_REORDER_PREPS = frozenset({"to", "for", "at", "on", "by", "with", "from", "about", "in", "of"})
_NORMAL_OPENERS = frozenset({
    "i", "we", "you", "he", "she", "they", "it", "this", "that", "there", "here",
    "please", "just", "also", "always", "never", "let's", "lets", "don't", "dont",
    "can", "cannot", "can't", "could", "will", "won't", "would", "should", "must",
    "do", "does", "did", "didn't", "is", "are", "was", "were", "the", "a", "an",
    "my", "our", "your", "his", "her", "their", "what", "why", "when", "where", "how",
})


def _reconstruct_scrambled_sentence(text: str) -> str:
    """Offline Clango Intelligence reorderer for clearly jumbled short phrases only.

    Strictly avoids touching normal English sentences (like 'it cannot fix grammar').
    """
    raw = (text or "").strip()
    if not raw or "\n" in raw or any(ch in raw for ch in ".!?,;:"):
        return raw
    words = raw.split()
    if len(words) < 4 or len(words) > 10:
        return raw
    lows = [w.lower() for w in words]

    # Never touch sentences that already begin with a valid subject, article, modal, or helper word
    if lows[0] in _NORMAL_OPENERS:
        return raw

    has_trailing_prep = lows[-1] in _REORDER_PREPS
    pron_idx = next((i for i, w in enumerate(lows) if w in _REORDER_PRONOUNS), -1)

    looks_scrambled = has_trailing_prep or (pron_idx == len(words) - 1)
    if not looks_scrambled:
        return raw

    please = False
    pool: list[str] = []
    for w in words:
        if w.lower() == "please":
            please = True
        else:
            pool.append(w)

    subject = ""
    if pron_idx != -1:
        for i, w in enumerate(pool):
            if w.lower() in _REORDER_PRONOUNS:
                subject = "I" if w.lower() == "i" else w.lower()
                pool.pop(i)
                break

    verbs: list[str] = []
    preps: list[str] = []
    times: list[str] = []
    rest: list[str] = []

    i = 0
    while i < len(pool):
        w = pool[i]
        lw = w.lower()
        if (lw.isdigit() or lw in ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve")) and i + 1 < len(pool) and pool[i + 1].lower() in ("am", "pm"):
            times.append(f"{w} {pool[i + 1].upper()}")
            i += 2
            continue
        if lw in _REORDER_VERBS and not verbs:
            verbs.append(lw)
        elif lw in _REORDER_PREPS:
            preps.append(lw)
        elif lw in _REORDER_TIME_WORDS:
            times.append(lw)
        else:
            rest.append(w)
        i += 1

    if not verbs:
        return raw

    if len(rest) >= 1 and rest[0].lower() in _REORDER_VERBS and verbs[0] in ("need", "want", "plan", "try", "going"):
        verbs.append("to")
        verbs.append(rest.pop(0).lower())

    out: list[str] = []
    if please:
        out.append("please")
    if subject:
        out.append(subject)
    out.extend(verbs)

    if len(rest) == 2 and "to" in preps:
        out.extend([rest[0], "to", rest[1]])
    elif len(rest) == 2 and verbs[0] in ("buy", "bring", "need", "want", "order") and "and" not in [r.lower() for r in rest]:
        out.extend([rest[0], "and", rest[1]])
    elif rest:
        out.extend(rest)
        if preps and times and not any(p in out for p in preps):
            out.append(preps[0])

    if times:
        if any(re.search(r"\b(am|pm)\b", t, re.IGNORECASE) for t in times) and "at" not in [x.lower() for x in out]:
            day_parts = [t for t in times if not re.search(r"\b(am|pm)\b", t, re.IGNORECASE)]
            clock_parts = [t for t in times if re.search(r"\b(am|pm)\b", t, re.IGNORECASE)]
            out.extend(day_parts)
            out.append("at")
            out.extend(clock_parts)
        else:
            out.extend(times)

    return " ".join(out).strip() or raw


def local_cleanup_fallback(raw_text: str) -> str:
    """Clango Intelligence local polish: spoken punctuation, scramble reconstruction,
    self-corrections, fillers, grammar, and structured formatting (0 ms, 100% offline)."""
    text = (raw_text or "").strip()
    if not text:
        return ""

    # 0. Apply explicit spoken punctuation marks first
    text = apply_spoken_punctuation(text)

    # 1. Remove hesitation fillers, stuttered duplicate words, and clashing duplicate auxiliaries/articles
    text = re.sub(r"\b(um+|uh+|er+|ah+|hmm+)\b[,\s]*", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(you know|basically|literally|sort of|kind of)\b[,\s]*", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\b([a-z]+)\s+\1\b", r"\1", text, flags=re.IGNORECASE)
    clash_fixes = [
        (r"\bwas\s+is\b", "is"),
        (r"\bis\s+was\b", "was"),
        (r"\bis\s+are\b", "are"),
        (r"\bwas\s+were\b", "were"),
        (r"\bhas\s+have\b", "have"),
        (r"\bhad\s+has\b", "has"),
        (r"\bthe\s+(a|an)\b", r"\1"),
        (r"\b(a|an)\s+the\b", "the"),
        (r"\bto\s+for\b", "to"),
        (r"\bfor\s+to\b", "to"),
        (r"\bgar\s+grammar\b", "grammar"),
        (r"\bgrammer\b", "grammar"),
        (r"\bclengo\b", "Clango"),
        (r"\bclongo\b", "Clango"),
        (r"\bklango\b", "Clango"),
    ]
    for pat, repl in clash_fixes:
        text = re.sub(pat, repl, text, flags=re.IGNORECASE)
    # Remove filler 'like' only when surrounded by pauses/commas or after pronouns/auxiliaries
    text = re.sub(r"(?:,\s*|\s+)\blike\b(?:,\s*|\s+)(?=(?:send|buy|bring|meet|go|make|do|the|a|an|my|this|that|to|for|we|i)\b)", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"[ \t]{2,}", " ", text).strip(" ,")

    # 1b. Fix common offline ASR number / preposition mishears ("evalveyanum" -> "eleven", "8" -> "at" in context)
    asr_word_fixes = [
        (r"\b(?:evalveyanum|evalveanum|elevean|elaven|elven|aleven|elevin|elevn)\b", "eleven"),
        (r"\b(?:twelv|twelf|twalve)\b", "twelve"),
        (r"\b(?:thirtin|therteen)\b", "thirteen"),
        (r"\b(?:fiftin|fefteen)\b", "fifteen"),
        (r"\b(?:twenti|twanty)\b", "twenty"),
        # "8" / "eight" misheard instead of "at" right after verbs/nouns before time or location
        (
            r"\b(meet|meeting|arrive|arriving|arrived|call|stay|staying|sit|sitting|look|looking|work|working|start|starting|starts|back|be|am|is|are|was|were|lunch|dinner|breakfast|home|sleep)\s+(?:8|eight)\s+(?=(?:\d{1,2}(?::\d{2})?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|noon|midnight|the|my|our|your|his|her|home|work|office|school|college|station|airport|all|least|most|last|once|this|that|today|tomorrow)\b)",
            r"\1 at ",
        ),
        (r"\b(?:8|eight)\s+(the\s+(?:office|home|moment|same|top|bottom|end|start|station|airport|desk))\b", r"at \1"),
        (r"\b(?:8|eight)\s+(least|most|once|last|first|all|present|night|noon|midnight)\b", r"at \1"),
    ]
    for pat, repl in asr_word_fixes:
        text = re.sub(pat, repl, text, flags=re.IGNORECASE)

    # 2. Resolve mid-sentence retractions / self-corrections
    text = _resolve_self_corrections(text)
    text = re.sub(r"\bi\s+mean\b[,\s]*", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"[ \t]+([,.!?;:])", r"\1", text).strip(" ,")
    text = re.sub(r"[ \t]*\n[ \t]*", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    if not text:
        return ""

    # 2b. Offline scrambled-word reconstruction (skip when explicit structured cues are present)
    has_struct_cue = bool(re.search(
        r"\b(?:first(?:ly)?|second(?:ly)?|third(?:ly)?|number one|point one|step one|bullet|subject|body)\b",
        text,
        re.IGNORECASE,
    ))
    if not has_struct_cue:
        text = _reconstruct_scrambled_sentence(text)

    # 2c. Spoken structured bullet cues ("bullet X bullet Y") & "subject ... body ..."
    if len(re.findall(r"\bbullet\b", text, re.IGNORECASE)) >= 2:
        parts = [p.strip(" ,.") for p in re.split(r"\bbullet(?:\s+point)?\b[:\s]*", text, flags=re.IGNORECASE)]
        hdr = parts[0]
        items = [p for p in parts[1:] if p]
        if items:
            lines = [f"- {it[0].upper() + it[1:]}" for it in items]
            return ((hdr[0].upper() + hdr[1:].rstrip(":") + ":\n") if hdr else "") + "\n".join(lines)

    sm = re.match(r"^subject[:\s]+(.+?)\s+(?:body|message)[:\s]+(.+)$", text, re.IGNORECASE)
    if sm:
        subj = sm.group(1).strip(" ,.")
        body = sm.group(2).strip()
        subj = subj[0].upper() + subj[1:]
        body = body[0].upper() + body[1:]
        if body[-1] not in ".!?":
            body += "."
        return f"Subject: {subj}\n\n{body}"

    # 3. Clean standalone 'i', missing connecting words, a/an agreement, contractions, typos, and times
    text = re.sub(r"\bi\b", "I", text)
    # Insert missing auxiliaries ("I going" -> "I am going", "we ready" -> "we are ready")
    text = re.sub(r"\bI\s+(?=(?:going|coming|working|sending|building|fixing|making|writing|calling|running|ready|happy|late|here|there|busy|free|done|sorry|sure|back)\b)", "I am ", text)
    text = re.sub(r"\b(we|they|you)\s+(?=(?:going|coming|working|sending|building|fixing|making|writing|calling|running|ready|happy|late|here|there|busy|free|done|back)\b)", r"\1 are ", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(he|she|it)\s+(?=(?:going|coming|working|sending|building|fixing|making|writing|calling|running|ready|happy|late|here|there|busy|free|done|back|working)\b)", r"\1 is ", text, flags=re.IGNORECASE)
    # Insert missing 'to' ("I need finish" -> "I need to finish", "want buy" -> "want to buy")
    text = re.sub(r"\b(need|want|wants|wanted|plan|plans|planned|try|trying|tried|going|forgot|remember)\s+(?=(?:send|finish|buy|bring|call|email|write|schedule|book|review|check|update|fix|make|build|meet|go|start|stop|open|close|share|submit|clean|test|push|install|download|eat|sleep)\b)", r"\1 to ", text, flags=re.IGNORECASE)
    # Insert missing 'at' before clock times and 'on' before weekdays
    text = re.sub(r"\b(meet|meeting|call|start|starts|arrive|leave|due|join)\s+(\d{1,2}(?::\d{2})?\s*(?:am|pm))\b", r"\1 at \2", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(meet|meeting|call|review|schedule|launch|deadline|due|submit|ship)\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", r"\1 on \2", text, flags=re.IGNORECASE)
    # Insert missing article before common bare singular objects after imperative verbs
    text = re.sub(r"\b(send|share|review|check|open|close|update|finish|attach|submit)\s+(report|file|deck|email|document|doc|link|pdf|presentation|invoice|draft|summary|update|bug|app|code)\b(?!\s+(?:file|folder|link|is|was))", lambda m: f"{m.group(1)} {'an' if m.group(2).lower() in ('email','invoice','update','app') else 'the'} {m.group(2)}", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(schedule|book|plan|create|write)\s+(meeting|call|flight|ticket|room|appointment|table|chart|note|letter|story|message)\b", r"\1 a \2", text, flags=re.IGNORECASE)
    text = re.sub(r"\ba\s+(?=(?:email|apple|hour|update|idea|issue|item|option|answer|event|order|example|important|urgent|extra)\b)", "an ", text, flags=re.IGNORECASE)
    grammar_fixes = [
        (r"\bdont\b", "don't"),
        (r"\bdidnt\b", "didn't"),
        (r"\bdoesnt\b", "doesn't"),
        (r"\bcant\b", "can't"),
        (r"\bwont\b", "won't"),
        (r"\bisnt\b", "isn't"),
        (r"\barent\b", "aren't"),
        (r"\bwasnt\b", "wasn't"),
        (r"\bwerent\b", "weren't"),
        (r"\bcouldnt\b", "couldn't"),
        (r"\bwouldnt\b", "wouldn't"),
        (r"\bshouldnt\b", "shouldn't"),
        (r"\bhavent\b", "haven't"),
        (r"\bhasnt\b", "hasn't"),
        (r"\bhadnt\b", "hadn't"),
        (r"\bim\b", "I'm"),
        (r"\bive\b", "I've"),
        (r"\bweve\b", "we've"),
        (r"\byouve\b", "you've"),
        (r"\byoure\b", "you're"),
        (r"\btheyre\b", "they're"),
        (r"\blets\b", "let's"),
        (r"\bthats\b", "that's"),
        (r"\bwhats\b", "what's"),
        (r"\bwhos\b", "who's"),
        (r"\bheres\b", "here's"),
        (r"\btheres\b", "there's"),
        (r"\bshould of\b", "should have"),
        (r"\bcould of\b", "could have"),
        (r"\bwould of\b", "would have"),
        (r"\bdefinately\b", "definitely"),
        (r"\bseperate\b", "separate"),
        (r"\brecieve\b", "receive"),
        (r"\boccured\b", "occurred"),
        (r"\buntill\b", "until"),
        (r"\bbecuase\b", "because"),
        (r"\btommorow\b", "tomorrow"),
        (r"\baccomodate\b", "accommodate"),
        (r"\benviroment\b", "environment"),
        (r"\bgoverment\b", "government"),
        (r"\bteh\b", "the"),
        (r"\badn\b", "and"),
        (r"\bpleae\b", "please"),
        (r"\bthier\b", "their"),
        (r"\bwierd\b", "weird"),
        (r"\bcalender\b", "calendar"),
        (r"\bexistance\b", "existence"),
    ]
    for pat, repl in grammar_fixes:
        text = re.sub(pat, repl, text, flags=re.IGNORECASE)
    # Add light natural commas after introductory words
    text = re.sub(r"^(however|therefore|meanwhile|finally|actually|overall|basically|additionally|moreover)\s+(?!,)", lambda m: m.group(1).title() + ", ", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(\d{1,2})\s*(a\.?m\.?|p\.?m\.?)\b", lambda m: f"{m.group(1)} {m.group(2).replace('.', '').upper()}", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", lambda m: m.group(1).title(), text, flags=re.IGNORECASE)

    # 4. Smart spoken structured lists: "first ... second ... third ..." OR "point one ... point two ..." OR "step one ..."
    if re.search(r"\b(number one|first(?:ly)?|point one|point 1|step one|step 1)\b", text, re.IGNORECASE) and re.search(
        r"\b(number two|second(?:ly)?|point two|point 2|step two|step 2)\b", text, re.IGNORECASE
    ):
        lead_m = re.search(r"\b(?:number one|first(?:ly)?|point one|point 1|step one|step 1)\b", text, re.IGNORECASE)
        lead = text[: lead_m.start()].strip(" ,:-") if lead_m else ""
        rest = text[lead_m.start() :] if lead_m else text
        idx = 0

        def _repl(_m: re.Match[str]) -> str:
            nonlocal idx
            idx += 1
            return f"\n{idx}) "

        formatted = re.sub(
            r"(?:,\s*|\.\s*|\s+)?\b(?:number one|number two|number three|number four|number five|"
            r"point one|point two|point three|point four|point five|point 1|point 2|point 3|point 4|point 5|"
            r"step one|step two|step three|step four|step five|step 1|step 2|step 3|step 4|step 5|"
            r"first(?:ly)?|second(?:ly)?|third(?:ly)?|fourth(?:ly)?|fifth(?:ly)?)\b[:,]?\s*",
            _repl,
            rest,
            flags=re.IGNORECASE,
        ).strip()
        # Capitalize each numbered line cleanly
        lines = []
        for ln in formatted.splitlines():
            m_ln = re.match(r"^(\d+\)\s*)(.+)$", ln.strip())
            if m_ln:
                body_ln = m_ln.group(2).strip(" ,.")
                if body_ln:
                    body_ln = body_ln[0].upper() + body_ln[1:]
                lines.append(f"{m_ln.group(1)}{body_ln}")
            elif ln.strip():
                lines.append(ln.strip())
        formatted = "\n".join(lines)
        if lead:
            lead = lead[0].upper() + lead[1:]
            if not lead.endswith((":", ".", "?", "!")):
                lead += ":"
            text = f"{lead}\n{formatted}"
        else:
            text = formatted
        return text

    # 4b. Smart email/message structure: "hi <name> ... thanks/regards <sender>"
    em = re.match(r"^(hi|hello|hey|dear)\s+([A-Za-z]+)[,.\s]+(.+?)[,.\s]+(thanks|thank you|regards|best|cheers)[,.\s]*([A-Za-z]*)\.?$", text, re.IGNORECASE)
    if em:
        greet = f"{em.group(1).title()} {em.group(2).title()},"
        body_em = em.group(3).strip()
        body_em = body_em[0].upper() + body_em[1:]
        if body_em[-1] not in ".!?":
            body_em += "."
        sign = f"{em.group(4).title()},"
        sender = em.group(5).title()
        return f"{greet}\n\n{body_em}\n\n{sign}" + (f"\n{sender}" if sender else "")

    # 4c. Bullet structure for spoken comma-separated list cues: "list: a, b, c and d" / "tasks are a, b, and c"
    bl = re.match(r"^(.{3,40}?\b(?:list|tasks|items|points|goals|agenda|todo|to-do|remember to)\b(?:\s+are|\s+is|\s+include)?[:\s]+)(.+)$", text, re.IGNORECASE)
    if bl and ("," in bl.group(2) or " and " in bl.group(2)):
        raw_items = re.split(r",\s*(?:and\s+)?|\s+and\s+", bl.group(2).strip(" ."), flags=re.IGNORECASE)
        clean_items = [re.sub(r"^and\s+", "", it.strip(" ,."), flags=re.IGNORECASE) for it in raw_items if it.strip(" ,.")]
        if len(clean_items) >= 3:
            hdr = bl.group(1).strip(" ,:")
            hdr = hdr[0].upper() + hdr[1:] + ":"
            bullets = "\n".join(f"- {it[0].upper() + it[1:]}" for it in clean_items)
            return f"{hdr}\n{bullets}"

    # 5. Accurate punctuation (?, !, .) + clean duplicate marks + sentence capitalization
    text = re.sub(r"[.,]+([?!])", r"\1", text)
    text = re.sub(r"([?!])[.,]+", r"\1", text)
    text = text[0].upper() + text[1:]
    text = re.sub(r"([.!?\n]\s*)([a-z])", lambda m: m.group(1) + m.group(2).upper(), text)

    def _punctuate_sentence(seg: str) -> str:
        s = seg.strip()
        if not s:
            return s
        if s[-1] in ".!?,;:":
            return s
        low = s.lower()
        is_question = bool(
            re.match(
                r"^(?:what|why|when|where|who|whom|whose|which|how|can|could|would|will|shall|should|"
                r"do|does|did|is|are|was|were|have|has|had|may\s+i|might|any\s+updates?|what\s+about|how\s+about)\b",
                low,
            )
            or re.search(
                r"(?:,\s*|\s+)(?:right|okay|ok|isn't\s+it|aren't\s+we|aren't\s+you|don't\s+you|didn't\s+you|"
                r"won't\s+you|wouldn't\s+you|can't\s+we|haven't\s+you|doesn't\s+it|correct|agree|yeah|huh)$",
                low,
            )
        )
        # Avoid turning imperative "Do not ..." or "Have a ..." into questions
        if re.match(r"^(?:do\s+not|don't|have\s+a|have\s+fun|have\s+an|can\s+always|will\s+be\s+done)\b", low):
            is_question = False
        if is_question:
            return s + "?"
        is_exclamation = bool(
            re.match(r"^(?:wow|yay|hurray|hooray|bravo|congrats|congratulations|awesome|amazing|fantastic|happy\s+birthday|happy\s+new\s+year|watch\s+out|oh\s+no|great\s+job|well\s+done|thank\s+you\s+so\s+much)\b", low)
        )
        if is_exclamation:
            return s + "!"
        return s + "."

    # Punctuate each line cleanly without breaking explicit line breaks
    out_lines = [_punctuate_sentence(ln) if ln.strip() else "" for ln in text.splitlines()]
    text = "\n".join(out_lines)

    return text


def chat_completion(
    system_prompt: str,
    user_content: str,
    config: dict[str, Any],
    temperature: float = 0.1,
) -> str:
    """Call OpenAI-compatible /chat/completions with persistent TLS session & fast 404 model fallback."""
    base_url = _normalize_base_url(config.get("base_url", ""))
    model = str(config.get("cleanup_model", "llama-3.1-8b-instant")).strip()
    timeout = max(5, int(config.get("request_timeout_sec", 30) or 30))

    headers = _auth_headers(config)
    headers["Content-Type"] = "application/json"

    models_to_try = [model]
    if "groq.com" in base_url:
        for alt in ("llama-3.1-8b-instant", "llama-3.3-70b-versatile", "openai/gpt-oss-20b"):
            if alt not in models_to_try:
                models_to_try.append(alt)
    models_to_try = _order_by_cooldown(models_to_try)

    if models_to_try and all(_cooldown_remaining(m) > 0 for m in models_to_try):
        soonest = min(_cooldown_remaining(m) for m in models_to_try)
        raise ProviderError(
            f"All cleanup models are cooling down from Groq rate limits (429). "
            f"{_format_retry_after(str(soonest))}"
        )

    url = f"{base_url}/chat/completions"
    last_err: Exception | None = None
    dynamic_tried = False
    idx = 0
    while idx < len(models_to_try):
        attempt_model = models_to_try[idx]
        idx += 1
        body = {
            "model": attempt_model,
            "temperature": temperature,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
        }
        try:
            resp = _SESSION.post(url, headers=headers, json=body, timeout=timeout, verify=VERIFY_SSL)
            if _is_model_unavailable(resp):
                last_err = ProviderError(f"Cleanup model '{attempt_model}' unavailable ({resp.status_code}).")
                if idx == len(models_to_try) and not dynamic_tried and "groq.com" in base_url:
                    dynamic_tried = True
                    live = _pick_live_groq_chat_model(config, base_url, timeout)
                    if live and live not in models_to_try:
                        models_to_try.append(live)
                continue
            if resp.status_code == 429:
                _mark_rate_limited(attempt_model, _extract_retry_seconds(resp))
                last_err = ProviderError(_format_429_error(resp, attempt_model))
                continue  # Fall back to next chat model bucket on Groq
            _check_response(resp)
            data = resp.json()
            choices = data.get("choices") or []
            if not choices:
                return ""
            return str(choices[0]["message"]["content"]).strip()
        except ProviderError as exc:
            last_err = exc
            if "404" in str(exc) or "decommissioned" in str(exc).lower():
                continue
            raise
        except Exception as exc:
            raise ProviderError(_friendly_http_error(exc, base_url)) from exc
    if last_err:
        raise last_err
    return ""


def cleanup_transcript(
    raw_text: str,
    config: dict[str, Any],
    vocab_terms: list[str] | None = None,
) -> str:
    """Run AI Smart Polish (including scrambled-word reconstruction) OR Built-in universal offline engine."""
    cleaned_fallback = local_cleanup_fallback(raw_text)
    if not raw_text.strip() or not config.get("enable_cleanup", True):
        return cleaned_fallback
    if str(config.get("cleanup_engine", "llm")).lower() == "builtin":
        return cleaned_fallback
    if str(config.get("speech_engine", "auto")).lower() == "local":
        return cleaned_fallback
    if str(config.get("provider", "groq")).lower() in ("groq", "openai") and not str(config.get("api_key", "")).strip():
        return cleaned_fallback

    sys_prompt = str(config.get("cleanup_prompt", "")).strip()
    # Always ensure scrambled-word reconstruction directive is active even if user kept an older saved prompt
    if "scrambled" not in sys_prompt.lower() and "jumbled" not in sys_prompt.lower():
        sys_prompt += (
            "\n\nImportant: Even if the input is a scramble of jumbled, fragmented, or out-of-order words, "
            "logically rearrange them and add natural connecting words (articles, pronouns, prepositions) "
            "to form a single crisp, grammatically perfect, meaningful English sentence without inventing unrelated facts. "
            "Return ONLY the final text."
        )
    sys_prompt += (
        "\n\nPunctuation precision: Use '?' strictly for genuine questions (including tag questions like '...right?'), "
        "'!' ONLY for genuine excitement, congratulations, warnings, or strong exclamations, and '.' for normal statements."
    )
    if vocab_terms:
        sys_prompt += "\n\nCustom vocabulary (preserve exact spelling & casing):\n- " + "\n- ".join(
            vocab_terms[:100]
        )

    try:
        result = chat_completion(sys_prompt, apply_spoken_punctuation(raw_text), config, temperature=0.2)
        result = result.strip()
        if len(result) >= 2 and result[0] == '"' and result[-1] == '"' and raw_text[0] != '"':
            result = result[1:-1].strip()
        return result or cleaned_fallback
    except Exception:
        return cleaned_fallback


def edit_selected_text(
    selected_text: str,
    instruction: str,
    config: dict[str, Any],
    vocab_terms: list[str] | None = None,
) -> str:
    """Rewrite selected text according to a spoken instruction — OR overwrite cleanly offline
    with zero API errors when no cloud key is configured or offline mode is active."""
    spoken = (instruction or "").strip()
    if not spoken:
        return selected_text

    def _offline_edit() -> str:
        low = spoken.lower()
        sel = selected_text.strip()
        if any(k in low for k in ("uppercase", "all caps", "capital letters")):
            return sel.upper()
        if any(k in low for k in ("lowercase", "small letters")):
            return sel.lower()
        if any(k in low for k in ("make this shorter", "make it shorter", "shorten", "concise", "brief")):
            sents = re.split(r"(?<=[.!?])\s+", sel)
            return local_cleanup_fallback(sents[0]) if sents else local_cleanup_fallback(sel)
        if any(k in low for k in ("fix grammar", "fix punctuation", "polish this", "clean this up", "rewrite this", "proofread")):
            return local_cleanup_fallback(sel)
        if any(k in low for k in ("bullet list", "make bullets", "as bullets")):
            parts = [p.strip(" ,.") for p in re.split(r"[.;\n]+|,\s*(?:and\s+)?", sel) if p.strip(" ,.")]
            return "\n".join(f"- {p[0].upper() + p[1:]}" for p in parts) if parts else sel
        if any(k in low for k in ("numbered list", "number this", "as numbers")):
            parts = [p.strip(" ,.") for p in re.split(r"[.;\n]+|,\s*(?:and\s+)?", sel) if p.strip(" ,.")]
            return "\n".join(f"{i + 1}) {p[0].upper() + p[1:]}" for i, p in enumerate(parts)) if parts else sel
        if "formal letter" in low:
            return format_letter_local(sel, style="formal", sender=str(config.get("user_name", "")))
        if "informal letter" in low:
            return format_letter_local(sel, style="informal", sender=str(config.get("user_name", "")))
        if "story mode" in low or "as a story" in low:
            return format_story_local(sel)
        # Default: overwrite selected text directly with the user's new spoken words!
        return local_cleanup_fallback(spoken)

    speech_engine = str(config.get("speech_engine", "auto")).strip().lower()
    cleanup_engine = str(config.get("cleanup_engine", "builtin")).strip().lower()
    api_key = str(config.get("api_key", "")).strip()
    provider = str(config.get("provider", "groq")).strip().lower()

    if speech_engine == "local" or cleanup_engine == "builtin" or (provider in ("groq", "openai") and not api_key):
        return _offline_edit()

    sys_prompt = str(config.get("edit_prompt", "")).strip()
    if vocab_terms:
        sys_prompt += "\n\nCustom vocabulary:\n- " + "\n- ".join(vocab_terms[:100])
    user_msg = f"Selected text:\n{selected_text}\n\nInstruction:\n{spoken}"
    try:
        result = chat_completion(sys_prompt, user_msg, config, temperature=0.2)
        return result.strip() or _offline_edit()
    except Exception:
        return _offline_edit()


DEFAULT_ENHANCE_PROMPT = """You are Clango's Elite Text Enhancer.
Transform the user's text into the most polished, clear, confident, articulate, and impactful version possible while preserving the exact core meaning and intent.
- Resolve any remaining ambiguity, fillers, or awkward phrasing.
- Elevate word choice, sentence flow, rhythm, and grammar to executive-grade writing.
- Preserve exact spellings of any custom vocabulary words provided.
- Return ONLY the enhanced text with no quotes or preamble."""


def enhance_text_local(text: str) -> str:
    """Deterministic enhancement fallback when no LLM API key is configured or unreachable."""
    base = local_cleanup_fallback(text)
    if not base:
        return ""
    upgrades = [
        (r"\bcan you send me\b", "Could you please share"),
        (r"\bcan you share\b", "Could you please share"),
        (r"\bget back to me\b", "please follow up when convenient"),
        (r"\basap\b", "as soon as possible"),
        (r"\bfix\b", "resolve"),
        (r"\bmake sure\b", "ensure"),
        (r"\bneed to\b", "should"),
        (r"\ba lot of\b", "numerous"),
        (r"\bvery good\b", "excellent"),
        (r"\breally good\b", "outstanding"),
        (r"\bvery bad\b", "poor"),
        (r"\bhelp me with\b", "assist me with"),
    ]
    out = base
    for pat, repl in upgrades:
        out = re.sub(pat, repl, out, flags=re.IGNORECASE)
    out = out[0].upper() + out[1:]
    if out[-1] not in ".!?":
        is_q = bool(re.match(r"^(?:could|would|can|should|what|why|when|where|how)\b", out, re.IGNORECASE))
        out += "?" if is_q else "."
    return out


def enhance_text(
    text: str,
    config: dict[str, Any],
    vocab_terms: list[str] | None = None,
) -> str:
    """Elevate text into its most polished, articulate, executive-grade version."""
    polished = cleanup_transcript(text, config, vocab_terms)
    fallback = enhance_text_local(polished or text)
    sys_prompt = DEFAULT_ENHANCE_PROMPT
    if vocab_terms:
        sys_prompt += "\n\nCustom vocabulary:\n- " + "\n- ".join(vocab_terms[:100])
    try:
        res = chat_completion(sys_prompt, polished or text, config, temperature=0.35)
        res = res.strip()
        if len(res) >= 2 and res[0] == '"' and res[-1] == '"':
            res = res[1:-1].strip()
        return res or fallback
    except Exception:
        return fallback


def _today_str() -> str:
    from datetime import datetime
    return datetime.now().strftime("%d %B %Y")


def format_letter_local(text: str, style: str = "formal", recipient: str = "", sender: str = "") -> str:
    """Format spoken text into a clean Formal or Informal letter (works on every PC offline)."""
    body = local_cleanup_fallback(text)
    if not body:
        return ""
    rec = (recipient or "").strip()
    snd = (sender or "").strip()
    date_line = _today_str()

    if not rec:
        m = re.search(r"\b(?:letter\s+to|write\s+to|to)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)", body)
        if m:
            rec = m.group(1).strip()

    if style == "informal":
        salutation = f"Dear {rec}," if rec else "Dear Friend,"
        return f"{date_line}\n\n{salutation}\n\n{body}\n\nWarm regards,\n{snd or 'Your Friend'}"

    to_block = f"To,\n{rec or 'The Concerned Authority'}"
    first_sentence = re.split(r"[.!?]", body)[0].strip()
    subj = first_sentence[:68] if first_sentence else "Request / Communication"
    salutation = f"Dear {rec}," if rec else "Dear Sir/Madam,"
    return (
        f"{date_line}\n\n"
        f"{to_block}\n\n"
        f"Subject: {subj}\n\n"
        f"{salutation}\n\n"
        f"{body}\n\n"
        f"Yours sincerely,\n{snd or '[Your Name]'}"
    )


def format_story_local(text: str) -> str:
    """Format spoken text into a clean, expressive Story with title and well-paced paragraphs."""
    body = local_cleanup_fallback(text)
    if not body:
        return ""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", body) if s.strip()]
    if len(sentences) >= 4:
        paras = [" ".join(sentences[i : i + 2]) for i in range(0, len(sentences), 2)]
        formatted_body = "\n\n".join(paras)
    else:
        formatted_body = body
    title_words = re.sub(r"[^A-Za-z0-9\s]", "", sentences[0] if sentences else body).split()[:5]
    title = " ".join(w.title() for w in title_words) if title_words else "Untitled Story"
    return f"{title}\n{'-' * min(len(title), 36)}\n\n{formatted_body}"


def format_writing_mode(
    raw_text: str,
    mode: str,
    config: dict[str, Any],
    vocab_terms: list[str] | None = None,
    recipient: str = "",
) -> str:
    """Format text in 'normal', 'letter_formal', 'letter_informal', or 'story' mode."""
    m = (mode or "normal").lower().strip()
    if m == "normal":
        return cleanup_transcript(raw_text, config, vocab_terms)

    sender_name = str(config.get("user_name", "")).strip()
    if m == "letter_formal":
        fallback = format_letter_local(raw_text, style="formal", recipient=recipient, sender=sender_name)
        sys_prompt = (
            "You are Clango's Formal Letter writer. Convert the user's spoken text into a crisp, "
            "respectful, properly structured FORMAL letter with Date, To block, Subject line, "
            f"Salutation (Dear Sir/Madam or Dear <Name>), well-punctuated body paragraphs, and formal closing "
            f"(Yours sincerely, {sender_name or '[Your Name]'}). Honor any spoken punctuation and self-corrections."
        )
    elif m == "letter_informal":
        fallback = format_letter_local(raw_text, style="informal", recipient=recipient, sender=sender_name)
        sys_prompt = (
            "You are Clango's Informal Letter writer. Convert the user's spoken text into a warm, friendly, "
            "naturally structured INFORMAL letter with Date, friendly salutation (Dear <Name>,), "
            f"engaging body paragraphs, and warm sign-off ({sender_name or 'Your Friend'}). Honor spoken punctuation and self-corrections."
        )
    elif m == "story":
        fallback = format_story_local(raw_text)
        sys_prompt = (
            "You are Clango's Story Mode writer. Transform the user's spoken idea or narration into a vividly "
            "written, beautifully punctuated, well-paced STORY with a short title, clear paragraphs, "
            "and properly quoted dialogue. Preserve the speaker's characters, names, and core plot."
        )
    else:
        return cleanup_transcript(raw_text, config, vocab_terms)

    if vocab_terms:
        sys_prompt += "\n\nCustom vocabulary & Indian names (preserve exact spelling & casing):\n- " + "\n- ".join(
            vocab_terms[:100]
        )
    if recipient:
        sys_prompt += f"\n\nRecipient name: {recipient}"

    if str(config.get("cleanup_engine", "llm")).lower() == "builtin":
        return fallback
    try:
        res = chat_completion(sys_prompt, apply_spoken_punctuation(raw_text), config, temperature=0.45)
        return res.strip() or fallback
    except Exception:
        return fallback


def request_visual_json(
    visual_type: str,
    spoken_text: str,
    config: dict[str, Any],
    existing_table: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Ask the LLM to return a strict JSON spec for a flowchart, table, or pie chart."""
    if visual_type == "flowchart":
        schema = (
            'Return ONLY valid JSON with keys: '
            '{"type":"flowchart","title":"Short Title","nodes":[{"id":"A","label":"Step 1","kind":"start|process|decision|end"}],'
            '"edges":[{"from":"A","to":"B","label":""}]}. '
            "Keep node labels concise (max 40 chars). Connect nodes sequentially or with Yes/No branches."
        )
    elif visual_type == "table":
        existing_hint = ""
        if existing_table:
            existing_hint = f"\nExisting table JSON to UPDATE (do not duplicate):\n{json.dumps(existing_table)}"
        schema = (
            'Return ONLY valid JSON with keys: '
            '{"type":"table","title":"Short Title","headers":["Col 1","Col 2"],"rows":[["v1","v2"]]}. '
            "Keep cells concise." + existing_hint
        )
    elif visual_type == "pie":
        schema = (
            'Return ONLY valid JSON with keys: '
            '{"type":"pie","title":"Short Title","slices":[{"label":"Category","value":40,"estimated":false}]}. '
            'If NO numeric shares/counts/percentages are present and cannot reasonably be parsed, return {"error":"no_numbers"}.'
        )
    else:
        return None

    sys_prompt = (
        "You convert spoken instructions into clean structured JSON specs. "
        "Do NOT include markdown code fences or commentary.\n" + schema
    )
    try:
        raw = chat_completion(sys_prompt, spoken_text, config, temperature=0.1)
        # Strip optional ```json ... ``` fences
        raw = re.sub(r"^```(?:json)?\s*", "", raw.strip(), flags=re.IGNORECASE)
        raw = re.sub(r"\s*```$", "", raw.strip())
        start = raw.find("{")
        end = raw.rfind("}")
        if start != -1 and end != -1 and end > start:
            raw = raw[start : end + 1]
        data = json.loads(raw)
        if isinstance(data, dict):
            return data
    except Exception:
        return None
    return None
