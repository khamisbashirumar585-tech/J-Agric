import base64
import io
import random
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.main import app
from app.models.entities import AuditLog, FarmerIdentity, LocalGovernmentArea, Notification, User, UserRole
from tests.helpers import make_farmer_profile

pytest.importorskip("skimage")
import numpy as np  # noqa: E402
from PIL import Image, ImageFilter  # noqa: E402
from skimage import data  # noqa: E402

client = TestClient(app)


def _data_url(image: Image.Image, fmt="JPEG") -> str:
    buf = io.BytesIO()
    image.save(buf, format=fmt)
    return f"data:image/{fmt.lower()};base64," + base64.b64encode(buf.getvalue()).decode()


FACE = Image.fromarray(data.astronaut())  # a real photograph of one person, shipped with scikit-image


def face_photo() -> str:
    return _data_url(FACE)


def new_nin() -> str:
    while True:
        value = "".join(random.choice("0123456789") for _ in range(11))
        if len(set(value)) > 1:
            return value


def headers(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(user.id, user.role.value)}"}


@pytest.fixture()
def require_identity(monkeypatch):
    monkeypatch.setattr(settings, "require_farmer_identity", True)


def register_payload(**changes) -> dict:
    payload = {
        "full_name": "Identity Farmer",
        "phone": f"0803{random.randint(1000000, 9999999)}",
        "password": "FarmerPass123",
        "nin": new_nin(),
        "nin_consent": True,
        "photo": face_photo(),
    }
    payload.update(changes)
    return payload


# ------------------------------------------------------------------ photo check

def test_photo_check_accepts_a_clear_face() -> None:
    assert client.post("/identity/photo-check", json={"photo": face_photo()}).json()["ok"] is True


def test_photo_check_rejects_pictures_without_one_clear_face() -> None:
    noise = Image.fromarray(np.random.default_rng(1).integers(0, 255, (400, 400, 3), dtype=np.uint8))
    landscape = Image.fromarray(data.coffee())
    two = Image.new("RGB", (FACE.width * 2, FACE.height))
    two.paste(FACE, (0, 0))
    two.paste(FACE, (FACE.width, 0))
    blurred = FACE.filter(ImageFilter.GaussianBlur(4))
    tiny = FACE.resize((120, 120))
    far = Image.new("RGB", (2400, 2400), (90, 120, 90))
    far.paste(FACE, (900, 900))

    expectations = {
        "noise": (noise, "face"),
        "scene": (landscape, "face"),
        "two": (two, "More than one"),
        "blurred": (blurred, "blur"),
        "tiny": (tiny, "too small"),
        "far": (far, "too small"),
    }
    for name, (image, expected) in expectations.items():
        result = client.post("/identity/photo-check", json={"photo": _data_url(image)}).json()
        assert result["ok"] is False, name
        assert expected.lower() in result["message"].lower(), (name, result["message"])


def test_photo_check_rejects_files_that_are_not_pictures() -> None:
    junk = "data:image/jpeg;base64," + base64.b64encode(b"this is not a picture").decode()
    assert client.post("/identity/photo-check", json={"photo": junk}).json()["ok"] is False


# ------------------------------------------------------------------ registration

def test_registration_requires_nin_and_photo_when_switched_on(require_identity) -> None:
    payload = register_payload()
    assert client.post("/auth/register", json={**payload, "nin": None}).status_code == 422
    assert client.post("/auth/register", json={**payload, "photo": None}).status_code == 422
    assert client.post("/auth/register", json={**payload, "nin_consent": False}).status_code == 422
    assert client.post("/auth/register", json={**payload, "nin": "12345"}).status_code == 422
    assert client.post("/auth/register", json={**payload, "nin": "11111111111"}).status_code == 422
    # None of those attempts may leave an account behind.
    login = client.post("/auth/login", json={"phone": payload["phone"], "password": payload["password"]})
    assert login.status_code == 401


def test_a_photo_without_a_face_blocks_registration(require_identity) -> None:
    scene = _data_url(Image.fromarray(data.coffee()))
    payload = register_payload(photo=scene)
    response = client.post("/auth/register", json=payload)
    assert response.status_code == 422
    assert client.post("/auth/login", json={"phone": payload["phone"], "password": payload["password"]}).status_code == 401


