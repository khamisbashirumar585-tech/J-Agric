"""Community chat: rooms by LGA plus a general room, text / voice / picture / video, and keeping it safe."""
import io
import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from PIL import Image

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.retention import purge_chat_media
from app.main import app
from app.models.entities import ChatMessage
from tests.test_features2 import World

client = TestClient(app)

WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 200
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 200
MOV = b"\x00\x00\x00\x14ftypqt  " + b"\x00" * 200


def _jpeg(size=(2400, 1800)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, (30, 120, 60)).save(out, format="JPEG")
    return out.getvalue()


def _room(w: World) -> str:
    return f"lga:{w.lga_id}"


def _say(headers, room, text="Good morning"):
    return client.post(f"/chat/rooms/{room}/messages", headers=headers, json={"body": text})


def _media(headers, room, kind, content, name="file.bin", caption="", duration=0):
    return client.post(f"/chat/rooms/{room}/media", headers=headers, data={"kind": kind, "caption": caption, "duration": str(duration)}, files={"file": (name, content)})


def test_who_can_enter_which_room() -> None:
    a, b = World(), World()
    fa, fb = a.farmer(), b.farmer()
    lonely = a.farmer(with_profile=False)
    assert client.get("/chat/rooms").status_code == 401

    mine = client.get("/chat/rooms", headers=fa["headers"]).json()
    assert [r["key"] for r in mine["rooms"]] == ["general", _room(a)] and mine["needs_profile"] is False
    assert [r["key"] for r in client.get("/chat/rooms", headers=fb["headers"]).json()["rooms"]] == ["general", _room(b)]
    no_profile = client.get("/chat/rooms", headers=lonely["headers"]).json()
    assert [r["key"] for r in no_profile["rooms"]] == ["general"] and no_profile["needs_profile"] is True

    assert client.get(f"/chat/rooms/{_room(a)}/messages", headers=fb["headers"]).status_code == 403   # another LGA
    assert client.get(f"/chat/rooms/{_room(a)}/messages", headers=lonely["headers"]).status_code == 403
    assert client.get("/chat/rooms/general/messages", headers=fb["headers"]).status_code == 200
    assert client.get("/chat/rooms/nonsense/messages", headers=fa["headers"]).status_code == 404
    assert client.get(f"/chat/rooms/lga:{uuid.uuid4()}/messages", headers=fa["headers"]).status_code == 404

    for staff in (a.admin_h, a.officer_h):                                  # staff of the LGA are in its room, not in others
        assert client.get(f"/chat/rooms/{_room(a)}/messages", headers=staff).status_code == 200
        assert client.get(f"/chat/rooms/{_room(b)}/messages", headers=staff).status_code == 403
    keys = [r["key"] for r in client.get("/chat/rooms", headers=a.state_h).json()["rooms"]]
    assert "general" in keys and _room(a) in keys and _room(b) in keys     # state level sees every room


def test_text_messages_poll_and_show_names_not_phone_numbers() -> None:
    w = World()
    f1, f2 = w.farmer(), w.farmer()
    first = _say(f1["headers"], _room(w), "  Rain is coming  ")
    assert first.status_code == 201 and first.json()["body"] == "Rain is coming" and first.json()["mine"] is True
    seen = client.get(f"/chat/rooms/{_room(w)}/messages", headers=f2["headers"])
    data = seen.json()
    assert [m["body"] for m in data["messages"]] == ["Rain is coming"] and data["messages"][0]["mine"] is False
    assert data["messages"][0]["sender"]["role"] == "Farmer" and data["messages"][0]["sender"]["is_staff"] is False
    assert "+234" not in seen.text and "phone" not in seen.text

    cursor = data["server_time"]
    second = _say(f2["headers"], _room(w), "Thank you")
    assert second.status_code == 201
    newer = client.get(f"/chat/rooms/{_room(w)}/messages", params={"since": cursor}, headers=f1["headers"]).json()
    assert [m["body"] for m in newer["messages"]] == ["Thank you"]
    staff_post = _say(w.officer_h, _room(w), "Officer here")
    assert client.get(f"/chat/rooms/{_room(w)}/messages", headers=f1["headers"]).json()["messages"][-1]["sender"]["is_staff"] is True
    assert staff_post.json()["sender"]["role"] == "Extension officer"

    assert _say(f1["headers"], _room(w), "   ").status_code in (422,)
    assert _say(f1["headers"], _room(w), "x" * 2001).status_code == 422
    other = World().farmer()
    assert _say(other["headers"], _room(w)).status_code == 403
    older = client.get(f"/chat/rooms/{_room(w)}/messages", params={"limit": 1}, headers=f1["headers"]).json()
    assert len(older["messages"]) == 1 and older["has_more"] is True


