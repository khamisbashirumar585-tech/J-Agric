"""Email: adding an address, confirming it, notices by email, stopping them, and the owner's check."""
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core import email as mail
from app.core.config import settings
from app.core.database import SessionLocal
from app.main import app
from app.models.entities import EmailOutbox, Notification, User
from tests.test_features2 import World, head

client = TestClient(app)


class Calls(list):
    """What was sent to the email service, plus the answers it should give next (default: accepted)."""

    def __init__(self) -> None:
        super().__init__()
        self.answers: list[httpx.Response | Exception] = []


@pytest.fixture
def on(monkeypatch):
    """Switch email on, and catch what would be sent to the email service."""
    monkeypatch.setattr(settings, "email_provider", "brevo")
    monkeypatch.setattr(settings, "email_api_key", "xkeysib-SECRET-TEST")
    monkeypatch.setattr(settings, "email_from", "office@example.org")
    monkeypatch.setattr(settings, "public_app_url", "https://jagric.test")
    calls = Calls()
    answers = calls.answers

    def post(url, headers=None, json=None, timeout=None):
        calls.append({"url": url, "headers": headers, "json": json})
        outcome = answers.pop(0) if answers else httpx.Response(201, json={"messageId": "<1@x>"}, request=httpx.Request("POST", url))
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(mail.httpx, "post", post)
    return calls


def _reply(status: int, body: dict) -> httpx.Response:
    return httpx.Response(status, json=body, request=httpx.Request("POST", "https://x"))


def _register(email: str | None = None, **extra):
    phone = f"0803{uuid.uuid4().int % 10_000_000:07d}"
    body = {"full_name": "Amina Sani", "phone": phone, "password": "a-good-password", **extra}
    if email is not None:
        body["email"] = email
    return client.post("/auth/register", json=body), phone


def _outbox(user_id, kind=None) -> list[EmailOutbox]:
    db = SessionLocal()
    try:
        query = db.query(EmailOutbox).filter(EmailOutbox.user_id == uuid.UUID(str(user_id)))
        if kind:
            query = query.filter(EmailOutbox.kind == kind)
        rows = query.order_by(EmailOutbox.created_at).all()
        for row in rows:
            db.expunge(row)
        return rows
    finally:
        db.close()


def _only(user_id) -> uuid.UUID:
    """Leave just this person's emails waiting, so the test is not affected by other tests' emails."""
    uid = uuid.UUID(str(user_id))
    db = SessionLocal()
    db.query(EmailOutbox).filter(EmailOutbox.status == "pending", EmailOutbox.user_id != uid).update({"status": "expired"})
    db.commit()
    db.close()
    return uid


def _run() -> dict:
    db = SessionLocal()
    try:
        return mail.process_outbox(db)
    finally:
        db.close()


def _notify(user_id, title="Complaint update", message="Your complaint is under review.") -> None:
    db = SessionLocal()
    user_id = uuid.UUID(str(user_id))
    db.add(Notification(user_id=user_id, type="complaint_update", title=title, message=message))
    db.commit()
    db.close()


def _token_from(body: str) -> str:
    return body.split("token=")[1].split()[0]


def test_register_with_an_email_is_optional_unconfirmed_and_unique(monkeypatch) -> None:
    ok, _ = _register("Amina.Sani@Example.com")
    assert ok.status_code == 201 and ok.json()["email"] == "amina.sani@example.com"          # kept in lower case
    assert ok.json()["email_verified"] is False and ok.json()["email_ready"] is False
    assert _register()[0].status_code == 201                                                  # leaving it out is fine
    assert _register("amina.sani@example.com")[0].status_code == 409                          # one account per address
    assert _register("not an email")[0].status_code == 422
    monkeypatch.setattr(settings, "require_farmer_email", True)
    needed = _register()[0]
    assert needed.status_code == 422 and "email" in needed.json()["detail"].lower()
    assert _register(f"new{uuid.uuid4().hex[:6]}@example.com")[0].status_code == 201


def test_nothing_is_queued_while_email_is_switched_off() -> None:
    made, _ = _register(f"off{uuid.uuid4().hex[:6]}@example.com")
    assert _outbox(made.json()["id"]) == []
    assert mail.email_enabled() is False


