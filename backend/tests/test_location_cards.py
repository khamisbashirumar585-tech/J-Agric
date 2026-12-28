import json
import random
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.identity import encrypt_nin, hash_nin
from app.core.security import create_access_token
from app.main import app
from app.models.entities import AuditLog, FarmerIdentity, FarmerProfile, LocalGovernmentArea, User, UserRole, Ward
from tests.helpers import make_farmer_profile

client = TestClient(app)


def headers(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(user.id, user.role.value)}"}


@pytest.fixture()
def require_location(monkeypatch):
    monkeypatch.setattr(settings, "require_farmer_location", True)


# ------------------------------------------------------------------ location at registration and while using the app

def _register_and_sign_in(**extra) -> dict:
    phone = f"0806{random.randint(1000000, 9999999)}"
    body = {"full_name": "Location Farmer", "phone": phone, "password": "FarmerPass123", **extra}
    registered = client.post("/auth/register", json=body)
    if registered.status_code != 201:
        return {"registered": registered}
    token = client.post("/auth/login", json={"phone": phone, "password": "FarmerPass123"}).json()["access_token"]
    return {"registered": registered, "headers": {"Authorization": f"Bearer {token}"}}


def _profile_body(db_lga_ward: tuple[str, str], **extra) -> dict:
    lga_id, ward_id = db_lga_ward
    return {"lga_id": lga_id, "ward_id": ward_id, "community": "Dutse", "farming_type": "Crop", **extra}


def _an_lga_and_ward() -> tuple[str, str]:
    db = SessionLocal()
    try:
        run = uuid.uuid4().hex[:8]
        lga = LocalGovernmentArea(id=uuid.uuid4(), name=f"Loc LGA {run}", code=f"LC-{run}", is_active=True)
        db.add(lga)
        db.flush()
        ward = Ward(id=uuid.uuid4(), lga_id=lga.id, name=f"Loc Ward {run}")
        db.add(ward)
        db.commit()
        return str(lga.id), str(ward.id)
    finally:
        db.close()


def test_registration_needs_a_location_when_switched_on(require_location) -> None:
    phone = f"0806{random.randint(1000000, 9999999)}"
    base = {"full_name": "No Location", "phone": phone, "password": "FarmerPass123"}
    missing = client.post("/auth/register", json=base)
    assert missing.status_code == 422 and "Location is required" in missing.json()["detail"]
    assert client.post("/auth/register", json={**base, "latitude": 91, "longitude": 9.3}).status_code == 422
    assert client.post("/auth/register", json={**base, "latitude": 11.7, "longitude": 181}).status_code == 422
    # None of those attempts may leave an account behind.
    assert client.post("/auth/login", json={"phone": phone, "password": "FarmerPass123"}).status_code == 401
    assert client.post("/auth/register", json={**base, "latitude": 11.7564, "longitude": 9.3366}).status_code == 201


def test_profile_needs_a_location_and_keeps_it(require_location) -> None:
    session = _register_and_sign_in(latitude=11.7564, longitude=9.3366)
    place = _an_lga_and_ward()
    without = client.post("/farmers/me", headers=session["headers"], json=_profile_body(place))
    assert without.status_code == 422 and "Location is required" in without.json()["detail"]

    created = client.post("/farmers/me", headers=session["headers"], json=_profile_body(place, latitude=11.7564123456, longitude=9.3366, accuracy_m=35.26))
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["latitude"] == pytest.approx(11.756412) and body["longitude"] == pytest.approx(9.3366)
    assert body["location_accuracy_m"] == pytest.approx(35.3) and body["location_updated_at"]
    assert client.get("/farmers/me", headers=session["headers"]).json()["latitude"] == pytest.approx(11.756412)


def test_location_can_stay_optional_when_switched_off() -> None:
    session = _register_and_sign_in()
    assert session["registered"].status_code == 201
    created = client.post("/farmers/me", headers=session["headers"], json=_profile_body(_an_lga_and_ward()))
    assert created.status_code == 201 and created.json()["latitude"] is None


def test_the_app_refreshes_the_location_while_a_farmer_uses_it() -> None:
    session = _register_and_sign_in()
    assert client.put("/farmers/me/location", headers=session["headers"], json={"latitude": 12.0, "longitude": 9.0}).status_code == 404  # no profile yet
    client.post("/farmers/me", headers=session["headers"], json=_profile_body(_an_lga_and_ward()))

    first = client.put("/farmers/me/location", headers=session["headers"], json={"latitude": 12.0, "longitude": 9.0, "accuracy_m": 20})
    assert first.status_code == 200 and first.json()["latitude"] == 12.0
    second = client.put("/farmers/me/location", headers=session["headers"], json={"latitude": 12.5, "longitude": 9.5})
    assert second.json()["latitude"] == 12.5 and second.json()["location_accuracy_m"] is None  # only the latest is kept

    for bad in ({"latitude": 95, "longitude": 9}, {"latitude": 12, "longitude": -181}, {"latitude": "x", "longitude": 9}, {"longitude": 9}, {"latitude": 12, "longitude": 9, "accuracy_m": -1}):
        assert client.put("/farmers/me/location", headers=session["headers"], json=bad).status_code == 422, bad
    assert client.put("/farmers/me/location", json={"latitude": 12, "longitude": 9}).status_code == 401


