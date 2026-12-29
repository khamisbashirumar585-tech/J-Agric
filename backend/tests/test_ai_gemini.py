import base64
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core import ai
from app.core.ai import AIUnavailableError, GeminiProvider, get_ai_provider
from app.core.config import settings
from app.core.database import SessionLocal, engine
from app.core.security import create_access_token
from app.main import app
from app.models import Base
from app.models.entities import User, UserRole

Base.metadata.create_all(bind=engine)
client = TestClient(app)


def answer(text: str, **extra) -> dict:
    return {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}, "finishReason": "STOP", **extra}]}


class FakeGemini:
    """Stands in for httpx.post. Records every call and answers from a queue of (status, json) pairs."""

    def __init__(self, *replies: tuple[int, dict]) -> None:
        self.replies = list(replies) or [(200, answer("Plant early."))]
        self.calls: list[dict] = []

    def __call__(self, url, headers=None, json=None, timeout=None):
        self.calls.append({"url": url, "headers": headers, "json": json})
        status, body = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return httpx.Response(status, json=body, request=httpx.Request("POST", url))


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(ai.time, "sleep", lambda _seconds: None)


def provider(fake: FakeGemini, monkeypatch, **kwargs) -> GeminiProvider:
    monkeypatch.setattr(ai.httpx, "post", fake)
    return GeminiProvider("test-key", kwargs.get("model", "gemini-test"), kwargs.get("fallback", ""))


def test_reply_sends_key_in_header_system_prompt_and_alternating_roles(monkeypatch) -> None:
    fake = FakeGemini()
    gemini = provider(fake, monkeypatch)
    history = [
        {"role": "assistant", "content": "Welcome"},          # leading assistant turn is dropped
        {"role": "user", "content": "What is millet?"},
        {"role": "assistant", "content": "A grain."},
        {"role": "user", "content": "When to plant?"},       # two user turns in a row are merged
    ]
    text = gemini.reply("And in Hausa areas?", history, "en")
    assert text == "Plant early."

    call = fake.calls[0]
    assert call["url"].endswith("/models/gemini-test:generateContent")
    assert call["headers"] == {"x-goog-api-key": "test-key"}
    assert "test-key" not in call["url"]
    body = call["json"]
    assert "J-AGRIC AI" in body["systemInstruction"]["parts"][0]["text"]
    assert "Reply in English" in body["systemInstruction"]["parts"][0]["text"]
    roles = [turn["role"] for turn in body["contents"]]
    assert roles == ["user", "model", "user"]
    assert "When to plant?" in body["contents"][2]["parts"][0]["text"]
    assert "And in Hausa areas?" in body["contents"][2]["parts"][0]["text"]
    assert body["generationConfig"]["maxOutputTokens"] >= 2048


def test_reply_in_hausa_and_photo_is_sent_as_inline_data(monkeypatch) -> None:
    fake = FakeGemini()
    gemini = provider(fake, monkeypatch)
    gemini.reply("Menene wannan?", [], "ha", image=(b"\xff\xd8jpegbytes", "image/jpeg"))
    body = fake.calls[0]["json"]
    system = body["systemInstruction"]["parts"][0]["text"]
    assert "Reply in Hausa" in system and "attached a photo" in system
    parts = body["contents"][-1]["parts"]
    assert parts[0]["inlineData"]["mimeType"] == "image/jpeg"
    assert base64.b64decode(parts[0]["inlineData"]["data"]) == b"\xff\xd8jpegbytes"
    assert parts[1]["text"] == "Menene wannan?"


def test_thought_parts_are_not_shown_to_farmers(monkeypatch) -> None:
    reply = {"candidates": [{"content": {"parts": [{"text": "private reasoning", "thought": True}, {"text": "Water in the evening."}]}}]}
    gemini = provider(FakeGemini((200, reply)), monkeypatch)
    assert gemini.reply("Irrigation?", [], "en") == "Water in the evening."


def test_generate_returns_text_with_room_for_thinking(monkeypatch) -> None:
    fake = FakeGemini((200, answer('{"ok": true}')))
    gemini = provider(fake, monkeypatch)
    assert gemini.generate("system text", "prompt text", image=(b"img", "image/png"), max_tokens=1600) == '{"ok": true}'
    body = fake.calls[0]["json"]
    assert body["systemInstruction"]["parts"][0]["text"] == "system text"
    assert body["generationConfig"]["maxOutputTokens"] >= 3000
    assert body["contents"][0]["parts"][0]["inlineData"]["mimeType"] == "image/png"


