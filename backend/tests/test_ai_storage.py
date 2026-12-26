import json
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.ai import AIProvider
from app.core.config import settings
from app.core.database import SessionLocal, engine
from app.core.security import create_access_token
from app.main import app
from app.models import Base
from app.models.entities import Notification, User, UserRole

Base.metadata.create_all(bind=engine)
client = TestClient(app)

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40


def make_user() -> dict:
    db = SessionLocal()
    user = User(
        id=uuid.uuid4(), full_name="Store Farmer", phone=f"+23478{uuid.uuid4().int % 100000000:08d}",
        password_hash="unused", role=UserRole.FARMER,
    )
    db.add(user)
    db.commit()
    headers = {"Authorization": f"Bearer {create_access_token(user.id, 'farmer')}"}
    user_id = user.id
    db.close()
    return {"id": user_id, "headers": headers}


class FakeAI(AIProvider):
    name = "fake"

    def __init__(self, answer: str) -> None:
        self.answer = answer
        self.seen: list[tuple] = []

    def reply(self, message, history, language):
        return self.answer

    def generate(self, system, prompt, image=None, max_tokens=1600):
        self.seen.append((system, prompt, image))
        return self.answer


def test_crop_list_is_public_and_covers_key_crops() -> None:
    crops = {c["key"]: c for c in client.get("/storage/crops").json()}
    assert {"maize", "millet", "sorghum", "cowpea", "groundnut", "onion", "tomato"} <= set(crops)
    assert crops["maize"]["max_moisture"] == 13


def test_storage_designer_calculates_sizes_and_picks_sensible_types() -> None:
    user = make_user()

    def design(items, **extra):
        body = {"items": items, "budget": "low", "power": "none", **extra}
        response = client.post("/ai/storage-design", json=body, headers=user["headers"])
        assert response.status_code == 200, response.text
        return response.json()

    small_maize = design([{"crop_key": "maize", "quantity_kg": 1500}])
    assert small_maize["demo_mode"] is True
    assert small_maize["designs"][0]["design"]["type"] == "hermetic_bags"
    assert small_maize["designs"][0]["design"]["dimensions"]["bags_100kg"] == 15

    silo = design([{"crop_key": "sorghum", "quantity_kg": 4000}], budget="medium")["designs"][0]["design"]
    assert silo["type"] == "metal_silo"
    # volume = 4000 / 750 * 1.2 = 6.4 m3 across the silos, so capacity per silo times count covers the grain
    assert silo["dimensions"]["silos"] * silo["dimensions"]["capacity_each_kg"] >= 3990

    mixed = design([{"crop_key": "tomato", "quantity_kg": 300}, {"crop_key": "onion", "quantity_kg": 2000}])
    assert [d["design"]["type"] for d in mixed["designs"]] == ["evaporative_cooler", "rack_shed"]


def test_storage_designer_rejects_unknown_crop_and_bad_quantity_and_anonymous() -> None:
    user = make_user()
    assert client.post("/ai/storage-design", json={"items": [{"crop_key": "gold", "quantity_kg": 100}]}, headers=user["headers"]).status_code == 422
    assert client.post("/ai/storage-design", json={"items": [{"crop_key": "maize", "quantity_kg": 5}]}, headers=user["headers"]).status_code == 422
    assert client.post("/ai/storage-design", json={"items": [{"crop_key": "maize", "quantity_kg": 500}]}).status_code == 401


def test_storage_designer_uses_ai_text_but_keeps_calculated_numbers(monkeypatch) -> None:
    fake = FakeAI(json.dumps({"designs": [{
        "crop_key": "maize", "overview": "Good fit.", "local_adaptation": "Use mud bricks.",
        "tips": ["Dry well"], "mistakes_to_avoid": ["Damp grain"],
        "type": "warehouse", "dimensions": {"bags_100kg": 999},
    }]}))
    monkeypatch.setattr("app.api.ai_tools.get_ai_provider", lambda: fake)
    user = make_user()
    result = client.post("/ai/storage-design", json={"items": [{"crop_key": "maize", "quantity_kg": 1500}]}, headers=user["headers"]).json()
    assert result["demo_mode"] is False and result["provider"] == "fake"
    item = result["designs"][0]
    assert item["ai"]["overview"] == "Good fit." and item["ai"]["tips"] == ["Dry well"]
    assert item["design"]["type"] == "hermetic_bags" and item["design"]["dimensions"]["bags_100kg"] == 15  # AI cannot change the numbers