def test_confirmation_email_link_and_notices_by_email(on) -> None:
    address = f"farm{uuid.uuid4().hex[:6]}@example.com"
    made, phone = _register(address)
    uid = made.json()["id"]
    queued = _outbox(uid, "verify")
    assert len(queued) == 1 and queued[0].to_email == address
    _only(uid)
    assert _run()["sent"] == 1
    sent = on[0]
    assert sent["url"] == "https://api.brevo.com/v3/smtp/email" and sent["headers"]["api-key"] == "xkeysib-SECRET-TEST"
    assert sent["json"]["to"] == [{"email": address}] and sent["json"]["sender"]["email"] == "office@example.org"
    assert "https://jagric.test/email/verify?token=" in queued[0].body and "<a href=" in sent["json"]["htmlContent"]

    farmer = head(uuid.UUID(uid), "farmer")
    _notify(uid)
    assert _outbox(uid, "notice") == []                                                       # not confirmed yet: no notices
    token = _token_from(queued[0].body)
    assert client.post("/auth/email/verify", json={"token": "garbage-garbage"}).status_code == 400
    assert client.post("/auth/email/unsubscribe", json={"token": token}).status_code == 400   # a confirm link cannot unsubscribe
    done = client.post("/auth/email/verify", json={"token": token})
    assert done.status_code == 200 and done.json()["verified"] is True
    assert client.get("/auth/me", headers=farmer).json()["email_verified"] is True

    _notify(uid, "Programme open", "Seed support is open for farmers in your LGA.")
    notice = _outbox(uid, "notice")
    assert len(notice) == 1 and "Programme open" in notice[0].subject and "Stop these emails: https://jagric.test/email/unsubscribe?token=" in notice[0].body
    _only(uid)
    assert _run()["sent"] == 1
    assert on[-1]["json"]["headers"]["List-Unsubscribe"].startswith("<https://jagric.test/email/unsubscribe?token=")
    assert "xkeysib" not in notice[0].body

    # Stopping the emails with the link in the message, then turning them back on in the app.
    stop = client.post("/auth/email/unsubscribe", json={"token": _token_from(notice[0].body)})
    assert stop.status_code == 200 and stop.json()["unsubscribed"] is True
    _notify(uid, "Another", "Another notice.")
    assert len(_outbox(uid, "notice")) == 1
    assert client.get("/auth/me", headers=farmer).json()["email_notices"] is False
    back = client.put("/auth/email/preferences", headers=farmer, json={"notices": True})
    assert back.status_code == 200 and back.json()["email_notices"] is True
    _notify(uid, "Third", "Third notice.")
    assert len(_outbox(uid, "notice")) == 2


def test_changing_the_address_resets_confirmation_and_old_links_stop_working(on) -> None:
    first = f"one{uuid.uuid4().hex[:6]}@example.com"
    made, _ = _register(first)
    uid = made.json()["id"]
    farmer = head(uuid.UUID(uid), "farmer")
    old_token = _token_from(_outbox(uid, "verify")[0].body)
    taken = f"two{uuid.uuid4().hex[:6]}@example.com"
    _register(taken)
    assert client.put("/auth/email", headers=farmer, json={"email": taken}).status_code == 409
    second = f"three{uuid.uuid4().hex[:6]}@example.com"
    changed = client.put("/auth/email", headers=farmer, json={"email": second})
    assert changed.status_code == 200 and changed.json()["email"] == second and changed.json()["email_verified"] is False
    assert client.post("/auth/email/verify", json={"token": old_token}).status_code == 400   # made for the old address
    assert len(_outbox(uid, "verify")) == 2
    _only(uid)
    assert _run()["dropped"] >= 1                                                               # the first, now useless, message is not sent
    sent_to = [c["json"]["to"][0]["email"] for c in on]
    assert first not in sent_to and second in sent_to

    removed = client.put("/auth/email", headers=farmer, json={"email": None})
    assert removed.status_code == 200 and removed.json()["email"] is None
    assert client.post("/auth/email/resend", headers=farmer).status_code == 422
    assert client.put("/auth/email", headers=farmer, json={"email": "bad"}).status_code == 422


