"""Hausa review: who may change a line, what the public list holds, and that changes are recorded."""
from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.entities import AuditLog
from tests.test_features2 import World, client, uniq


def test_public_list_open_and_empty_by_default():
    res = client.get("/i18n/hausa")
    assert res.status_code == 200
    assert isinstance(res.json()["overrides"], dict)
    assert "max-age" in res.headers["cache-control"]


def test_only_state_staff_can_change_wording():
    w = World()
    body = {"english": f"Hello {uniq()}", "hausa": "Sannu"}
    assert client.put("/i18n/hausa", json=body).status_code == 401
    farmer = w.farmer()
    for headers in (farmer["headers"], w.officer_h, w.admin_h):
        assert client.put("/i18n/hausa", json=body, headers=headers).status_code == 403
        assert client.get("/i18n/hausa/rows", headers=headers).status_code == 403
    assert client.post("/i18n/hausa/remove", json={"english": "x"}, headers=farmer["headers"]).status_code == 403


def test_save_update_list_remove_and_audit():
    w = World()
    english = f"Save this {uniq()}"
    res = client.put("/i18n/hausa", json={"english": f"  {english} ", "hausa": " Ajiye wannan\x00 ", "reviewed": False}, headers=w.state_h)
    assert res.status_code == 200, res.text
    assert res.json() == {"english": english, "hausa": "Ajiye wannan", "reviewed": False}
    assert client.get("/i18n/hausa").json()["overrides"][english] == "Ajiye wannan"

    again = client.put("/i18n/hausa", json={"english": english, "hausa": "Ajiye shi", "reviewed": True}, headers=w.state_h)
    assert again.json()["reviewed"] is True
    rows = client.get("/i18n/hausa/rows", headers=w.state_h).json()
    mine = [r for r in rows["rows"] if r["english"] == english]
    assert len(mine) == 1 and mine[0]["hausa"] == "Ajiye shi" and mine[0]["reviewed"] is True
    assert rows["reviewed"] >= 1

    assert client.post("/i18n/hausa/remove", json={"english": english}, headers=w.state_h).status_code == 200
    assert english not in client.get("/i18n/hausa").json()["overrides"]
    assert client.post("/i18n/hausa/remove", json={"english": english}, headers=w.state_h).status_code == 404

    db = SessionLocal()
    try:
        actions = set(db.scalars(select(AuditLog.action).where(AuditLog.action.like("i18n.%"))).all())
    finally:
        db.close()
    assert {"i18n.hausa_save", "i18n.hausa_remove"} <= actions


def test_rejects_empty_and_oversized_text():
    w = World()
    for body in ({"english": "Hi", "hausa": "   "}, {"english": "Hi", "hausa": "x" * 1300}, {"english": "", "hausa": "Sannu"}):
        assert client.put("/i18n/hausa", json=body, headers=w.state_h).status_code == 422
