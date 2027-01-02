"""AI voice: turns text into speech with Google's Gemini text-to-speech models (they speak Hausa).

The phone's own voices rarely include Hausa, so this runs on the server. The key stays on the server. Audio comes back as a
WAV file. Recent clips are kept in memory so that listening again costs nothing.
"""
import base64
import hashlib
import io
import logging
import re
import threading
import time
import wave
from collections import OrderedDict

import httpx

from app.core.config import settings

logger = logging.getLogger("jagric.voice")
ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MAX_CHARS = 1500
CACHE_BYTES = 30_000_000


class VoiceUnavailableError(RuntimeError):
    """The message is safe to show farmers; `detail` is the technical reason, for the owner's check page only."""

    def __init__(self, message: str, detail: str = "") -> None:
        super().__init__(message)
        self.detail = detail


def voice_enabled() -> bool:
    return settings.tts_provider.strip().lower() in ("auto", "gemini") and bool(settings.gemini_api_key)


def models() -> list[str]:
    chain = [settings.tts_model, *settings.tts_fallback_model.split(",")]
    return list(dict.fromkeys(name.strip() for name in chain if name.strip()))


def clean_text(text: str) -> str:
    """Remove the marks a voice would read out loud (stars, hashes, links) and keep it short."""
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"[*_`#>|~]+", " ", text)
    text = re.sub(r"^\s*[-•]\s+", "", text, flags=re.M)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > MAX_CHARS:
        cut = text[:MAX_CHARS]
        end = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
        text = cut[: end + 1] if end > MAX_CHARS // 2 else cut
    return text


def _wav(pcm: bytes, rate: int) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return out.getvalue()


def _audio_from(data: dict) -> bytes:
    """Read the audio out of Gemini's reply. New models return a WAV file; older ones return raw 16-bit PCM."""
    try:
        parts = data["candidates"][0]["content"]["parts"]
    except (KeyError, IndexError, TypeError) as error:
        raise VoiceUnavailableError("The voice did not make any sound.", "The reply had no audio part.") from error
    for part in parts:
        blob = part.get("inlineData") or part.get("inline_data")
        if not blob or not blob.get("data"):
            continue
        raw = base64.b64decode(blob["data"])
        mime = str(blob.get("mimeType") or blob.get("mime_type") or "").lower()
        if raw[:4] == b"RIFF" or "wav" in mime:
            return raw
        match = re.search(r"rate=(\d+)", mime)
        return _wav(raw, int(match.group(1)) if match else 24000)
    raise VoiceUnavailableError("The voice did not make any sound.", "The reply had no audio data.")


def _bodies(text: str) -> list[dict]:
    """The newest models name the voice one way, older previews another. Try the new shape first."""
    content = [{"role": "user", "parts": [{"text": text}]}]
    return [
        {"contents": content, "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {"voiceConfig": {"voice": settings.tts_voice}}}},
        {"contents": content, "generationConfig": {"responseModalities": ["AUDIO"],
                                                   "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": settings.tts_voice}}}}},
    ]


def _why(response: httpx.Response) -> str:
    try:
        message = str((response.json().get("error") or {}).get("message") or "")
    except ValueError:
        message = response.text
    return f"HTTP {response.status_code}: {message[:300]}".replace(settings.gemini_api_key, "[key]") if settings.gemini_api_key else f"HTTP {response.status_code}"


# -- a small memory of recent clips ---------------------------------------------------------------------------
_cache: "OrderedDict[str, bytes]" = OrderedDict()
_lock = threading.Lock()


def cache_key(text: str, language: str) -> str:
    return hashlib.sha256(f"{language}|{settings.tts_voice}|{text}".encode()).hexdigest()


def cached(key: str) -> bytes | None:
    with _lock:
        audio = _cache.get(key)
        if audio is not None:
            _cache.move_to_end(key)
        return audio


def _remember(key: str, audio: bytes) -> None:
    if len(audio) > CACHE_BYTES // 2:
        return
    with _lock:
        _cache[key] = audio
        _cache.move_to_end(key)
        while sum(len(v) for v in _cache.values()) > CACHE_BYTES and len(_cache) > 1:
            _cache.popitem(last=False)


def clear_cache() -> None:
    with _lock:
        _cache.clear()


def synthesize(text: str, language: str = "en", timeout: float = 45.0) -> tuple[bytes, str]:
    """Returns (wav bytes, model used). Tries each model in turn when one is missing, busy or slow."""
    if not voice_enabled():
        raise VoiceUnavailableError("The voice is not switched on yet.", "TTS_PROVIDER is off or GEMINI_API_KEY is empty.")
    text = clean_text(text)
    if not text:
        raise VoiceUnavailableError("There is nothing to read aloud.")
    key = cache_key(text, language)
    hit = cached(key)
    if hit is not None:
        return hit, "cache"

    deadline = time.monotonic() + timeout
    problems: list[str] = []
    refused = busy = False
    for model in models():
        for body in _bodies(text):
            left = deadline - time.monotonic()
            if left < 2:
                break
            try:
                response = httpx.post(ENDPOINT.format(model=model), headers={"x-goog-api-key": settings.gemini_api_key}, json=body, timeout=min(left, 35.0))
            except httpx.HTTPError as error:
                problems.append(f"{model}: Network problem: {error.__class__.__name__}")
                break  # a slow or unreachable model: go to the next one rather than repeat the wait
            if response.status_code == 200:
                try:
                    audio = _audio_from(response.json())
                except VoiceUnavailableError as error:
                    problems.append(f"{model}: {error.detail}")
                    break
                _remember(key, audio)
                return audio, model
            problems.append(f"{model}: {_why(response)}")
            if response.status_code in (401, 403):
                refused = True
                break
            if response.status_code == 429 or response.status_code >= 500:
                busy = True
                break
            if response.status_code == 400:
                continue  # probably the other voice field layout: try it, then the next model
            break  # 404 and the rest: this model is not for this key
    detail = " | ".join(problems)[:700]
    if refused:
        raise VoiceUnavailableError("The voice service refused the site's key. The owner needs to check it.", detail)
    if busy:
        raise VoiceUnavailableError("The voice is busy right now. Please try again in a moment.", detail)
    raise VoiceUnavailableError("The voice could not read this aloud. Please try again later.", detail)