def test_unreadable_ai_answer_is_a_clean_503(monkeypatch) -> None:
    monkeypatch.setattr("app.api.ai_tools.get_ai_provider", lambda: FakeAI("sorry, no json here"))
    user = make_user()
    response = client.post("/ai/storage-design", json={"items": [{"crop_key": "maize", "quantity_kg": 1500}]}, headers=user["headers"])
    assert response.status_code == 503


def test_crop_doctor_demo_photo_validation_and_ai(monkeypatch) -> None:
    user = make_user()
    data = {"crop": "Maize", "symptoms": "Ragged holes in young leaves and sawdust droppings in the funnel", "language": "en"}
    demo = client.post("/ai/crop-doctor", data=data, files={"image": ("leaf.png", PNG, "image/png")}, headers=user["headers"])
    assert demo.status_code == 200, demo.text
    body = demo.json()
    assert body["demo_mode"] is True and "armyworm" in body["possible_causes"][0]["name"].lower()
    assert "chemical" not in json.dumps(body["immediate_actions"]).lower()

    bad = client.post("/ai/crop-doctor", data=data, files={"image": ("x.png", b"not an image at all", "image/png")}, headers=user["headers"])
    assert bad.status_code == 422
    short = client.post("/ai/crop-doctor", data={"symptoms": "bad"}, headers=user["headers"])
    assert short.status_code == 422
    assert client.post("/ai/crop-doctor", data=data).status_code == 401

    fake = FakeAI(json.dumps({
        "summary": "Likely caterpillars.",
        "possible_causes": [{"name": "Fall armyworm", "likelihood": "HIGH", "why": "holes", "what_to_check": "funnel"}, {"nope": 1}],
        "immediate_actions": ["Hand-pick", ""], "prevention": [], "avoid": ["Do not spray blindly"], "see_officer_if": ["Spreading"],
        "photo_note": "Photo was clear",
    }))
    monkeypatch.setattr("app.api.ai_tools.get_ai_provider", lambda: fake)
    real = client.post("/ai/crop-doctor", data=data, files={"image": ("leaf.png", PNG, "image/png")}, headers=user["headers"]).json()
    assert real["demo_mode"] is False and real["possible_causes"][0]["likelihood"] == "high"
    assert len(real["possible_causes"]) == 1 and real["immediate_actions"] == ["Hand-pick"]
    assert fake.seen[0][2] is not None and fake.seen[0][2][1] == "image/png"  # the photo reached the AI


def test_daily_limit_for_ai_tools(monkeypatch) -> None:
    monkeypatch.setattr(settings, "ai_daily_tool_limit", 2)
    user = make_user()
    body = {"items": [{"crop_key": "maize", "quantity_kg": 500}]}
    assert client.post("/ai/storage-design", json=body, headers=user["headers"]).status_code == 200
    assert client.post("/ai/storage-design", json=body, headers=user["headers"]).status_code == 200
    assert client.post("/ai/storage-design", json=body, headers=user["headers"]).status_code == 429


