"""Email: confirmation links, the sending service, and the outbox that a background worker empties.

Render's free plan blocks normal mail ports, so mail goes out through a web service (Brevo or Resend) over HTTPS.
Nothing is sent to an address until its owner has opened the confirmation link, and every notice carries a link
that stops further emails. Emails are queued in the database and sent a few at a time within a daily limit.
"""
import asyncio
import html
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from uuid import UUID

import httpx
import jwt
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.entities import EmailOutbox, Notification, User

logger = logging.getLogger("jagric.email")

PROVIDERS = {"brevo", "resend"}
EVERY_SECONDS = 20
BATCH = 20
MAX_ATTEMPTS = 3
VERIFY_DAYS = 7
UNSUBSCRIBE_DAYS = 365
EXPIRE_AFTER = timedelta(days=3)  # an email that could not go out within this long is dropped, not sent late


class EmailUnavailableError(RuntimeError):
    """The email service could not take the message. `detail` is the service's own reason, with no key in it."""

    def __init__(self, message: str, detail: str = "", permanent: bool = False) -> None:
        super().__init__(message)
        self.detail = detail
        self.permanent = permanent


def email_enabled() -> bool:
    return settings.email_provider in PROVIDERS and bool(settings.email_api_key) and bool(settings.email_from)


# -- links --------------------------------------------------------------------------------------------------------

def make_token(user: User, purpose: str, days: int) -> str:
    claims = {
        "sub": str(user.id),
        "purpose": purpose,
        "email": (user.email or "").lower(),
        "exp": datetime.now(timezone.utc) + timedelta(days=days),
    }
    return jwt.encode(claims, settings.secret_key, algorithm="HS256")


def read_token(token: str, purpose: str) -> tuple[UUID, str]:
    """Return (user id, email the link was made for). Raises ValueError when the link is wrong or has expired."""
    try:
        claims = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
        if claims.get("purpose") != purpose:
            raise ValueError("wrong purpose")
        return UUID(claims["sub"]), str(claims.get("email", ""))
    except (jwt.PyJWTError, KeyError, TypeError, ValueError) as error:
        raise ValueError("This link is not valid or has expired.") from error


def verify_link(user: User) -> str:
    return f"{settings.app_url}/email/verify?token={make_token(user, 'verify-email', VERIFY_DAYS)}"


def unsubscribe_link(user: User) -> str:
    return f"{settings.app_url}/email/unsubscribe?token={make_token(user, 'unsubscribe', UNSUBSCRIBE_DAYS)}"


# -- the sending service -------------------------------------------------------------------------------------------

def _html(subject: str, body: str) -> str:
    safe = html.escape(body)
    safe = re.sub(r"(https?://[^\s<]+)", r'<a href="\1">\1</a>', safe)
    paragraphs = "".join(f"<p style=\"margin:0 0 14px\">{part.replace(chr(10), '<br>')}</p>" for part in safe.split("\n\n") if part.strip())
    return (
        "<!doctype html><html><body style=\"margin:0;padding:20px;background:#f4f7f4;font-family:Arial,Helvetica,sans-serif;color:#1d2b22\">"
        "<div style=\"max-width:560px;margin:0 auto;background:#ffffff;border-radius:10px;padding:24px;line-height:1.5\">"
        f"<h2 style=\"margin:0 0 16px;color:#1f6b3a\">{html.escape(subject)}</h2>{paragraphs}"
        "</div></body></html>"
    )


def _reason(response: httpx.Response) -> str:
    message: object = ""
    try:
        data = response.json()
        if isinstance(data, dict):
            error = data.get("error")
            message = data.get("message") or (error.get("message") if isinstance(error, dict) else error) or ""
    except ValueError:
        pass
    text = str(message or response.text or "").strip().replace("\n", " ")[:260]
    if settings.email_api_key:
        text = text.replace(settings.email_api_key, "[key]")
    return f"HTTP {response.status_code}: {text}" if text else f"HTTP {response.status_code}"