def test_resend_is_limited_and_needs_email_to_be_on(on, monkeypatch) -> None:
    made, _ = _register(f"re{uuid.uuid4().hex[:6]}@example.com")
    farmer = head(uuid.UUID(made.json()["id"]), "farmer")
    assert client.post("/auth/email/resend", headers=farmer).status_code == 429            # one was just queued at sign-up
    db = SessionLocal()
    db.query(EmailOutbox).filter(EmailOutbox.user_id == uuid.UUID(made.json()["id"])).update({"created_at": datetime.now(timezone.utc) - timedelta(minutes=10)})
    db.commit()
    db.close()
    assert client.post("/auth/email/resend", headers=farmer).json()["status"] == "queued"
    monkeypatch.setattr(settings, "email_provider", "none")
    assert client.post("/auth/email/resend", headers=farmer).status_code == 503


def _state(uid: uuid.UUID) -> EmailOutbox:
    db = SessionLocal()
    try:
        row = db.query(EmailOutbox).filter(EmailOutbox.user_id == uid).one()
        db.expunge(row)
        return row
    finally:
        db.close()


def _step(minutes: int = 0) -> dict:
    db = SessionLocal()
    try:
        return mail.process_outbox(db, now=datetime.now(timezone.utc) + timedelta(minutes=minutes), limit=1000)
    finally:
        db.close()


def test_a_busy_email_service_is_retried_then_given_up_on(on, monkeypatch) -> None:
    monkeypatch.setattr(settings, "email_daily_limit", 10_000)
    uid = _only(_register(f"busy{uuid.uuid4().hex[:8]}@example.com")[0].json()["id"])
    on.answers.extend([_reply(503, {"message": "busy"})] * 3)
    _step(0)
    row = _state(uid)
    assert row.status == "pending" and row.attempts == 1 and "HTTP 503" in row.last_error
    assert _step(1)["sent"] == 0 and len(on) == 1                         # not before its waiting time is over
    _step(6)
    assert _state(uid).attempts == 2 and _state(uid).status == "pending"
    _step(30)
    row = _state(uid)
    assert row.status == "failed" and row.attempts == 3


def test_a_refused_key_waits_and_never_shows_the_key(on, monkeypatch) -> None:
    monkeypatch.setattr(settings, "email_daily_limit", 10_000)
    uid = _only(_register(f"key{uuid.uuid4().hex[:8]}@example.com")[0].json()["id"])
    on.answers.append(_reply(401, {"message": "Key not found xkeysib-SECRET-TEST"}))
    _step(0)
    row = _state(uid)
    assert row.status == "pending" and "HTTP 401" in row.last_error and "SECRET" not in row.last_error
    assert _step(5)["sent"] == 0 and len(on) == 1                         # waits about half an hour for the owner to fix it
    assert _step(40)["sent"] == 1 and _state(uid).status == "sent"


def test_a_rejected_message_fails_for_good(on, monkeypatch) -> None:
    monkeypatch.setattr(settings, "email_daily_limit", 10_000)
    uid = _only(_register(f"bad{uuid.uuid4().hex[:8]}@example.com")[0].json()["id"])
    on.answers.append(_reply(400, {"message": "Sender not valid"}))
    assert _step(0)["failed"] == 1
    row = _state(uid)
    assert row.status == "failed" and "Sender not valid" in row.last_error


def test_daily_limit_and_old_messages(on, monkeypatch) -> None:
    ids = []
    for _ in range(3):
        made, _p = _register(f"lim{uuid.uuid4().hex[:8]}@example.com")
        ids.append(uuid.UUID(made.json()["id"]))
    db = SessionLocal()
    db.query(EmailOutbox).filter(EmailOutbox.status == "pending", EmailOutbox.user_id.not_in(ids)).update({"status": "expired"})
    db.commit()
    monkeypatch.setattr(settings, "email_daily_limit", mail.sent_in_last_day(db, datetime.now(timezone.utc)) + 2)
    done = mail.process_outbox(db)
    assert done["sent"] == 2 and len(on) == 2                                                    # the third waits for tomorrow
    waiting = db.query(EmailOutbox).filter(EmailOutbox.user_id.in_(ids), EmailOutbox.status == "pending").all()
    assert len(waiting) == 1
    old = mail.process_outbox(db, now=datetime.now(timezone.utc) + timedelta(days=4))
    assert old["dropped"] >= 1 and old["sent"] == 0                                              # too old to send now
    db.close()