def test_staff_cannot_use_the_farmer_location_endpoint() -> None:
    db = SessionLocal()
    staff = User(id=uuid.uuid4(), full_name="Some Admin", phone=f"+234761{uuid.uuid4().int % 10000000:07d}", password_hash="unused", role=UserRole.STATE_ADMIN)
    db.add(staff)
    db.commit()
    db.close()
    assert client.put("/farmers/me/location", headers=headers(staff), json={"latitude": 12, "longitude": 9}).status_code == 403


# ------------------------------------------------------------------ ID cards

def _world():
    """Two LGAs, an admin for each, a state admin, and farmers in each LGA with different identity states."""
    db = SessionLocal()
    run = uuid.uuid4().hex[:8]
    lga_a = LocalGovernmentArea(id=uuid.uuid4(), name=f"Card LGA A {run}", code=f"CA-{run}", is_active=True)
    lga_b = LocalGovernmentArea(id=uuid.uuid4(), name=f"Card LGA B {run}", code=f"CB-{run}", is_active=True)
    db.add_all([lga_a, lga_b])
    db.flush()

    def staff(role, lga=None):
        user = User(id=uuid.uuid4(), full_name=f"{role.value} {run}", phone=f"+234762{uuid.uuid4().int % 10000000:07d}", password_hash="unused", role=role, managed_lga_id=lga.id if lga else None)
        db.add(user)
        return user

    def farmer(lga, name, status):
        profile = make_farmer_profile(db, lga)
        profile.farmer_number = f"JIG-2026-{uuid.uuid4().hex[:6].upper()}"  # the real format
        user = db.get(User, profile.user_id)
        user.full_name = name
        profile.latitude, profile.longitude, profile.location_updated_at = 11.75, 9.33, datetime.now(timezone.utc)
        if status:
            nin = "".join(random.choice("0123456789") for _ in range(11))
            if len(set(nin)) == 1:
                nin = "12345678901"
            db.add(FarmerIdentity(
                user_id=user.id, nin_encrypted=encrypt_nin(nin), nin_hash=hash_nin(nin + run + str(uuid.uuid4())), nin_last4=nin[-4:],
                consent_at=datetime.now(timezone.utc), photo=b"x", status=status, reviewed_at=datetime.now(timezone.utc) if status == "verified" else None,
            ))
        return user, profile

    world = {
        "admin_a": staff(UserRole.LGA_ADMIN, lga_a),
        "admin_b": staff(UserRole.LGA_ADMIN, lga_b),
        "state": staff(UserRole.STATE_ADMIN),
        "officer": staff(UserRole.EXTENSION_OFFICER, lga_a),
    }
    world["verified_a"], world["verified_a_profile"] = farmer(lga_a, "Aisha Bello Garba", "verified")
    world["pending_a"], _ = farmer(lga_a, "Pending Person", "pending")
    world["rejected_a"], _ = farmer(lga_a, "Rejected Person", "rejected")
    world["none_a"], _ = farmer(lga_a, "No Identity", None)
    world["verified_b"], _ = farmer(lga_b, "Musa Single", "verified")
    db.commit()
    for key in ("verified_a", "pending_a", "rejected_a", "none_a", "verified_b"):
        db.refresh(world[key])
    world["lga_a"], world["lga_b"], world["run"] = lga_a.id, lga_b.id, run
    db.close()
    return world


