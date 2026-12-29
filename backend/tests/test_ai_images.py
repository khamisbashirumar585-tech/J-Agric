import base64
import io
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.api import ai_assistant, ai_images
from app.core import images
from app.core.ai import AIProvider
from app.core.config import settings
from app.core.database import SessionLocal, engine
from app.core.images import GeminiImageProvider, ImageProvider, ImageUnavailableError, OpenAIImageProvider
from app.core.security import create_access_token
from app.main import app
from app.models import Base
from app.models.entities import User, UserRole

Base.metadata.create_all(bind=engine)
client = TestClient(app)

JPEG = io.BytesIO()
Image.new("RGB", (64, 64), (30, 120, 60)).save(JPEG, format="JPEG")
JPEG_BYTES = JPEG.getvalue()


def make_user() -> dict:
    db = SessionLocal()
    user = User(id=uuid.uuid4(), full_name="Image Farmer", phone=f"+23477{uuid.uuid4().int % 100000000:08d}", password_hash="unused", role=UserRole.FARMER)
    db.add(user)
    db.commit()
    headers = {"Authorization": f"Bearer {create_access_token(user.id, 'farmer')}"}
    db.close()
    return headers


class FakeImages(ImageProvider):
    name = "fake"
    model = "fake-1"

    def __init__(self) -> None:
        self.prompts: list[str] = []
        self.fail = False

    def generate(self, prompt):
        self.prompts.append(prompt)
        if self.fail:
            raise ImageUnavailableError("The image service is busy or out of credit. Please try again later.")
        return JPEG_BYTES, "image/jpeg"


BODY = {"crop_key": "maize", "quantity_kg": 2000, "budget": "low", "power": "none", "materials": ["Mud brick"]}


def test_pictures_say_plainly_when_no_service_is_connected() -> None:
    h = make_user()
    assert client.get("/ai/images/status", headers=h).json() == {"available": False, "provider": None}
    response = client.post("/ai/storage-design/image", headers=h, json=BODY)
    assert response.status_code == 503 and "not switched on" in response.json()["detail"]


def test_storage_picture_is_made_once_stored_and_private(monkeypatch) -> None:
    fake = FakeImages()
    monkeypatch.setattr(ai_images, "get_image_provider", lambda: fake)
    h, other = make_user(), make_user()

    first = client.post("/ai/storage-design/image", headers=h, json=BODY)
    assert first.status_code == 200 and first.json()["cached"] is False
    prompt = fake.prompts[0]
    assert "Maize".lower() in prompt.lower() and "2,000 kg" in prompt and "Mud brick" in prompt and "No people, no text" in prompt

    again = client.post("/ai/storage-design/image", headers=h, json=BODY)
    assert again.json()["cached"] is True and again.json()["image_id"] == first.json()["image_id"]
    assert len(fake.prompts) == 1  # not paid for twice

    picture = client.get(first.json()["url"], headers=h)
    assert picture.status_code == 200 and picture.content == JPEG_BYTES and picture.headers["content-type"] == "image/jpeg"
    assert client.get(first.json()["url"], headers=other).status_code == 404
    assert client.get(first.json()["url"]).status_code == 401
    assert client.post("/ai/storage-design/image", headers=h, json={**BODY, "crop_key": "nope"}).status_code == 422


def test_a_failed_picture_is_not_counted_and_the_daily_limit_applies(monkeypatch) -> None:
    fake = FakeImages()
    monkeypatch.setattr(ai_images, "get_image_provider", lambda: fake)
    monkeypatch.setattr(settings, "ai_daily_image_limit", 2)
    h = make_user()
    fake.fail = True
    for _ in range(4):
        assert client.post("/ai/storage-design/image", headers=h, json=BODY).status_code == 503
    fake.fail = False
    sizes = [500, 1000, 1500]
    codes = [client.post("/ai/storage-design/image", headers=h, json={**BODY, "quantity_kg": q}).status_code for q in sizes]
    assert codes == [200, 200, 429]


def _response(status: int, payload: dict | None = None) -> httpx.Response:
    return httpx.Response(status, json=payload or {}, request=httpx.Request("POST", "https://example.test"))


def test_openai_adapter_reads_the_picture_and_maps_errors(monkeypatch) -> None:
    sent = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        sent.update(url=url, headers=headers, json=json)
        return _response(200, {"data": [{"b64_json": base64.b64encode(JPEG_BYTES).decode()}]})

    monkeypatch.setattr(images.httpx, "post", fake_post)
    content, kind = OpenAIImageProvider("sk-test", "", "medium").generate("a granary")
    assert content == JPEG_BYTES and kind == "image/jpeg"
    assert sent["headers"]["Authorization"] == "Bearer sk-test" and sent["json"]["model"] == "gpt-image-1" and sent["json"]["prompt"] == "a granary"

    for status, words in ((401, "not set up"), (429, "busy or out of credit"), (400, "could not make"), (500, "not available")):
        monkeypatch.setattr(images.httpx, "post", lambda *a, _s=status, **k: _response(_s))
        with pytest.raises(ImageUnavailableError, match=words):
            OpenAIImageProvider("sk-test", "", "medium").generate("x")