def test_a_person_who_stops_emails_before_sending_gets_nothing(on) -> None:
    made, _ = _register(f"late{uuid.uuid4().hex[:6]}@example.com")
    uid = uuid.UUID(made.json()["id"])
    db = SessionLocal()
    user = db.get(User, uid)
    user.email_verified_at = datetime.now(timezone.utc)
    db.commit()
    db.close()
    _only(uid)
    _run()
    _notify(uid)
    db = SessionLocal()
    db.get(User, uid).email_opt_out = True
    db.commit()
    db.close()
    before = len(on)
    _only(uid)
    _run()
    assert len(on) == before


def test_resend_service_shape(monkeypatch) -> None:
    monkeypatch.setattr(settings, "email_provider", "resend")
    monkeypatch.setattr(settings, "email_api_key", "re_SECRET")
    monkeypatch.setattr(settings, "email_from", "office@example.org")
    seen = {}

    def post(url, headers=None, json=None, timeout=None):
        seen.update(url=url, headers=headers, json=json)
        return _reply(200, {"id": "abc"})

    monkeypatch.setattr(mail.httpx, "post", post)
    mail.send_now("a@example.com", "Hi", "Body text", "https://x/unsub")
    assert seen["url"] == "https://api.resend.com/emails" and seen["headers"]["Authorization"] == "Bearer re_SECRET"
    assert seen["json"]["from"] == "J-AGRIC AI <office@example.org>" and seen["json"]["to"] == ["a@example.com"] and seen["json"]["text"] == "Body text"
    assert seen["json"]["headers"] == {"List-Unsubscribe": "<https://x/unsub>"}


def test_owner_email_check_and_status(on) -> None:
    w = World()
    assert client.post("/email/check", headers=w.admin_h, json={"to": "me@example.com"}).status_code == 403
    assert client.get("/email/status", headers=w.officer_h).status_code == 403
    good = client.post("/email/check", headers=w.state_h, json={"to": "me@example.com"})
    assert good.status_code == 200 and good.json()["ok"] is True and on[-1]["json"]["to"] == [{"email": "me@example.com"}]
    on.answers.append(_reply(403, {"message": "Sender not allowed xkeysib-SECRET-TEST"}))
    bad = client.post("/email/check", headers=w.state_h, json={"to": "me@example.com"}).json()
    assert bad["ok"] is False and "HTTP 403" in bad["technical"] and "SECRET" not in str(bad)
    on.answers.append(httpx.ConnectTimeout("slow"))
    assert "ConnectTimeout" in client.post("/email/check", headers=w.state_h, json={"to": "me@example.com"}).json()["technical"]
    status = client.get("/email/status", headers=w.state_h).json()
    assert status["enabled"] is True and status["provider"] == "brevo" and "SECRET" not in str(status)
    assert client.post("/email/check", headers=w.state_h, json={"to": "not-an-address"}).status_code == 422


def test_check_says_so_when_email_is_off(monkeypatch) -> None:
    w = World()
    monkeypatch.setattr(settings, "email_provider", "none")
    off = client.post("/email/check", headers=w.state_h, json={"to": "me@example.com"}).json()
    assert off["ok"] is False and "not switched on" in off["problem"]
    assert client.get("/email/status", headers=w.state_h).json()["enabled"] is False


def test_announcements_are_emailed_only_to_confirmed_addresses(on) -> None:
    w = World()
    confirmed, plain = w.farmer(), w.farmer()
    db = SessionLocal()
    for farmer, address, verified in ((confirmed, f"c{uuid.uuid4().hex[:6]}@example.com", True), (plain, f"p{uuid.uuid4().hex[:6]}@example.com", False)):
        user = db.get(User, farmer["id"])
        user.email = address
        user.email_verified_at = datetime.now(timezone.utc) if verified else None
    db.commit()
    db.close()
    sent = client.post("/announcements", headers=w.admin_h, json={"title": "Field day", "message": "Field day at the LGA office on Friday.", "scope": "lga"})
    assert sent.status_code == 201 and sent.json()["farmers"] == 2 and sent.json()["by_email"] == 1 and sent.json()["email_on"] is True
    assert len(_outbox(confirmed["id"], "notice")) == 1 and _outbox(plain["id"], "notice") == []