def test_missing_key_and_blocked_or_empty_answers_are_clear_errors(monkeypatch) -> None:
    with pytest.raises(AIUnavailableError, match="not configured"):
        GeminiProvider("", "gemini-test").reply("hi", [], "en")

    blocked = provider(FakeGemini((200, {"promptFeedback": {"blockReason": "SAFETY"}})), monkeypatch)
    with pytest.raises(AIUnavailableError, match="different words"):
        blocked.reply("hi", [], "en")

    ran_out = provider(FakeGemini((200, {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": []}}]})), monkeypatch)
    with pytest.raises(AIUnavailableError, match="did not return an answer"):
        ran_out.reply("hi", [], "en")


@pytest.mark.parametrize(
    "status,body,expected",
    [
        (403, {"error": {"message": "denied"}}, "not set up correctly"),
        (400, {"error": {"message": "API key not valid. Please pass a valid API key."}}, "not set up correctly"),
        (429, {"error": {"message": "quota"}}, "busy"),
        (404, {"error": {"message": "model not found"}}, "model is not available"),
    ],
)
def test_http_errors_become_safe_messages(monkeypatch, status, body, expected) -> None:
    gemini = provider(FakeGemini((status, body)), monkeypatch)
    with pytest.raises(AIUnavailableError, match=expected) as caught:
        gemini.reply("hi", [], "en")
    assert "test-key" not in str(caught.value)


def test_unknown_model_falls_back_once(monkeypatch) -> None:
    fake = FakeGemini((404, {"error": {"message": "not found"}}), (200, answer("From the fallback.")))
    gemini = provider(fake, monkeypatch, model="gemini-new", fallback="gemini-old")
    assert gemini.reply("hi", [], "en") == "From the fallback."
    assert [call["url"].split("/models/")[1].split(":")[0] for call in fake.calls] == ["gemini-new", "gemini-old"]


def test_server_error_is_retried_once(monkeypatch) -> None:
    fake = FakeGemini((503, {"error": {"message": "overloaded"}}), (200, answer("Second try worked.")))
    gemini = provider(fake, monkeypatch)
    assert gemini.reply("hi", [], "en") == "Second try worked."
    assert len(fake.calls) == 2


def test_network_failure_is_a_safe_message(monkeypatch) -> None:
    def boom(*_args, **_kwargs):
        raise httpx.ConnectTimeout("slow")

    monkeypatch.setattr(ai.httpx, "post", boom)
    with pytest.raises(AIUnavailableError, match="did not answer"):
        GeminiProvider("test-key", "gemini-test").reply("hi", [], "en")


def test_provider_choice_comes_from_settings(monkeypatch) -> None:
    monkeypatch.setattr(settings, "ai_provider", " Gemini ")
    monkeypatch.setattr(settings, "gemini_api_key", "k")
    chosen = get_ai_provider()
    assert isinstance(chosen, GeminiProvider) and chosen.name == "gemini"
    monkeypatch.setattr(settings, "ai_provider", "stub")
    assert get_ai_provider().name == "stub"


def test_chat_endpoint_uses_gemini_and_is_not_demo_mode(monkeypatch) -> None:
    fake = FakeGemini((200, answer("Dry the maize to 13 percent moisture before storing.")))
    monkeypatch.setattr(ai.httpx, "post", fake)
    monkeypatch.setattr(settings, "ai_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")

    db = SessionLocal()
    user = User(id=uuid.uuid4(), full_name="Gemini Farmer", phone=f"+23478{uuid.uuid4().int % 100000000:08d}", password_hash="unused", role=UserRole.FARMER)
    db.add(user)
    db.commit()
    headers = {"Authorization": f"Bearer {create_access_token(user.id, 'farmer')}"}
    db.close()

    assert client.get("/ai/status").json() == {"provider": "gemini", "demo_mode": False}
    sent = client.post("/ai/chat", headers=headers, json={"message": "How do I store maize?", "language": "en"})
    assert sent.status_code == 200
    data = sent.json()
    assert data["provider"] == "gemini"
    assert "13 percent" in data["reply"]

    follow = client.post("/ai/chat", headers=headers, json={"message": "And groundnut?", "language": "en", "conversation_id": data["conversation_id"]})
    assert follow.status_code == 200
    # The second request carried the first exchange as history, with Gemini's role names.
    roles = [turn["role"] for turn in fake.calls[-1]["json"]["contents"]]
    assert roles == ["user", "model", "user"]


def test_gemini_failure_gives_503_not_a_crash(monkeypatch) -> None:
    monkeypatch.setattr(ai.httpx, "post", FakeGemini((429, {"error": {"message": "quota"}})))
    monkeypatch.setattr(settings, "ai_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    db = SessionLocal()
    user = User(id=uuid.uuid4(), full_name="Busy Farmer", phone=f"+23479{uuid.uuid4().int % 100000000:08d}", password_hash="unused", role=UserRole.FARMER)
    db.add(user)
    db.commit()
    headers = {"Authorization": f"Bearer {create_access_token(user.id, 'farmer')}"}
    db.close()
    response = client.post("/ai/chat", headers=headers, json={"message": "hello", "language": "en"})
    assert response.status_code == 503
    assert "busy" in response.json()["detail"]


def test_crop_doctor_runs_on_gemini_with_the_photo(monkeypatch) -> None:
    import io
    import json

    from PIL import Image

    png = io.BytesIO()
    Image.new("RGB", (64, 64), (40, 130, 60)).save(png, format="PNG")
    verdict = {
        "summary": "Likely caterpillars.",
        "possible_causes": [{"name": "Fall armyworm", "likelihood": "high", "why": "holes", "what_to_check": "funnel"}],
        "immediate_actions": ["Hand-pick"], "prevention": [], "avoid": [], "see_officer_if": ["Spreading"], "photo_note": "clear",
    }
    # Gemini often wraps JSON in a code fence; the app must still read it.
    fake = FakeGemini((200, answer("```json\n" + json.dumps(verdict) + "\n```")))
    monkeypatch.setattr(ai.httpx, "post", fake)
    monkeypatch.setattr(settings, "ai_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")

    db = SessionLocal()
    user = User(id=uuid.uuid4(), full_name="Doctor Farmer", phone=f"+23476{uuid.uuid4().int % 100000000:08d}", password_hash="unused", role=UserRole.FARMER)
    db.add(user)
    db.commit()
    headers = {"Authorization": f"Bearer {create_access_token(user.id, 'farmer')}"}
    db.close()

    response = client.post(
        "/ai/crop-doctor",
        data={"crop": "Maize", "symptoms": "Ragged holes in young leaves and sawdust droppings", "language": "en"},
        files={"image": ("leaf.png", png.getvalue(), "image/png")},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["demo_mode"] is False and body["provider"] == "gemini"
    assert body["possible_causes"][0]["name"] == "Fall armyworm"
    assert fake.calls[0]["json"]["contents"][0]["parts"][0]["inlineData"]["mimeType"] == "image/png"


def _staff(role: UserRole) -> dict:
    db = SessionLocal()
    try:
        user = User(full_name="AI Check Admin", phone=f"0805{uuid.uuid4().int % 10_000_000:07d}", password_hash="x", role=role, is_active=True)
        db.add(user)
        db.commit()
        return {"Authorization": f"Bearer {create_access_token(user.id, user.role.value)}"}
    finally:
        db.close()


def test_ai_check_is_state_level_only_and_never_shows_the_key(monkeypatch) -> None:
    monkeypatch.setattr(settings, "ai_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "SECRET-TEST-KEY")
    monkeypatch.setattr(settings, "gemini_model", "gemini-main")
    monkeypatch.setattr(settings, "gemini_fallback_model", "gemini-backup")
    monkeypatch.setattr(ai.time, "sleep", lambda _s: None)
    calls: list[dict] = []

    def main_model_missing(url, headers=None, json=None, timeout=None):  # stateless, because the two tests run at the same time
        calls.append({"url": url, "json": json, "timeout": timeout})
        if "gemini-main" in url:
            return httpx.Response(404, json={"error": {"message": "not found"}}, request=httpx.Request("POST", url))
        return httpx.Response(200, json=answer("Millet is planted in June."), request=httpx.Request("POST", url))

    fake = type("F", (), {"calls": calls})()
    monkeypatch.setattr(ai.httpx, "post", main_model_missing)
    assert client.post("/ai/check").status_code == 401
    assert client.post("/ai/check", headers=_staff(UserRole.LGA_ADMIN)).status_code == 403
    assert client.post("/ai/check", headers=_staff(UserRole.FARMER)).status_code == 403
    ok = client.post("/ai/check", headers=_staff(UserRole.STATE_ADMIN))
    assert ok.status_code == 200
    data = ok.json()
    assert "SECRET-TEST-KEY" not in ok.text
    assert data["provider"] == "gemini" and data["key_present"] is True
    assert [t["ok"] for t in data["tests"]] == [True, True] and data["tests"][0]["model_used"] == "gemini-backup"
    assert "backup model answered" in data["summary"]
    # the Hausa question really went out in Hausa mode
    assert any("Reply in Hausa" in c["json"]["systemInstruction"]["parts"][0]["text"] for c in fake.calls)


def test_ai_check_explains_a_bad_key_without_leaking_it(monkeypatch) -> None:
    monkeypatch.setattr(settings, "ai_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "SECRET-TEST-KEY")
    monkeypatch.setattr(ai.time, "sleep", lambda _s: None)
    monkeypatch.setattr(ai.httpx, "post", FakeGemini((400, {"error": {"message": "API key not valid. Please pass a valid API key. SECRET-TEST-KEY"}})))
    data = client.post("/ai/check", headers=_staff(UserRole.SUPER_ADMIN)).json()
    assert not any(t["ok"] for t in data["tests"]) and "did not answer" in data["summary"]
    assert "API key not valid" in data["tests"][0]["technical"] and "SECRET-TEST-KEY" not in str(data)
    assert data["tests"][0]["problem"].startswith("The AI assistant is not set up correctly")


def test_ai_check_says_what_is_missing(monkeypatch) -> None:
    h = _staff(UserRole.SUPER_ADMIN)
    monkeypatch.setattr(settings, "ai_provider", "stub")
    assert "still 'stub'" in client.post("/ai/check", headers=h).json()["summary"]
    monkeypatch.setattr(settings, "ai_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "")
    data = client.post("/ai/check", headers=h).json()
    assert data["key_present"] is False and "GEMINI_API_KEY is empty" in data["summary"] and data["tests"] == []


def test_ai_check_always_ends_even_if_google_never_answers(monkeypatch) -> None:
    import threading
    import time as real_time

    from app.api import ai_check

    monkeypatch.setattr(settings, "ai_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "SECRET-TEST-KEY")
    monkeypatch.setattr(ai_check, "DEADLINE_SECONDS", 1)
    monkeypatch.setattr(ai.httpx, "post", lambda *a, **k: threading.Event().wait(3) or (_ for _ in ()).throw(httpx.ReadTimeout("slow")))
    started = real_time.monotonic()
    data = client.post("/ai/check", headers=_staff(UserRole.SUPER_ADMIN)).json()
    assert real_time.monotonic() - started < 2.8          # did not wait for the slow calls
    assert not any(t["ok"] for t in data["tests"]) and "No answer within 1 seconds" in data["tests"][0]["problem"]


def test_a_quick_check_makes_one_attempt_per_model(monkeypatch) -> None:
    fake = FakeGemini((503, {"error": {"message": "overloaded"}}))
    gemini = provider(fake, monkeypatch)
    with pytest.raises(AIUnavailableError) as caught:
        gemini.probe("Hello", "en")
    assert len(fake.calls) == 1 and "HTTP 503" in caught.value.detail     # a normal chat would try twice
    with pytest.raises(AIUnavailableError):
        provider(fake, monkeypatch).reply("Hello", [], "en")
    assert len(fake.calls) == 3


def test_image_check_levels(monkeypatch) -> None:
    from app.core import images

    h = _staff(UserRole.STATE_ADMIN)
    assert client.post("/ai/check-image").status_code == 401
    assert client.post("/ai/check-image", headers=_staff(UserRole.LGA_ADMIN)).status_code == 403
    monkeypatch.setattr(settings, "image_provider", "none")
    assert "AI pictures are off" in client.post("/ai/check-image", headers=h).json()["summary"]
    monkeypatch.setattr(settings, "image_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "")
    assert "key for it is empty" in client.post("/ai/check-image", headers=h).json()["summary"]
    monkeypatch.setattr(settings, "gemini_api_key", "SECRET-TEST-KEY")

    png = base64.b64encode(b"\x89PNG-fake").decode()
    monkeypatch.setattr(images.httpx, "post", lambda url, headers=None, json=None, timeout=None: httpx.Response(
        200, json={"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "image/png", "data": png}}]}}]}, request=httpx.Request("POST", url)))
    ok = client.post("/ai/check-image", headers=h).json()
    assert ok["ok"] is True and ok["preview"].startswith("data:image/png;base64,") and "SECRET-TEST-KEY" not in str(ok)

    monkeypatch.setattr(images.httpx, "post", lambda url, headers=None, json=None, timeout=None: httpx.Response(
        403, json={"error": {"message": "Image generation is not available on the free tier. SECRET-TEST-KEY"}}, request=httpx.Request("POST", url)))
    bad = client.post("/ai/check-image", headers=h).json()
    assert bad["ok"] is False and "not available on the free tier" in bad["technical"] and "SECRET-TEST-KEY" not in str(bad)
    assert bad["problem"].startswith("The image service is not set up correctly")


def test_slow_main_model_falls_back_to_the_backup(monkeypatch) -> None:
    urls = []

    def post(url, headers=None, json=None, timeout=None):
        urls.append(url)
        if "gemini-slow" in url:
            raise httpx.ReadTimeout("slow")
        return httpx.Response(200, json=answer("Backup answered."), request=httpx.Request("POST", url))

    monkeypatch.setattr(ai.httpx, "post", post)
    gemini = GeminiProvider("test-key", "gemini-slow", "gemini-quick")
    assert gemini.probe("hi", "en") == "Backup answered."
    assert gemini.used_model == "gemini-quick" and len(urls) == 2

    # When both are slow the owner is told why, and the check still ends.
    monkeypatch.setattr(ai.httpx, "post", lambda *a, **k: (_ for _ in ()).throw(httpx.ReadTimeout("slow")))
    with pytest.raises(AIUnavailableError) as caught:
        GeminiProvider("test-key", "gemini-slow", "gemini-quick").probe("hi", "en")
    assert "ReadTimeout" in caught.value.detail


def test_gemini_3_gets_a_low_thinking_level_but_older_models_do_not(monkeypatch) -> None:
    fake = FakeGemini()
    gemini = provider(fake, monkeypatch, model="gemini-3.6-flash")
    gemini.reply("hi", [], "en")
    assert fake.calls[0]["json"]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "low"}

    older = FakeGemini()
    provider(older, monkeypatch, model="gemini-2.5-flash").reply("hi", [], "en")
    assert "thinkingConfig" not in older.calls[0]["json"]["generationConfig"]


def test_a_model_that_rejects_the_thinking_setting_is_asked_again_without_it(monkeypatch) -> None:
    fake = FakeGemini((400, {"error": {"message": "Thinking level is not supported for this model."}}), (200, answer("Fine.")))
    gemini = provider(fake, monkeypatch, model="gemini-3.9-odd")
    assert gemini.reply("hi", [], "en") == "Fine."
    assert "thinkingConfig" in fake.calls[0]["json"]["generationConfig"]
    assert "thinkingConfig" not in fake.calls[1]["json"]["generationConfig"]


def test_models_list_is_state_level_only_and_filters_to_gemini_generators(monkeypatch) -> None:
    monkeypatch.setattr(settings, "ai_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "SECRET-TEST-KEY")
    listing = {"models": [
        {"name": "models/gemini-3.6-flash", "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/gemini-3.1-flash-image", "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/text-embedding-004", "supportedGenerationMethods": ["embedContent"]},
        {"name": "models/gemini-old-embedder", "supportedGenerationMethods": ["embedContent"]},
    ]}
    monkeypatch.setattr(ai.httpx, "get", lambda url, params=None, headers=None, timeout=None: httpx.Response(200, json=listing, request=httpx.Request("GET", url)))
    assert client.get("/ai/models").status_code == 401
    assert client.get("/ai/models", headers=_staff(UserRole.LGA_ADMIN)).status_code == 403
    data = client.get("/ai/models", headers=_staff(UserRole.STATE_ADMIN)).json()
    assert data["ok"] is True and data["models"] == [{"name": "gemini-3.6-flash", "kind": "text"}, {"name": "gemini-3.1-flash-image", "kind": "picture"}]
    assert "SECRET-TEST-KEY" not in str(data)

    monkeypatch.setattr(ai.httpx, "get", lambda url, params=None, headers=None, timeout=None: httpx.Response(
        403, json={"error": {"message": "denied SECRET-TEST-KEY"}}, request=httpx.Request("GET", url)))
    bad = client.get("/ai/models", headers=_staff(UserRole.SUPER_ADMIN)).json()
    assert bad["ok"] is False and "HTTP 403" in bad["technical"] and "SECRET-TEST-KEY" not in str(bad)


def test_overloaded_main_model_503_falls_through_the_backup_chain(monkeypatch) -> None:
    urls = []

    def post(url, headers=None, json=None, timeout=None):
        model = url.split("/models/")[1].split(":")[0]
        urls.append(model)
        if model in ("gemini-a", "gemini-b"):
            return httpx.Response(503, json={"error": {"message": "This model is currently experiencing high demand."}}, request=httpx.Request("POST", url))
        return httpx.Response(200, json=answer("Third model answered."), request=httpx.Request("POST", url))

    monkeypatch.setattr(ai.httpx, "post", post)
    gemini = GeminiProvider("test-key", "gemini-a", "gemini-b, gemini-c, gemini-a")
    assert gemini.models == ["gemini-a", "gemini-b", "gemini-c"]
    assert gemini.probe("hi", "en") == "Third model answered."
    assert urls == ["gemini-a", "gemini-b", "gemini-c"] and gemini.used_model == "gemini-c"

    # When every model is overloaded the owner sees each model's reason, and no key.
    monkeypatch.setattr(ai.httpx, "post", lambda url, headers=None, json=None, timeout=None: httpx.Response(
        503, json={"error": {"message": "high demand test-key"}}, request=httpx.Request("POST", url)))
    with pytest.raises(AIUnavailableError) as caught:
        GeminiProvider("test-key", "gemini-a", "gemini-b").probe("hi", "en")
    assert "gemini-a: HTTP 503" in caught.value.detail and "gemini-b: HTTP 503" in caught.value.detail and "test-key" not in caught.value.detail
    assert "busy right now" in str(caught.value)


def test_a_quota_error_on_one_model_tries_the_next_but_a_bad_key_does_not(monkeypatch) -> None:
    fake = FakeGemini((429, {"error": {"message": "quota"}}), (200, answer("Next model.")))
    assert provider(fake, monkeypatch, model="gemini-a", fallback="gemini-b").reply("hi", [], "en") == "Next model."
    bad = FakeGemini((403, {"error": {"message": "denied"}}), (200, answer("never")))
    with pytest.raises(AIUnavailableError, match="not set up correctly"):
        provider(bad, monkeypatch, model="gemini-a", fallback="gemini-b").reply("hi", [], "en")
    assert len(bad.calls) == 1


def test_a_slow_model_is_raced_by_the_next_one_and_the_whole_call_stays_in_budget(monkeypatch) -> None:
    import threading
    import time as real_time

    started = {}

    def post(url, headers=None, json=None, timeout=None):
        model = url.split("/models/")[1].split(":")[0]
        started[model] = real_time.monotonic()
        if model == "gemini-a":
            threading.Event().wait(1.5)  # the main model hangs
            raise httpx.ReadTimeout("slow")
        return httpx.Response(200, json=answer("Quick backup."), request=httpx.Request("POST", url))

    monkeypatch.setattr(ai.httpx, "post", post)
    gemini = GeminiProvider("test-key", "gemini-a", "gemini-b")
    begun = real_time.monotonic()
    assert gemini._complete("s", [{"role": "user", "parts": [{"text": "hi"}]}], 100, timeout=5.0, attempts=1, budget=3.0, stagger=0.2) == "Quick backup."
    assert real_time.monotonic() - begun < 1.0 and gemini.used_model == "gemini-b"   # did not wait for the hanging model
    assert 0.15 < started["gemini-b"] - started["gemini-a"] < 0.6                     # asked while the first was still going


def test_when_every_model_hangs_the_call_ends_at_its_budget(monkeypatch) -> None:
    import threading
    import time as real_time

    monkeypatch.setattr(ai.httpx, "post", lambda *a, **k: threading.Event().wait(2.0) or (_ for _ in ()).throw(httpx.ReadTimeout("slow")))
    gemini = GeminiProvider("test-key", "gemini-a", "gemini-b,gemini-c")
    begun = real_time.monotonic()
    with pytest.raises(AIUnavailableError):
        gemini._complete("s", [{"role": "user", "parts": [{"text": "hi"}]}], 100, timeout=5.0, attempts=1, budget=0.8, stagger=0.2)
    assert real_time.monotonic() - begun < 1.5