def send_now(to_email: str, subject: str, body: str, unsubscribe_url: str | None = None, timeout: float = 20.0) -> None:
    """Hand one email to the sending service. Raises EmailUnavailableError with the service's reason."""
    if not email_enabled():
        raise EmailUnavailableError(
            "Email is not switched on yet. Set EMAIL_PROVIDER, EMAIL_API_KEY and EMAIL_FROM in Render.", "EMAIL_PROVIDER, EMAIL_API_KEY or EMAIL_FROM is empty.", permanent=True
        )
    sender = settings.email_from.strip()
    headers = {"List-Unsubscribe": f"<{unsubscribe_url}>"} if unsubscribe_url else {}
    try:
        if settings.email_provider == "brevo":
            response = httpx.post(
                "https://api.brevo.com/v3/smtp/email",
                headers={"api-key": settings.email_api_key, "accept": "application/json", "content-type": "application/json"},
                json={
                    "sender": {"name": settings.email_from_name, "email": sender},
                    "to": [{"email": to_email}],
                    "subject": subject,
                    "htmlContent": _html(subject, body),
                    **({"headers": headers} if headers else {}),
                },
                timeout=timeout,
            )
        else:
            response = httpx.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {settings.email_api_key}"},
                json={
                    "from": f"{settings.email_from_name} <{sender}>",
                    "to": [to_email],
                    "subject": subject,
                    "html": _html(subject, body),
                    "text": body,
                    **({"headers": headers} if headers else {}),
                },
                timeout=timeout,
            )
    except httpx.HTTPError as error:
        raise EmailUnavailableError("The email service did not answer. It will be tried again.", f"Network problem: {error.__class__.__name__}") from error
    if response.status_code // 100 == 2:
        return
    why = _reason(response)
    status = response.status_code
    if status in (401, 403):
        raise EmailUnavailableError("The email service refused the key or the sender address. Check EMAIL_API_KEY and EMAIL_FROM.", why, permanent=True)
    if status == 429 or status >= 500 or status == 408:
        raise EmailUnavailableError("The email service is busy or over its limit. It will be tried again.", why)
    raise EmailUnavailableError("The email service did not accept this message.", why, permanent=True)


# -- the outbox ------------------------------------------------------------------------------------------------------

def can_get_notices(user: User | None) -> bool:
    return bool(user and user.is_active and user.email and user.email_verified_at is not None and not user.email_opt_out)


def queue_email(db: Session, *, user: User | None, to_email: str, kind: str, subject: str, body: str) -> None:
    db.add(EmailOutbox(user_id=user.id if user else None, to_email=to_email, kind=kind, subject=subject[:200], body=body, status="pending"))


def queue_verification(db: Session, user: User) -> bool:
    """Queue the "please confirm your email" message. Returns False when email is off or there is no address."""
    if not email_enabled() or not user.email:
        return False
    body = (
        f"Hello {user.full_name.split(' ')[0]},\n\n"
        "Please confirm that this email address is yours, so we can send you notices from J-AGRIC AI "
        "(complaint updates, programmes, and messages from your local government office).\n\n"
        f"Confirm my email: {verify_link(user)}\n\n"
        "If you did not add this address to a J-AGRIC AI account, ignore this email and nothing will be sent to you."
    )
    queue_email(db, user=user, to_email=user.email, kind="verify", subject="Confirm your email for J-AGRIC AI", body=body)
    return True


def notice_body(user: User, title: str, message: str) -> str:
    return (
        f"{title}\n\n{message}\n\n"
        f"Open J-AGRIC AI: {settings.app_url}/notifications\n\n"
        "You get this because you added this email address to your J-AGRIC AI account.\n"
        f"Stop these emails: {unsubscribe_link(user)}"
    )