def test_voice_picture_and_video_are_checked_stored_and_served_only_to_the_room() -> None:
    w = World()
    f, mate, outsider = w.farmer(), w.farmer(), World().farmer()
    room = _room(w)

    voice = _media(f["headers"], room, "voice", WEBM, "note.webm", duration=14)
    assert voice.status_code == 201 and voice.json()["media"]["type"] == "audio/webm" and voice.json()["media"]["duration_s"] == 14
    photo = _media(f["headers"], room, "photo", _jpeg(), "crop.jpg", caption="My maize")
    body = photo.json()
    assert photo.status_code == 201 and body["media"]["type"] == "image/jpeg" and body["body"] == "My maize"
    assert body["media"]["size"] < len(_jpeg())                                    # shrunk before keeping
    video = _media(f["headers"], room, "video", MP4, "clip.mp4")
    assert video.status_code == 201 and video.json()["media"]["type"] == "video/mp4"
    assert _media(f["headers"], room, "video", MOV, "clip.mov").json()["media"]["type"] == "video/quicktime"

    fetched = client.get(f"/chat/media/{photo.json()['id']}", headers=mate["headers"])
    assert fetched.status_code == 200 and fetched.headers["content-type"] == "image/jpeg"
    stored = Image.open(io.BytesIO(fetched.content))
    assert max(stored.size) <= 1280 and not stored.getexif()                        # smaller, and no camera or location data
    assert client.get(f"/chat/media/{voice.json()['id']}", headers=mate["headers"]).headers["content-type"] == "audio/webm"
    assert client.get(f"/chat/media/{video.json()['id']}", headers=outsider["headers"]).status_code == 403
    assert client.get(f"/chat/media/{video.json()['id']}").status_code == 401

    # Whatever the file is called, the contents decide.
    assert _media(f["headers"], room, "video", b"<html><script>alert(1)</script></html>", "clip.mp4").status_code == 415
    assert _media(f["headers"], room, "voice", b"just some text here", "note.webm").status_code == 415
    assert _media(f["headers"], room, "photo", b"not a picture at all", "x.jpg").status_code == 415
    assert _media(f["headers"], room, "photo", WEBM, "x.jpg").status_code == 415
    assert _media(f["headers"], room, "gif", b"x").status_code == 422
    assert _media(f["headers"], room, "voice", b"", "empty.webm").status_code == 422
    listing = client.get(f"/chat/rooms/{room}/messages", headers=mate["headers"]).text
    assert "content" not in listing                                                  # message lists never carry the files


def test_file_size_limits(monkeypatch) -> None:
    w = World()
    f = w.farmer()
    monkeypatch.setattr(settings, "chat_voice_max_bytes", 100)
    monkeypatch.setattr(settings, "chat_video_max_bytes", 100)
    monkeypatch.setattr(settings, "chat_photo_max_bytes", 100)
    for kind, content in (("voice", WEBM), ("video", MP4), ("photo", _jpeg())):
        r = _media(f["headers"], _room(w), kind, content)
        assert r.status_code == 413 and "too large" in r.json()["detail"]