def test_registration_stores_the_nin_encrypted_and_waits_for_review(require_identity) -> None:
    payload = register_payload()
    nin = payload["nin"]
    response = client.post("/auth/register", json=payload)
    assert response.status_code == 201, response.text
    token = client.post("/auth/login", json={"phone": payload["phone"], "password": payload["password"]}).json()["access_token"]
    me = client.get("/identity/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert me["status"] == "pending"
    assert me["nin_masked"] == "*******" + nin[-4:]
    assert nin not in str(me)

    db = SessionLocal()
    try:
        record = db.scalar(select(FarmerIdentity).join(User, User.id == FarmerIdentity.user_id).where(User.full_name == "Identity Farmer", FarmerIdentity.nin_last4 == nin[-4:]))
        assert record is not None
        assert nin not in record.nin_encrypted and nin not in record.nin_hash
        assert record.photo and record.photo[:2] == b"\xff\xd8"  # a JPEG
        assert Image.open(io.BytesIO(record.photo)).size == (384, 384)
    finally:
        db.close()


def test_one_nin_cannot_be_used_twice(require_identity) -> None:
    nin = new_nin()
    assert client.post("/auth/register", json=register_payload(nin=nin)).status_code == 201
    again = client.post("/auth/register", json=register_payload(nin=nin))
    assert again.status_code == 409
    assert "already registered" in again.json()["detail"]


def test_registration_still_works_without_identity_when_switched_off() -> None:
    response = client.post("/auth/register", json={"full_name": "Plain Farmer", "phone": f"0805{random.randint(1000000, 9999999)}", "password": "FarmerPass123"})
    assert response.status_code == 201


# ------------------------------------------------------------------ existing farmers, photos and review

def _setup():
    db = SessionLocal()
    run = uuid.uuid4().hex[:8]
    lga_a = LocalGovernmentArea(id=uuid.uuid4(), name=f"Id LGA A {run}", code=f"IA-{run}", is_active=True)
    lga_b = LocalGovernmentArea(id=uuid.uuid4(), name=f"Id LGA B {run}", code=f"IB-{run}", is_active=True)
    db.add_all([lga_a, lga_b])
    db.flush()
    def staff(role, lga=None):
        user = User(id=uuid.uuid4(), full_name=f"{role.value} {run}", phone=f"+234760{uuid.uuid4().int % 10000000:07d}", password_hash="unused", role=role, managed_lga_id=lga.id if lga else None)
        db.add(user)
        return user
    admin_a, admin_b, state = staff(UserRole.LGA_ADMIN, lga_a), staff(UserRole.LGA_ADMIN, lga_b), staff(UserRole.STATE_ADMIN)
    farmer_a = make_farmer_profile(db, lga_a)
    farmer_b = make_farmer_profile(db, lga_b)
    db.commit()
    users = {name: db.get(User, obj.user_id if hasattr(obj, "user_id") else obj.id) for name, obj in
             dict(farmer_a=farmer_a, farmer_b=farmer_b, admin_a=admin_a, admin_b=admin_b, state=state).items()}
    db.close()
    return users


def test_existing_farmer_adds_identity_and_staff_review_it() -> None:
    u = _setup()
    fa = headers(u["farmer_a"])
    assert client.get("/identity/me", headers=fa).json()["status"] == "missing"

    nin = new_nin()
    assert client.post("/identity/me", headers=fa, json={"nin": nin, "nin_consent": False, "photo": face_photo()}).status_code == 422
    assert client.post("/identity/me", headers=fa, json={"nin": nin, "nin_consent": True, "photo": face_photo()}).status_code == 201
    assert client.post("/identity/me", headers=fa, json={"nin": nin, "nin_consent": True, "photo": face_photo()}).status_code == 409

    # Who may see the photo
    fid = str(u["farmer_a"].id)
    assert client.get(f"/identity/photo/{fid}", headers=fa).status_code == 200
    assert client.get(f"/identity/photo/{fid}", headers=fa).headers["content-type"] == "image/jpeg"
    assert client.get(f"/identity/photo/{fid}", headers=headers(u["farmer_b"])).status_code == 403
    assert client.get(f"/identity/photo/{fid}", headers=headers(u["admin_a"])).status_code == 200
    assert client.get(f"/identity/photo/{fid}", headers=headers(u["admin_b"])).status_code == 403
    assert client.get(f"/identity/photo/{fid}", headers=headers(u["state"])).status_code == 200
    assert client.get(f"/identity/photo/{fid}").status_code == 401

    # Review list is scoped to the admin's LGA; farmers cannot use it
    rows = client.get("/identity/review?status=pending", headers=headers(u["admin_a"])).json()
    assert [r["user_id"] for r in rows] == [fid]
    assert "nin" not in rows[0]
    assert client.get("/identity/review?status=pending", headers=headers(u["admin_b"])).json() == []
    assert client.get("/identity/review", headers=fa).status_code == 403
    missing = client.get("/identity/review?status=missing", headers=headers(u["admin_b"])).json()
    assert [r["user_id"] for r in missing] == [str(u["farmer_b"].id)]

    # Full NIN is only shown in the detail view, and that is logged
    assert client.get(f"/identity/review/{fid}", headers=headers(u["admin_b"])).status_code == 404
    detail = client.get(f"/identity/review/{fid}", headers=headers(u["admin_a"])).json()
    assert detail["nin"] == nin
    db = SessionLocal()
    try:
        logged = db.scalars(select(AuditLog).where(AuditLog.action == "identity.nin_viewed", AuditLog.actor_id == u["admin_a"].id)).all()
        assert len(logged) == 1 and nin not in (logged[0].details or "")
    finally:
        db.close()

    # Rejecting needs a reason; the farmer is told and can send again
    assert client.post(f"/identity/review/{fid}/decision", headers=headers(u["admin_a"]), json={"decision": "rejected"}).status_code == 422
    assert client.post(f"/identity/review/{fid}/decision", headers=headers(u["admin_b"]), json={"decision": "verified"}).status_code == 404
    rejected = client.post(f"/identity/review/{fid}/decision", headers=headers(u["admin_a"]), json={"decision": "rejected", "note": "The NIN does not match your name."})
    assert rejected.json()["status"] == "rejected"
    mine = client.get("/identity/me", headers=fa).json()
    assert mine["status"] == "rejected" and "does not match" in mine["review_note"]
    db = SessionLocal()
    try:
        assert db.scalar(select(Notification).where(Notification.user_id == u["farmer_a"].id, Notification.type == "identity_rejected")) is not None
    finally:
        db.close()

    new = new_nin()
    assert client.post("/identity/me", headers=fa, json={"nin": new, "nin_consent": True, "photo": face_photo()}).status_code == 201
    assert client.get("/identity/me", headers=fa).json()["status"] == "pending"

    # Approve, then a changed photo sends it back to review
    assert client.post(f"/identity/review/{fid}/decision", headers=headers(u["state"]), json={"decision": "verified"}).json()["status"] == "verified"
    assert client.put("/identity/photo", headers=fa, json={"photo": face_photo()}).json()["status"] == "pending"


def test_staff_do_not_have_identity_records() -> None:
    u = _setup()
    assert client.get("/identity/me", headers=headers(u["admin_a"])).status_code == 403