def test_gemini_adapter_reads_the_picture(monkeypatch) -> None:
    sent = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        sent.update(url=url, headers=headers)
        return _response(200, {"candidates": [{"content": {"parts": [{"text": "here"}, {"inlineData": {"mimeType": "image/png", "data": base64.b64encode(b"PNGDATA").decode()}}]}}]})

    monkeypatch.setattr(images.httpx, "post", fake_post)
    content, kind = GeminiImageProvider("g-key", "").generate("a silo")
    assert content == b"PNGDATA" and kind == "image/png"
    assert "gemini-3.1-flash-image" in sent["url"] and sent["headers"] == {"x-goog-api-key": "g-key"}
    assert "g-key" not in sent["url"]  # the key travels in a header, never in the address

    monkeypatch.setattr(images.httpx, "post", lambda *a, **k: _response(200, {"candidates": [{"content": {"parts": [{"text": "sorry"}]}}]}))
    with pytest.raises(ImageUnavailableError):
        GeminiImageProvider("g-key", "").generate("x")


def test_provider_choice_follows_settings(monkeypatch) -> None:
    monkeypatch.setattr(settings, "image_provider", "openai")
    monkeypatch.setattr(settings, "openai_api_key", "")
    assert images.get_image_provider() is None  # no key, no provider
    monkeypatch.setattr(settings, "openai_api_key", "k")
    assert images.get_image_provider().name == "openai"
    monkeypatch.setattr(settings, "image_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "g")
    assert images.get_image_provider().name == "gemini"


# ------------------------------------------------------------------ photos in the assistant chat

class PhotoAI(AIProvider):
    name = "photo-fake"

    def __init__(self) -> None:
        self.image = "unset"

    def reply(self, message, history, language, image=None):
        self.image = image
        return "I can see leaves."


def photo_url(fmt="JPEG", size=(2000, 1500)) -> str:
    buf = io.BytesIO()
    Image.new("RGB", size, (20, 140, 60)).save(buf, format=fmt)
    return f"data:image/{fmt.lower()};base64," + base64.b64encode(buf.getvalue()).decode()


def test_chat_passes_a_shrunken_photo_to_the_ai(monkeypatch) -> None:
    fake = PhotoAI()
    monkeypatch.setattr(ai_assistant, "get_ai_provider", lambda: fake)
    h = make_user()
    response = client.post("/ai/chat", headers=h, json={"message": "What is wrong with my maize?", "image": photo_url()})
    assert response.status_code == 200 and response.json()["reply"] == "I can see leaves."
    data, media_type = fake.image
    assert media_type == "image/jpeg" and max(Image.open(io.BytesIO(data)).size) <= 1280

    messages = client.get(f"/ai/conversations/{response.json()['conversation_id']}/messages", headers=h).json()
    assert "[Photo attached]" in messages[0]["content"]

    fake.image = "unset"
    client.post("/ai/chat", headers=h, json={"message": "And now?", "conversation_id": response.json()["conversation_id"]})
    assert fake.image is None  # text-only messages are unchanged


def test_chat_rejects_a_file_that_is_not_a_photo() -> None:
    h = make_user()
    junk = "data:image/jpeg;base64," + base64.b64encode(b"not a picture").decode()
    assert client.post("/ai/chat", headers=h, json={"message": "Look at this", "image": junk}).status_code == 422


def test_demo_mode_is_honest_about_photos() -> None:
    h = make_user()
    reply = client.post("/ai/chat", headers=h, json={"message": "Look at my crop", "image": photo_url()}).json()["reply"]
    assert "cannot look at photos" in reply


def test_gemini_picture_tries_other_models_when_one_is_out_of_quota(monkeypatch) -> None:
    tried = []
    png = base64.b64encode(b"PNGDATA").decode()

    def fake_post(url, headers=None, json=None, timeout=None):
        model = url.split("/models/")[1].split(":")[0]
        tried.append(model)
        if model == "gemini-3.1-flash-image":
            return _response(429, {"error": {"message": "You exceeded your current quota"}})
        return _response(200, {"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "image/png", "data": png}}]}}]})

    monkeypatch.setattr(images.httpx, "post", fake_post)
    provider = GeminiImageProvider("g-key", "")
    assert provider.generate("a silo")[0] == b"PNGDATA"
    assert tried == ["gemini-3.1-flash-image", "gemini-3.1-flash-lite-image"] and provider.model == "gemini-3.1-flash-lite-image"


def test_gemini_picture_owner_chosen_model_is_used_alone_and_all_reasons_are_reported(monkeypatch) -> None:
    tried = []

    def always_quota(url, headers=None, json=None, timeout=None):
        tried.append(url.split("/models/")[1].split(":")[0])
        return _response(429, {"error": {"message": "You exceeded your current quota g-key"}})

    monkeypatch.setattr(images.httpx, "post", always_quota)
    with pytest.raises(ImageUnavailableError) as one:
        GeminiImageProvider("g-key", "my-model").generate("x")
    assert tried == ["my-model"] and "g-key" not in one.value.detail

    tried.clear()
    with pytest.raises(ImageUnavailableError) as many:
        GeminiImageProvider("g-key", "").generate("x")
    assert len(tried) == 3 and "gemini-3.1-flash-image" in many.value.detail and "gemini-2.5-flash-image" in many.value.detail
    assert "g-key" not in many.value.detail
