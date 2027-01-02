"""AI voice: model fallback, audio formats, limits, privacy of the key."""
import base64
import io
import wave

import httpx
import pytest

from app.core import voice
from app.core.config import settings
from tests.test_features2 import World, client


def _pcm(seconds: float = 0.2) -> bytes:
    return b"\x01\x00" * int(24000 * seconds)


def _wav_bytes() -> bytes:
    return voice._wav(_pcm(), 24000)


def _reply(audio: bytes, mime: str) -> httpx.Response:
    body = {"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": mime, "data": base64.b64encode(audio).decode()}}]}}]}
    return httpx.Response(200, json=body)


def _error(code: int, message: str = "nope") -> httpx.Response:
    return httpx.Response(code, json={"error": {"message": message}})


class Net:
    def __init__(self, plan):
        self.plan, self.calls = list(plan), []

    def __call__(self, url, headers=None, json=None, timeout=None):
        self.calls.append((url.split("/models/")[1].split(":")[0], json))
        item = self.plan.pop(0) if self.plan else _error(500)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "test-key-123")
    monkeypatch.setattr(settings, "tts_provider", "auto")
    monkeypatch.setattr(settings, "tts_model", "tts-main")
    monkeypatch.setattr(settings, "tts_fallback_model", "tts-backup,tts-old")
    voice.clear_cache()

    def use(plan):
        net = Net(plan)
        monkeypatch.setattr(httpx, "post", net)
        return net
    return use


def test_wav_is_returned_as_is_and_pcm_is_wrapped(on) -> None:
    net = on([_reply(_wav_bytes(), "audio/wav")])
    audio, model = voice.synthesize("Sannu", "ha")
    assert model == "tts-main" and audio[:4] == b"RIFF" and net.calls[0][1]["generationConfig"]["responseModalities"] == ["AUDIO"]
    voice.clear_cache()
    on([_reply(_pcm(), "audio/L16;codec=pcm;rate=24000")])
    audio, _ = voice.synthesize("Sannu", "ha")
    with wave.open(io.BytesIO(audio)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, 24000)


def test_falls_through_models_and_voice_field_layouts(on) -> None:
    net = on([_error(404, "model not found"), _error(400, "unknown field voice"), _reply(_wav_bytes(), "audio/wav")])
    _, model = voice.synthesize("Sannu", "ha")
    assert model == "tts-backup"
    assert [c[0] for c in net.calls] == ["tts-main", "tts-backup", "tts-backup"]
    voiceconfig = [c[1]["generationConfig"]["speechConfig"]["voiceConfig"] for c in net.calls]
    assert "voice" in voiceconfig[1] and "prebuiltVoiceConfig" in voiceconfig[2]


def test_busy_and_timeouts_move_on_then_report_busy(on) -> None:
    on([httpx.ReadTimeout("slow"), _error(503, "high demand"), _error(429, "quota")])
    with pytest.raises(voice.VoiceUnavailableError) as caught:
        voice.synthesize("Sannu", "ha")
    assert "busy" in str(caught.value) and "tts-main" in caught.value.detail and "test-key-123" not in caught.value.detail


def test_refused_key_is_reported_and_redacted(on) -> None:
    on([_error(403, "API key test-key-123 is not valid")])
    with pytest.raises(voice.VoiceUnavailableError) as caught:
        voice.synthesize("Sannu", "ha")
    assert "refused" in str(caught.value) and "test-key-123" not in caught.value.detail


def test_clean_text_removes_marks_and_long_text_is_cut_at_a_sentence() -> None:
    assert voice.clean_text("**Water** the crop. See https://x.org/a  now\n- one\n- two") == "Water the crop. See now one two"
    long = ("This is a sentence. " * 200)
    cut = voice.clean_text(long)
    assert len(cut) <= voice.MAX_CHARS and cut.endswith(".")


def test_speak_endpoint_caches_and_limits(on, monkeypatch) -> None:
    monkeypatch.setattr(settings, "tts_daily_limit", 2)
    net = on([_reply(_wav_bytes(), "audio/wav")] * 5)
    farmer = World().farmer()["headers"]
    assert client.get("/ai/voice/status", headers=farmer).json() == {"available": True}
    r = client.post("/ai/speak", json={"text": "Gero yana bukatar ruwa.", "language": "ha"}, headers=farmer)
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav" and r.content[:4] == b"RIFF"
    assert client.post("/ai/speak", json={"text": "Gero yana bukatar ruwa.", "language": "ha"}, headers=farmer).status_code == 200
    assert len(net.calls) == 1, "the second play must come from memory"
    assert client.post("/ai/speak", json={"text": "Wani rubutu na biyu.", "language": "ha"}, headers=farmer).status_code == 200
    third = client.post("/ai/speak", json={"text": "Rubutu na uku.", "language": "ha"}, headers=farmer)
    assert third.status_code == 429 and "limit" in third.json()["detail"]
    assert client.post("/ai/speak", json={"text": "Gero yana bukatar ruwa.", "language": "ha"}, headers=farmer).status_code == 200  # cached: free


def test_speak_needs_sign_in_and_switch(on, monkeypatch) -> None:
    assert client.post("/ai/speak", json={"text": "hi", "language": "en"}).status_code == 401
    farmer = World().farmer()["headers"]
    assert client.post("/ai/speak", json={"text": "  *** ", "language": "en"}, headers=farmer).status_code == 422
    monkeypatch.setattr(settings, "tts_provider", "none")
    assert client.get("/ai/voice/status", headers=farmer).json() == {"available": False}
    assert client.post("/ai/speak", json={"text": "hi", "language": "en"}, headers=farmer).status_code == 503


def test_owner_voice_check(on) -> None:
    world = World()
    on([_reply(_wav_bytes(), "audio/wav")])
    r = client.post("/ai/check-voice", headers=world.state_h).json()
    assert r["ok"] and r["preview"].startswith("data:audio/wav;base64,") and r["model_used"] == "tts-main"
    assert client.post("/ai/check-voice", headers=world.officer_h).status_code == 403
    on([_error(403, "bad key")])
    bad = client.post("/ai/check-voice", headers=world.state_h).json()
    assert not bad["ok"] and "refused" in bad["problem"] and "test-key-123" not in str(bad)