def test_card_list_has_only_verified_farmers_in_the_staff_members_area() -> None:
    w = _world()
    rows = client.get("/identity/cards", headers=headers(w["admin_a"])).json()
    ours = [r for r in rows if r["full_name"] in {"Aisha Bello Garba", "Pending Person", "Rejected Person", "No Identity", "Musa Single"}]
    assert [r["full_name"] for r in ours] == ["Aisha Bello Garba"]
    card = ours[0]
    assert card["farmer_number"].startswith("JIG-2026-") and card["lga_name"].startswith("Card LGA A")
    assert len(card["nin_masked"]) >= 8 and card["nin_masked"][-4:].isdigit() and not card["nin_masked"][:-4].strip("•*· ").isdigit()
    assert set(card) == {"user_id", "farmer_number", "full_name", "lga_name", "ward_name", "community", "nin_masked", "verified_at"}  # no phone, no full NIN, no location

    other = client.get("/identity/cards", headers=headers(w["admin_b"])).json()
    assert "Aisha Bello Garba" not in [r["full_name"] for r in other] and "Musa Single" in [r["full_name"] for r in other]

    everything = client.get("/identity/cards?limit=100", headers=headers(w["state"]))
    names = [r["full_name"] for r in everything.json()]
    assert "Aisha Bello Garba" in names and "Musa Single" in names and "Pending Person" not in names
    assert int(everything.headers["X-Total-Count"]) >= 2


def test_card_list_search_pages_and_who_may_use_it() -> None:
    w = _world()
    state = headers(w["state"])
    found = client.get("/identity/cards?q=Aisha Bello", headers=state)
    assert "Aisha Bello Garba" in [r["full_name"] for r in found.json()]
    number = w["verified_a_profile"].farmer_number
    assert [r["farmer_number"] for r in client.get(f"/identity/cards?q={number}", headers=state).json()] == [number]
    assert client.get("/identity/cards?limit=1&offset=0", headers=state).json().__len__() == 1

    assert client.get("/identity/cards", headers=headers(w["verified_a"])).status_code == 403  # a farmer
    assert client.get("/identity/cards", headers=headers(w["officer"])).status_code == 403  # an extension officer
    assert client.get("/identity/cards").status_code == 401


def test_printing_cards_is_written_to_the_audit_log() -> None:
    w = _world()
    ids = [str(w["verified_a"].id)]
    done = client.post("/identity/cards/printed", headers=headers(w["admin_a"]), json={"user_ids": ids})
    assert done.status_code == 200 and done.json() == {"logged": 1}
    db = SessionLocal()
    try:
        entry = db.scalars(select(AuditLog).where(AuditLog.action == "identity.card_printed", AuditLog.actor_id == w["admin_a"].id)).first()
        assert entry is not None and w["verified_a_profile"].farmer_number in json.loads(entry.details)["farmer_numbers"]
    finally:
        db.close()
    # Other areas, unverified farmers and farmers cannot be logged or printed.
    assert client.post("/identity/cards/printed", headers=headers(w["admin_b"]), json={"user_ids": ids}).status_code == 404
    assert client.post("/identity/cards/printed", headers=headers(w["admin_a"]), json={"user_ids": [str(w["pending_a"].id)]}).status_code == 404
    assert client.post("/identity/cards/printed", headers=headers(w["verified_a"]), json={"user_ids": ids}).status_code == 403
    assert client.post("/identity/cards/printed", headers=headers(w["state"]), json={"user_ids": []}).status_code == 422


def test_the_public_card_check_shows_very_little_and_treats_unknown_like_unverified() -> None:
    w = _world()
    number = w["verified_a_profile"].farmer_number
    good = client.get(f"/identity/card/{number}")  # no sign-in needed: anyone scanning the QR code
    assert good.status_code == 200
    body = good.json()
    assert body["valid"] is True and body["name"] == "Aisha G." and body["lga_name"].startswith("Card LGA A")
    assert "phone" not in body and "nin_masked" not in body and "user_id" not in body
    assert client.get(f"/identity/card/{number.lower()}").json()["valid"] is True

    db = SessionLocal()
    pending_profile = db.scalars(select(FarmerProfile).where(FarmerProfile.user_id == w["pending_a"].id)).one()
    pending_number = pending_profile.farmer_number
    db.close()
    assert client.get(f"/identity/card/{pending_number}").json() == {"valid": False}
    assert client.get("/identity/card/JIG-2000-NOPE00").json() == {"valid": False}

    # A card stops being valid when the farmer is no longer verified (e.g. a changed photo sends it back to review).
    db = SessionLocal()
    record = db.scalars(select(FarmerIdentity).where(FarmerIdentity.user_id == w["verified_a"].id)).one()
    record.status = "pending"
    db.commit()
    db.close()
    assert client.get(f"/identity/card/{number}").json() == {"valid": False}


def test_staff_review_detail_shows_where_the_farmer_last_shared_from() -> None:
    w = _world()
    detail = client.get(f"/identity/review/{w['verified_a'].id}", headers=headers(w["admin_a"]))
    assert detail.status_code == 200
    place = detail.json()["location"]
    assert place["latitude"] == 11.75 and place["longitude"] == 9.33 and place["updated_at"]
    assert client.get(f"/identity/review/{w['verified_a'].id}", headers=headers(w["admin_b"])).status_code == 404