def test_remove_report_and_mute() -> None:
    w = World()
    f, mate = w.farmer(), w.farmer()
    room = _room(w)
    clip = _media(f["headers"], room, "video", MP4).json()
    text = _say(f["headers"], room, "Buy my seed at a very special price").json()

    assert client.delete(f"/chat/messages/{text['id']}", headers=mate["headers"]).status_code == 403   # not theirs, not staff
    assert client.post(f"/chat/messages/{text['id']}/report", headers=f["headers"], json={}).status_code == 422  # own message
    assert client.post(f"/chat/messages/{text['id']}/report", headers=mate["headers"], json={"reason": "Selling"}).status_code == 200
    assert client.post(f"/chat/messages/{text['id']}/report", headers=mate["headers"], json={}).status_code == 200   # twice is fine
    as_staff = {m["id"]: m for m in client.get(f"/chat/rooms/{room}/messages", headers=w.officer_h).json()["messages"]}
    assert as_staff[text["id"]]["report_count"] == 1
    as_farmer = {m["id"]: m for m in client.get(f"/chat/rooms/{room}/messages", headers=mate["headers"]).json()["messages"]}
    assert as_farmer[text["id"]]["report_count"] == 0 and as_farmer[text["id"]]["reported_by_me"] is True   # only staff see counts

    assert client.delete(f"/chat/messages/{text['id']}", headers=w.officer_h).status_code == 200
    gone = {m["id"]: m for m in client.get(f"/chat/rooms/{room}/messages", headers=mate["headers"]).json()["messages"]}[text["id"]]
    assert gone["deleted"] is True and gone["body"] is None
    assert client.delete(f"/chat/messages/{clip['id']}", headers=f["headers"]).status_code == 200            # own file
    assert client.get(f"/chat/media/{clip['id']}", headers=mate["headers"]).status_code == 410
    cursor = (datetime.now(timezone.utc) - timedelta(seconds=30)).isoformat()
    changed = client.get(f"/chat/rooms/{room}/messages", params={"since": cursor}, headers=mate["headers"]).json()
    assert {m["id"] for m in changed["messages"]} >= {text["id"], clip["id"]}                                   # polling carries removals

    # Muting
    outsider = World()
    assert client.post(f"/chat/users/{f['id']}/mute", headers=mate["headers"], json={"room": room, "hours": 24}).status_code == 403
    assert client.post(f"/chat/users/{f['id']}/mute", headers=outsider.admin_h, json={"room": room, "hours": 24}).status_code == 403
    assert client.post(f"/chat/users/{w.admin.id}/mute", headers=w.officer_h, json={"room": room, "hours": 24}).status_code == 422
    other_lga_farmer = outsider.farmer()
    assert client.post(f"/chat/users/{other_lga_farmer['id']}/mute", headers=w.officer_h, json={"room": room, "hours": 24}).status_code == 403
    assert client.post(f"/chat/users/{f['id']}/mute", headers=w.officer_h, json={"room": room, "hours": 24}).status_code == 200
    blocked = _say(f["headers"], room, "Hello?")
    assert blocked.status_code == 403 and "cannot post" in blocked.json()["detail"]
    assert client.get("/chat/rooms", headers=f["headers"]).json()["muted"] is True
    assert client.get(f"/chat/rooms/{room}/messages", headers=f["headers"]).status_code == 200          # they can still read
    assert client.post(f"/chat/users/{f['id']}/mute", headers=w.officer_h, json={"room": room, "hours": 0}).status_code == 200
    assert _say(f["headers"], room, "Back").status_code == 201


def test_pace_limits(monkeypatch) -> None:
    w = World()
    f = w.farmer()
    monkeypatch.setattr(settings, "chat_messages_per_minute", 2)
    assert _say(f["headers"], _room(w), "one").status_code == 201
    assert _say(f["headers"], _room(w), "two").status_code == 201
    assert _say(f["headers"], _room(w), "three").status_code == 429
    g = w.farmer()
    monkeypatch.setattr(settings, "chat_messages_per_minute", 100)
    monkeypatch.setattr(settings, "chat_media_per_day", 1)
    assert _media(g["headers"], _room(w), "voice", WEBM).status_code == 201
    assert _media(g["headers"], _room(w), "voice", WEBM).status_code == 429
    assert _say(g["headers"], _room(w), "text is still fine").status_code == 201