@event.listens_for(Session, "before_flush")
def _email_new_notifications(session: Session, flush_context, instances) -> None:  # noqa: ANN001
    """Every notification someone gets in the app is also queued as an email, if they confirmed an address."""
    if not email_enabled():
        return
    for item in list(session.new):
        if not isinstance(item, Notification):
            continue
        user = session.get(User, item.user_id)
        if can_get_notices(user):
            session.add(EmailOutbox(
                user_id=user.id, to_email=user.email, kind="notice",
                subject=f"J-AGRIC AI: {item.title}"[:200], body=notice_body(user, item.title, item.message), status="pending",
            ))


def _aware(value: datetime | None) -> datetime | None:
    return value if value is None or value.tzinfo else value.replace(tzinfo=timezone.utc)


def sent_in_last_day(db: Session, now: datetime) -> int:
    return db.scalar(select(func.count(EmailOutbox.id)).where(EmailOutbox.status == "sent", EmailOutbox.sent_at > now - timedelta(days=1))) or 0


def process_outbox(db: Session, now: datetime | None = None, limit: int = BATCH) -> dict[str, int]:
    """Send waiting emails, oldest first, within the daily limit. Returns how many were sent, failed or dropped."""
    now = now or datetime.now(timezone.utc)
    result = {"sent": 0, "failed": 0, "dropped": 0}
    if not email_enabled():
        return result
    room = max(0, settings.email_daily_limit - sent_in_last_day(db, now))
    rows = db.scalars(
        select(EmailOutbox)
        .where(EmailOutbox.status == "pending", (EmailOutbox.next_attempt_at.is_(None)) | (EmailOutbox.next_attempt_at <= now))
        .order_by(EmailOutbox.created_at)
        .limit(min(limit, room) if room else 0)
    ).all()
    for row in rows:
        created = _aware(row.created_at) or now
        user = db.get(User, row.user_id) if row.user_id else None
        if now - created > EXPIRE_AFTER:
            row.status, row.last_error = "expired", "Not sent within 3 days."
            result["dropped"] += 1
            continue
        # Check again at sending time: the person may have changed their address or stopped the emails since.
        if row.kind == "notice" and not (can_get_notices(user) and user.email == row.to_email):
            row.status, row.last_error = "expired", "The person no longer gets notices at this address."
            result["dropped"] += 1
            continue
        if row.kind == "verify" and (user is None or user.email != row.to_email or user.email_verified_at is not None):
            row.status, row.last_error = "expired", "Already confirmed or address changed."
            result["dropped"] += 1
            continue
        try:
            send_now(row.to_email, row.subject, row.body, unsubscribe_link(user) if row.kind == "notice" and user else None)
        except EmailUnavailableError as error:
            row.attempts += 1
            row.last_error = (error.detail or str(error))[:400]
            if error.permanent and "refused the key" in str(error):
                # Every message would fail the same way; wait and let the owner fix the settings.
                row.next_attempt_at = now + timedelta(minutes=30)
                logger.error("Email service refused the key or sender: %s", error.detail)
                break
            if error.permanent or row.attempts >= MAX_ATTEMPTS:
                row.status = "failed"
                result["failed"] += 1
            else:
                row.next_attempt_at = now + timedelta(minutes=5 * row.attempts)
            continue
        row.status, row.sent_at, row.last_error = "sent", now, None
        result["sent"] += 1
    db.commit()
    return result


def run_outbox() -> None:
    try:
        with SessionLocal() as db:
            done = process_outbox(db)
        if done["sent"] or done["failed"]:
            logger.info("Emails: %s sent, %s failed, %s dropped", done["sent"], done["failed"], done["dropped"])
    except Exception:  # never stop the site because mail failed (for example before the migrations ran)
        logger.exception("Could not process the email outbox")


async def email_worker() -> None:
    while True:
        if email_enabled():
            await asyncio.to_thread(run_outbox)
        await asyncio.sleep(EVERY_SECONDS)


def send_test(to_email: str) -> int:
    """Send one message straight away, for the owner's email check. Returns milliseconds taken."""
    started = time.monotonic()
    send_now(to_email, "J-AGRIC AI test email", "This is a test from J-AGRIC AI. If you can read it, email is working.\n\nYou can delete this message.")
    return int((time.monotonic() - started) * 1000)
