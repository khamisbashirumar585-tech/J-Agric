"""Privacy notice agreement, the public notice info, and clearing old locations."""
import random
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.retention import purge_old_locations
from app.main import app
from app.models.entities import AuditLog, CropCase, FarmerProfile, LocalGovernmentArea, User
from tests.test_features2 import World, report

client = TestClient(app)


@pytest.fixture()
def need_consent(monkeypatch):
    monkeypatch.setattr(settings, "require_privacy_consent", True)


def _register(**extra) -> dict:
    phone = f"0807{random.randint(1000000, 9999999)}"
    body = {"full_name": "Privacy Farmer", "phone": phone, "password": "FarmerPass123", **extra}
    registered = client.post("/auth/register", json=body)
    token = None
    if registered.status_code == 201:
        token = client.post("/auth/login", json={"phone": phone, "password": "FarmerPass123"}).json()["access_token"]
    return {"registered": registered, "headers": {"Authorization": f"Bearer {token}"} if token else {}}


def test_registration_needs_the_privacy_box_when_required(need_consent) -> None:
    refused = _register()["registered"]
    assert refused.status_code == 422 and "privacy notice" in refused.json()["detail"]
    ok = _register(privacy_accepted=True)
    assert ok["registered"].status_code == 201
    me = client.get("/auth/me", headers=ok["headers"]).json()
    assert me["privacy_current"] is True and me["privacy_accepted_at"]


def test_registration_without_the_rule_leaves_acceptance_open() -> None:
    plain = _register()
    assert plain["registered"].status_code == 201                      # the rule is off in the test settings
    me = client.get("/auth/me", headers=plain["headers"]).json()
    assert me["privacy_current"] is False and me["privacy_accepted_at"] is None  # a farmer who has not agreed is asked


def test_existing_farmer_can_accept_and_a_new_version_asks_again(monkeypatch) -> None:
    f = _register()
    h = f["headers"]
    assert client.get("/auth/me", headers=h).json()["privacy_current"] is False
    accepted = client.post("/auth/privacy/accept", headers=h)
    assert accepted.status_code == 200 and accepted.json()["privacy_current"] is True
    monkeypatch.setattr(settings, "privacy_version", "2099-01-01")
    assert client.get("/auth/me", headers=h).json()["privacy_current"] is False  # the notice changed
    assert client.post("/auth/privacy/accept", headers=h).json()["privacy_current"] is True
    assert client.post("/auth/privacy/accept").status_code == 401
    db = SessionLocal()
    try:
        assert db.query(AuditLog).filter(AuditLog.action == "user.privacy_accepted").count() >= 2
    finally:
        db.close()


def test_staff_are_never_asked_to_accept() -> None:
    w = World(False)
    assert client.get("/auth/me", headers=w.admin_h).json()["privacy_current"] is True


def test_privacy_info_is_public_and_matches_settings(monkeypatch) -> None:
    monkeypatch.setattr(settings, "privacy_contact", "  help@example.org ")
    monkeypatch.setattr(settings, "location_retention_days", 45)
    info = client.get("/privacy/info")
    assert info.status_code == 200
    data = info.json()
    assert data["contact"] == "help@example.org" and data["location_retention_days"] == 45 and data["version"] == settings.privacy_version
    assert "key" not in info.text.lower() and "secret" not in info.text.lower()


def test_old_locations_are_cleared_and_recent_ones_kept(monkeypatch) -> None:
    monkeypatch.setattr(settings, "location_retention_days", 90)
    w = World()
    old, fresh = w.farmer(), w.farmer()
    now = datetime.now(timezone.utc)
    db = SessionLocal()
    try:
        for who, when in ((old, now - timedelta(days=120)), (fresh, now - timedelta(days=10))):
            p = db.query(FarmerProfile).filter(FarmerProfile.user_id == who["id"]).one()
            p.latitude, p.longitude, p.location_accuracy_m, p.location_updated_at = 11.7, 9.3, 20.0, when
        db.commit()
        db.add(CropCase(user_id=old["id"], lga_id=w.lga.id, crop_text="maize", cause_key="rust", cause_name="Rust", source="t",
                        latitude=11.7, longitude=9.3, created_at=now - timedelta(days=120)))
        db.add(CropCase(user_id=fresh["id"], lga_id=w.lga.id, crop_text="maize", cause_key="rust", cause_name="Rust", source="t",
                        latitude=11.7, longitude=9.3, created_at=now - timedelta(days=5)))
        db.commit()
        cleared = purge_old_locations(db)
        assert cleared["profiles"] >= 1 and cleared["reports"] >= 1
        a = db.query(FarmerProfile).filter(FarmerProfile.user_id == old["id"]).one()
        b = db.query(FarmerProfile).filter(FarmerProfile.user_id == fresh["id"]).one()
        db.refresh(a), db.refresh(b)
        assert a.latitude is None and a.location_updated_at is None and a.community == "F2 Community"  # profile itself stays
        assert b.latitude == 11.7
        left = db.query(CropCase).filter(CropCase.lga_id == w.lga.id, CropCase.latitude.is_not(None)).count()
        assert left == 1
        monkeypatch.setattr(settings, "location_retention_days", 0)   # 0 = keep everything
        assert purge_old_locations(db) == {"profiles": 0, "reports": 0}
    finally:
        db.close()


def test_blank_ai_and_image_provider_mean_demo_and_off() -> None:
    from app.core.config import Settings

    blank = Settings(ai_provider="  ", image_provider="")
    assert blank.ai_provider == "stub" and blank.image_provider == "none"
    assert Settings(ai_provider="gemini").ai_provider == "gemini"