def test_storage_monitoring_alerts_ownership_and_sensor() -> None:
    owner, other = make_user(), make_user()
    unit = client.post("/storage/units", json={"name": "Main store", "crop_key": "maize", "quantity_kg": 2000}, headers=owner["headers"])
    assert unit.status_code == 201, unit.text
    unit_id = unit.json()["id"]
    assert unit.json()["status"] == "unknown"

    # needs at least one value
    assert client.post(f"/storage/units/{unit_id}/readings", json={}, headers=owner["headers"]).status_code == 422

    ok = client.post(f"/storage/units/{unit_id}/readings", json={"temperature_c": 24, "humidity_pct": 55, "grain_moisture_pct": 12}, headers=owner["headers"]).json()
    assert ok["status"] == "ok"

    bad = client.post(f"/storage/units/{unit_id}/readings", json={"temperature_c": 33, "humidity_pct": 80}, headers=owner["headers"]).json()
    assert bad["status"] == "danger" and len(bad["messages"]) == 2

    def alerts():
        db = SessionLocal()
        try:
            return db.query(Notification).filter(Notification.user_id == owner["id"], Notification.type == "storage_alert").count()
        finally:
            db.close()

    assert alerts() == 1
    client.post(f"/storage/units/{unit_id}/readings", json={"temperature_c": 34, "humidity_pct": 82}, headers=owner["headers"])
    assert alerts() == 1  # same problem again: no alert spam

    # other farmers cannot see or write to the store
    assert client.get(f"/storage/units/{unit_id}", headers=other["headers"]).status_code == 404
    assert client.post(f"/storage/units/{unit_id}/readings", json={"temperature_c": 20}, headers=other["headers"]).status_code == 404
    assert client.get("/storage/units", headers=other["headers"]).json() == []

    # sensor key: shown once, works without sign-in, rejects bad keys
    key = client.post(f"/storage/units/{unit_id}/device-key", headers=owner["headers"]).json()["device_key"]
    assert client.post("/storage/ingest", json={"temperature_c": 22, "humidity_pct": 50}).status_code == 401
    assert client.post("/storage/ingest", json={"temperature_c": 22}, headers={"X-Device-Key": "jsk_wrong"}).status_code == 401
    sensor = client.post("/storage/ingest", json={"temperature_c": 22, "humidity_pct": 50}, headers={"X-Device-Key": key})
    assert sensor.status_code == 201 and sensor.json()["status"] == "ok"
    detail = client.get(f"/storage/units/{unit_id}", headers=owner["headers"]).json()
    assert detail["readings"][0]["source"] == "sensor" and detail["has_sensor"] is True
    assert key not in json.dumps(detail) and "device_key_hash" not in detail  # the secret is never shown again

    # demo advice
    advice = client.post(f"/storage/units/{unit_id}/advice", headers=owner["headers"])
    assert advice.status_code == 200 and advice.json()["demo_mode"] is True

    # removing the store kills the sensor key
    assert client.delete(f"/storage/units/{unit_id}", headers=owner["headers"]).status_code == 204
    assert client.post("/storage/ingest", json={"temperature_c": 22}, headers={"X-Device-Key": key}).status_code == 401
    assert client.get("/storage/units", headers=owner["headers"]).json() == []


def test_fresh_crop_too_cold_and_dry_is_flagged() -> None:
    owner = make_user()
    unit_id = client.post("/storage/units", json={"name": "Tomato cooler", "crop_key": "tomato", "quantity_kg": 100}, headers=owner["headers"]).json()["id"]
    result = client.post(f"/storage/units/{unit_id}/readings", json={"temperature_c": 5, "humidity_pct": 60}, headers=owner["headers"]).json()
    assert result["status"] in ("warning", "danger") and len(result["messages"]) == 2


def test_anthropic_provider_sends_photo_and_system_prompt(monkeypatch) -> None:
    """Checks the real provider builds a correct request (image block + prompt) without calling the network."""
    import anthropic

    from app.core.ai import AnthropicProvider

    captured: dict = {}

    class Block:
        type = "text"
        text = '{"summary": "ok"}'

    class Messages:
        def create(self, **kwargs):
            captured.update(kwargs)
            return type("Response", (), {"content": [Block()]})()

    class FakeClient:
        def __init__(self, **kwargs):
            self.messages = Messages()

    monkeypatch.setattr(anthropic, "Anthropic", FakeClient)
    provider = AnthropicProvider("sk-test", "claude-test-model")
    text = provider.generate("SYSTEM", "PROMPT", (b"\x89PNG\r\n\x1a\nxx", "image/png"), max_tokens=500)
    assert text == '{"summary": "ok"}'
    assert captured["model"] == "claude-test-model" and captured["system"] == "SYSTEM" and captured["max_tokens"] == 500
    blocks = captured["messages"][0]["content"]
    assert blocks[0]["type"] == "image" and blocks[0]["source"]["media_type"] == "image/png" and blocks[0]["source"]["data"]
    assert blocks[1] == {"type": "text", "text": "PROMPT"}
