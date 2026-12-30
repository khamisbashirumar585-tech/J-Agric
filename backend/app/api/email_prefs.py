"""Email settings for a person (add, confirm, stop), the owner's email check, and staff announcements."""
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.access import STATE_LEVEL
from app.api.auth import CurrentUserResponse, serialize_user
from app.api.chat import GENERAL, lga_key, lga_of, post_announcement
from app.api.dependencies import get_current_user, require_roles
from app.core.audit import record_audit
from app.core.config import settings
from app.core.database import get_db
from app.core.email import (
    EmailUnavailableError,
    can_get_notices,
    email_enabled,
    process_outbox,
    queue_verification,
    read_token,
    send_test,
    sent_in_last_day,
)
from app.models.entities import EmailOutbox, FarmerProfile, LocalGovernmentArea, Notification, User, UserRole

router = APIRouter(tags=["email and announcements"])


class EmailRequest(BaseModel):
    email: EmailStr | None = None  # null removes the address


@router.put("/auth/email", response_model=CurrentUserResponse)
def set_email(request: EmailRequest, http_request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> CurrentUserResponse:
    email = str(request.email).strip().lower() if request.email else None
    if email != (user.email or "").lower():
        if email and db.scalar(select(User.id).where(func.lower(User.email) == email, User.id != user.id)) is not None:
            raise HTTPException(status_code=409, detail="This email address is already used by another account.")
        user.email, user.email_verified_at = email, None
        record_audit(db, action="user.email_changed", entity_type="user", actor_id=user.id, entity_id=user.id, request=http_request)
        db.flush()
        if email:
            queue_verification(db, user)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(status_code=409, detail="This email address is already used by another account.")
        db.refresh(user)
    return serialize_user(user)


@router.post("/auth/email/resend")
def resend_verification(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict[str, str]:
    if not user.email:
        raise HTTPException(status_code=422, detail="Add your email address first.")
    if user.email_verified_at is not None:
        return {"status": "already_confirmed"}
    if not email_enabled():
        raise HTTPException(status_code=503, detail="Email is not switched on yet. Please try again later.")
    recent = db.scalar(select(func.count(EmailOutbox.id)).where(
        EmailOutbox.user_id == user.id, EmailOutbox.kind == "verify", EmailOutbox.created_at > datetime.now(timezone.utc) - timedelta(minutes=3),
    )) or 0
    if recent:
        raise HTTPException(status_code=429, detail="We just sent you a confirmation email. Check your inbox and spam folder, then try again in a few minutes.")
    queue_verification(db, user)
    db.commit()
    return {"status": "queued"}


class TokenRequest(BaseModel):
    token: str = Field(min_length=10, max_length=2000)


def _user_for_token(db: Session, token: str, purpose: str) -> User:
    try:
        user_id, email = read_token(token, purpose)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    user = db.get(User, user_id)
    # A link made for an address the person has since changed no longer works.
    if user is None or not user.email or user.email.lower() != email:
        raise HTTPException(status_code=400, detail="This link is not valid any more. Open the app and request a new one.")
    return user


@router.post("/auth/email/verify")
def verify_email(request: TokenRequest, db: Session = Depends(get_db)) -> dict[str, object]:
    user = _user_for_token(db, request.token, "verify-email")
    if user.email_verified_at is None:
        user.email_verified_at = datetime.now(timezone.utc)
        db.commit()
    return {"verified": True, "email": user.email}


@router.post("/auth/email/unsubscribe")
def unsubscribe(request: TokenRequest, db: Session = Depends(get_db)) -> dict[str, object]:
    user = _user_for_token(db, request.token, "unsubscribe")
    if not user.email_opt_out:
        user.email_opt_out = True
        db.commit()
    return {"unsubscribed": True, "email": user.email}


class PreferenceRequest(BaseModel):
    notices: bool


@router.put("/auth/email/preferences", response_model=CurrentUserResponse)
def set_preferences(request: PreferenceRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> CurrentUserResponse:
    user.email_opt_out = not request.notices
    db.commit()
    db.refresh(user)
    return serialize_user(user)


# -- the owner's email check ---------------------------------------------------------------------------------------

class EmailCheckRequest(BaseModel):
    to: EmailStr


@router.get("/email/status")
def email_status(db: Session = Depends(get_db), user: User = Depends(require_roles(UserRole.STATE_ADMIN, UserRole.SUPER_ADMIN))) -> dict[str, object]:
    counts = dict(db.execute(select(EmailOutbox.status, func.count()).group_by(EmailOutbox.status)).all())
    recent_problem = db.scalar(
        select(EmailOutbox.last_error).where(EmailOutbox.last_error.is_not(None), EmailOutbox.status.in_(("failed", "pending"))).order_by(EmailOutbox.updated_at.desc()).limit(1)
    )
    return {
        "provider": settings.email_provider,
        "enabled": email_enabled(),
        "key_saved": bool(settings.email_api_key),
        "from_saved": bool(settings.email_from),
        "from_address": settings.email_from,
        "daily_limit": settings.email_daily_limit,
        "sent_last_24h": sent_in_last_day(db, datetime.now(timezone.utc)),
        "waiting": counts.get("pending", 0),
        "failed": counts.get("failed", 0),
        "recent_problem": recent_problem,
        "people_with_confirmed_email": db.scalar(select(func.count(User.id)).where(User.email_verified_at.is_not(None), User.email_opt_out.is_(False))) or 0,
        "people_with_unconfirmed_email": db.scalar(select(func.count(User.id)).where(User.email.is_not(None), User.email_verified_at.is_(None))) or 0,
        "app_url": settings.app_url,
    }


@router.post("/email/check")
def email_check(
    request: EmailCheckRequest, http_request: Request, db: Session = Depends(get_db),
    user: User = Depends(require_roles(UserRole.STATE_ADMIN, UserRole.SUPER_ADMIN)),
) -> dict[str, object]:
    result: dict[str, object] = {"ok": False, "ms": 0, "problem": "", "technical": "", "summary": ""}
    try:
        result["ms"] = send_test(str(request.to))
        result.update(ok=True, summary=f"A test email was handed to the email service for {request.to}. Check that inbox (and the spam folder).")
    except EmailUnavailableError as error:
        result.update(problem=str(error), technical=error.detail, summary="The test email was not sent. See the reason below.")
    except Exception as error:
        result.update(problem="The test hit an unexpected error.", technical=error.__class__.__name__, summary="The test email was not sent.")
    record_audit(db, action="email.check_run", entity_type="system", actor_id=user.id, request=http_request, details={"ok": result["ok"]})
    db.commit()
    return result


@router.post("/email/send-waiting")
def send_waiting_now(db: Session = Depends(get_db), user: User = Depends(require_roles(UserRole.STATE_ADMIN, UserRole.SUPER_ADMIN))) -> dict[str, int]:
    """Send the waiting emails now, instead of waiting for the background worker's next round."""
    return process_outbox(db)


# -- announcements ---------------------------------------------------------------------------------------------------

class AnnouncementRequest(BaseModel):
    title: str = Field(min_length=3, max_length=150)
    message: str = Field(min_length=3, max_length=1500)
    scope: str = Field(default="lga", description='"all" for every farmer in Jigawa, or "lga" for one LGA')
    lga_id: UUID | None = None


@router.post("/announcements", status_code=201)
def announce(
    request: AnnouncementRequest, http_request: Request, db: Session = Depends(get_db),
    user: User = Depends(require_roles(UserRole.LGA_ADMIN, UserRole.STATE_ADMIN, UserRole.SUPER_ADMIN)),
) -> dict[str, object]:
    """A notice to farmers: an in-app notification (also sent by email where confirmed) and a post in the chat room."""
    state_level = user.role in STATE_LEVEL
    if request.scope == "all":
        if not state_level:
            raise HTTPException(status_code=403, detail="Only state-level staff can write to every farmer in Jigawa.")
        lga_id, room_key, where = None, GENERAL, "all farmers in Jigawa"
    elif request.scope == "lga":
        lga_id = request.lga_id if state_level else lga_of(db, user)
        if lga_id is None:
            raise HTTPException(status_code=422, detail="Choose the local government area.")
        if not state_level and request.lga_id not in (None, lga_id):
            raise HTTPException(status_code=403, detail="You can only write to farmers in your own local government area.")
        lga = db.get(LocalGovernmentArea, lga_id)
        if lga is None:
            raise HTTPException(status_code=404, detail="We could not find that local government area.")
        room_key, where = lga_key(lga_id), f"farmers in {lga.name}"
    else:
        raise HTTPException(status_code=422, detail="Choose who should get this notice.")

    farmers = select(User).join(FarmerProfile, FarmerProfile.user_id == User.id).where(User.role == UserRole.FARMER, User.is_active.is_(True))
    if lga_id is not None:
        farmers = farmers.where(FarmerProfile.lga_id == lga_id)
    people = db.scalars(farmers).all()
    title, message = request.title.strip(), request.message.strip()
    for person in people:
        db.add(Notification(user_id=person.id, type="announcement", title=title, message=message))
    post_announcement(db, user, room_key, f"{title}\n\n{message}")
    record_audit(db, action="announcement.sent", entity_type="system", actor_id=user.id, request=http_request, details={"to": where, "farmers": len(people)})
    db.commit()
    by_email = sum(1 for person in people if can_get_notices(person)) if email_enabled() else 0
    return {"farmers": len(people), "by_email": by_email, "email_on": email_enabled(), "audience": where}