def test_unread_counts_and_marking_read() -> None:
    w = World()
    f1, f2 = w.farmer(), w.farmer()
    room = _room(w)
    assert client.get("/chat/unread/count", headers=f2["headers"]).json()["count"] == 0
    _say(f1["headers"], room, "one")
    _say(f1["headers"], room, "two")
    rooms = {r["key"]: r["unread"] for r in client.get("/chat/rooms", headers=f2["headers"]).json()["rooms"]}
    assert rooms[room] == 2 and client.get("/chat/unread/count", headers=f2["headers"]).json()["count"] == 2
    assert client.get("/chat/unread/count", headers=f1["headers"]).json()["count"] == 0            # your own messages never count
    client.get(f"/chat/rooms/{room}/messages", params={"seen": "true"}, headers=f2["headers"])
    assert client.get("/chat/unread/count", headers=f2["headers"]).json()["count"] == 0
    _say(f1["headers"], room, "three")
    assert client.get("/chat/unread/count", headers=f2["headers"]).json()["count"] == 1


def test_old_files_are_removed_but_the_message_stays(monkeypatch) -> None:
    w = World()
    f = w.farmer()
    old = _media(f["headers"], _room(w), "photo", _jpeg((300, 300))).json()
    fresh = _media(f["headers"], _room(w), "voice", WEBM).json()
    db = SessionLocal()
    db.query(ChatMessage).filter(ChatMessage.id == uuid.UUID(old["id"])).update({"created_at": datetime.now(timezone.utc) - timedelta(days=45)})
    db.commit()
    assert purge_chat_media(db) >= 1
    db.close()
    assert client.get(f"/chat/media/{old['id']}", headers=f["headers"]).status_code == 410
    assert client.get(f"/chat/media/{fresh['id']}", headers=f["headers"]).status_code == 200
    shown = {m["id"]: m for m in client.get(f"/chat/rooms/{_room(w)}/messages", headers=f["headers"]).json()["messages"]}
    assert shown[old["id"]]["media"]["expired"] is True and shown[fresh["id"]]["media"]["expired"] is False
    monkeypatch.setattr(settings, "chat_media_retention_days", 0)
    db = SessionLocal()
    assert purge_chat_media(db) == 0                                                # 0 means keep everything
    db.close()


def test_announcements_reach_the_right_farmers_and_the_room() -> None:
    a, b = World(), World()
    fa1, fa2, fb = a.farmer(), a.farmer(), b.farmer()
    payload = {"title": "Seed collection", "message": "Collect seed at the LGA office on Monday.", "scope": "lga"}
    sent = client.post("/announcements", headers=a.admin_h, json=payload)
    assert sent.status_code == 201 and sent.json()["farmers"] == 2
    assert a.notes(fa1["id"], "announcement") == 1 and a.notes(fa2["id"], "announcement") == 1 and a.notes(fb["id"], "announcement") == 0
    posted = client.get(f"/chat/rooms/{_room(a)}/messages", headers=fa1["headers"]).json()["messages"]
    assert posted[-1]["is_announcement"] is True and "Seed collection" in posted[-1]["body"] and posted[-1]["sender"]["is_staff"] is True
    assert client.get(f"/chat/rooms/{_room(b)}/messages", headers=fb["headers"]).json()["messages"] == []

    assert client.post("/announcements", headers=a.admin_h, json={**payload, "scope": "all"}).status_code == 403     # LGA admin: own LGA only
    assert client.post("/announcements", headers=a.admin_h, json={**payload, "lga_id": b.lga_id}).status_code == 403
    assert client.post("/announcements", headers=fa1["headers"], json=payload).status_code == 403                    # farmers cannot
    assert client.post("/announcements", headers=a.officer_h, json=payload).status_code == 403
    state = client.post("/announcements", headers=a.state_h, json={**payload, "lga_id": b.lga_id})
    assert state.status_code == 201 and b.notes(fb["id"], "announcement") == 1
    everyone = client.post("/announcements", headers=a.state_h, json={**payload, "scope": "all"})
    assert everyone.status_code == 201 and everyone.json()["farmers"] >= 3
    assert client.post("/announcements", headers=a.state_h, json={**payload, "scope": "lga"}).status_code == 422

