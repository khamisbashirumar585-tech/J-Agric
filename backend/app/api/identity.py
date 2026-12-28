from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.access import STATE_LEVEL, officer_profile
from app.api.dependencies import get_current_user, require_roles
from app.core.audit import record_audit
from app.core.database import get_db
from app.core.identity import (
    IdentityError,
    check_face_photo,
    decode_data_url,
    decrypt_nin,
    encrypt_nin,
    get_nin_verifier,
    hash_nin,
    mask_nin,
    normalize_nin,
)
from app.models.entities import (
    FarmerIdentity,
    FarmerProfile,
    LocalGovernmentArea,
    Notification,
    User,
    UserRole,
    Ward,
)


router = APIRouter(prefix="/identity", tags=["farmer identity"])

REVIEW_ROLES = (UserRole.LGA_ADMIN, UserRole.STATE_ADMIN, UserRole.SUPER_ADMIN)
DUPLICATE_NIN = "This NIN is already registered on another account. If it is yours, sign in with that account or contact your LGA agricultural office."


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PhotoCheckRequest(BaseModel):
    photo: str = Field(max_length=6_000_000)


class IdentityRequest(BaseModel):
    nin: str = Field(max_length=40)
    nin_consent: bool = False
    photo: str = Field(max_length=6_000_000)


class PhotoRequest(BaseModel):
    photo: str = Field(max_length=6_000_000)


class DecisionRequest(BaseModel):
    decision: str = Field(pattern="^(verified|rejected)$")
    note: str | None = Field(default=None, max_length=500)


def validated_photo(value: str):
    try:
        return check_face_photo(decode_data_url(value))
    except IdentityError as error:
        raise HTTPException(status_code=422, detail=str(error))


def validated_nin(db: Session, raw: str, *, own_id: UUID | None = None) -> str:
    try:
        nin = normalize_nin(raw)
    except IdentityError as error:
        raise HTTPException(status_code=422, detail=str(error))
    clash = db.scalar(select(FarmerIdentity.id).where(FarmerIdentity.nin_hash == hash_nin(nin)))
    if clash is not None and clash != own_id:
        raise HTTPException(status_code=409, detail=DUPLICATE_NIN)
    return nin


def submit_identity(db: Session, user: User, *, nin_raw: str, consent: bool, photo_value: str, request: Request) -> FarmerIdentity:
    """Validate and store a farmer's NIN and photo as 'pending'. The caller commits."""
    if not consent:
        raise HTTPException(status_code=422, detail="Please tick the box to agree that we may keep your NIN and photo to check your identity.")
    existing = db.scalar(select(FarmerIdentity).where(FarmerIdentity.user_id == user.id))
    if existing is not None and existing.status != "rejected":
        raise HTTPException(status_code=409, detail="Your NIN and photo are already submitted.")
    nin = validated_nin(db, nin_raw, own_id=existing.id if existing else None)
    photo = validated_photo(photo_value)
    outcome = get_nin_verifier().verify(nin, photo.jpeg)

    record = existing or FarmerIdentity(user_id=user.id)
    record.nin_encrypted = encrypt_nin(nin)
    record.nin_hash = hash_nin(nin)
    record.nin_last4 = nin[-4:]
    record.consent_at = utcnow()
    record.photo = photo.jpeg
    record.photo_content_type = "image/jpeg"
    record.face_score = photo.face_score
    record.status = outcome.status
    record.verification_method = outcome.method
    record.reviewed_by_id = None
    record.reviewed_at = utcnow() if outcome.status != "pending" else None
    record.review_note = outcome.note
    db.add(record)
    db.flush()
    record_audit(db, action="identity.submitted", entity_type="farmer_identity", actor_id=user.id, entity_id=record.id, request=request)
    return record


def identity_summary(record: FarmerIdentity | None) -> dict:
    if record is None:
        return {"status": "missing", "nin_masked": None, "has_photo": False, "review_note": None, "reviewed_at": None}
    return {
        "status": record.status,
        "nin_masked": mask_nin(record.nin_last4),
        "has_photo": True,
        "review_note": record.review_note,
        "reviewed_at": record.reviewed_at,
    }


@router.post("/photo-check")
def photo_check(payload: PhotoCheckRequest) -> dict:
    """Lets the registration form tell the farmer straight away whether the photo will be accepted."""
    try:
        check_face_photo(decode_data_url(payload.photo))
    except IdentityError as error:
        return {"ok": False, "message": str(error)}
    return {"ok": True, "message": "Face found. This photo is fine."}


@router.get("/me")
def my_identity(db: Session = Depends(get_db), current_user: User = Depends(require_roles(UserRole.FARMER))) -> dict:
    return identity_summary(db.scalar(select(FarmerIdentity).where(FarmerIdentity.user_id == current_user.id)))


@router.post("/me", status_code=201)
def add_my_identity(
    payload: IdentityRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.FARMER)),
) -> dict:
    record = submit_identity(db, current_user, nin_raw=payload.nin, consent=payload.nin_consent, photo_value=payload.photo, request=request)
    db.commit()
    return identity_summary(record)


@router.put("/photo")
def change_my_photo(
    payload: PhotoRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.FARMER)),
) -> dict:
    record = db.scalar(select(FarmerIdentity).where(FarmerIdentity.user_id == current_user.id))
    if record is None:
        raise HTTPException(status_code=409, detail="Add your NIN together with your photo first.")
    photo = validated_photo(payload.photo)
    record.photo = photo.jpeg
    record.face_score = photo.face_score
    if record.status == "verified":
        # The verified match was made with the old picture, so staff must look again.
        record.status = "pending"
        record.verification_method = "manual"
        record.reviewed_at = None
        record.review_note = "Photo changed after verification."
    record_audit(db, action="identity.photo_changed", entity_type="farmer_identity", actor_id=current_user.id, entity_id=record.id, request=request)
    db.commit()
    return identity_summary(record)


def _can_see_photo(db: Session, viewer: User, owner_id: UUID) -> bool:
    if viewer.id == owner_id:
        return True
    if viewer.role in STATE_LEVEL:
        return True
    profile = db.scalar(select(FarmerProfile).where(FarmerProfile.user_id == owner_id))
    if profile is None:
        return False
    if viewer.role == UserRole.LGA_ADMIN:
        return viewer.managed_lga_id is not None and viewer.managed_lga_id == profile.lga_id
    if viewer.role == UserRole.EXTENSION_OFFICER:
        officer = officer_profile(db, viewer)
        return officer is not None and officer.lga_id == profile.lga_id
    return False


@router.get("/photo/{user_id}")
def photo(user_id: UUID, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> Response:
    if not _can_see_photo(db, current_user, user_id):
        raise HTTPException(status_code=403, detail="You cannot view this photo.")
    record = db.scalar(select(FarmerIdentity).where(FarmerIdentity.user_id == user_id))
    if record is None or not record.photo:
        raise HTTPException(status_code=404, detail="No photo.")
    return Response(
        content=record.photo,
        media_type=record.photo_content_type,
        headers={"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"},
    )


# ------------------------------------------------------------------ Staff review

def _review_scope(db: Session, staff: User) -> UUID | None:
    if staff.role in STATE_LEVEL:
        return None
    if staff.managed_lga_id is None:
        raise HTTPException(status_code=403, detail="No LGA jurisdiction is assigned to this account.")
    return staff.managed_lga_id


def _staff_row(profile: FarmerProfile, user: User, lga_name: str, record: FarmerIdentity | None) -> dict:
    return {
        "user_id": str(user.id),
        "farmer_number": profile.farmer_number,
        "full_name": user.full_name,
        "phone": user.phone,
        "lga_name": lga_name,
        "community": profile.community,
        "registered_at": profile.created_at,
        **identity_summary(record),
        "submitted_at": record.created_at if record else None,
        "verification_method": record.verification_method if record else None,
    }


@router.get("/review")
def review_list(
    response: Response,
    status: str = Query(default="pending", pattern="^(pending|verified|rejected|missing|all)$"),
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    staff: User = Depends(require_roles(*REVIEW_ROLES)),
) -> list[dict]:
    scope = _review_scope(db, staff)
    conditions = []
    if scope:
        conditions.append(FarmerProfile.lga_id == scope)
    if status == "missing":
        conditions.append(FarmerIdentity.id.is_(None))
    elif status != "all":
        conditions.append(FarmerIdentity.status == status)
    if q:
        pattern = f"%{q.strip()}%"
        conditions.append(or_(User.full_name.ilike(pattern), User.phone.ilike(pattern), FarmerProfile.farmer_number.ilike(pattern)))

    joined = (
        select(FarmerProfile, User, LocalGovernmentArea.name, FarmerIdentity)
        .join(User, User.id == FarmerProfile.user_id)
        .join(LocalGovernmentArea, LocalGovernmentArea.id == FarmerProfile.lga_id)
        .outerjoin(FarmerIdentity, FarmerIdentity.user_id == User.id)
        .where(*conditions)
    )
    total = db.scalar(select(func.count()).select_from(joined.order_by(None).subquery())) or 0
    response.headers["X-Total-Count"] = str(total)
    rows = db.execute(joined.order_by(FarmerProfile.created_at.desc()).limit(limit).offset(offset)).all()
    return [_staff_row(profile, user, lga_name, record) for profile, user, lga_name, record in rows]


def _load_for_review(db: Session, staff: User, user_id: UUID) -> tuple[FarmerProfile, User, str, FarmerIdentity]:
    scope = _review_scope(db, staff)
    row = db.execute(
        select(FarmerProfile, User, LocalGovernmentArea.name)
        .join(User, User.id == FarmerProfile.user_id)
        .join(LocalGovernmentArea, LocalGovernmentArea.id == FarmerProfile.lga_id)
        .where(User.id == user_id)
    ).first()
    if row is None or (scope and row[0].lga_id != scope):
        raise HTTPException(status_code=404, detail="Farmer not found in your area.")
    record = db.scalar(select(FarmerIdentity).where(FarmerIdentity.user_id == user_id))
    if record is None:
        raise HTTPException(status_code=404, detail="This farmer has not submitted a NIN yet.")
    return row[0], row[1], row[2], record


def _location_of(profile: FarmerProfile) -> dict | None:
    """The last place the farmer shared from. None until they have shared one."""
    if profile.latitude is None or profile.longitude is None:
        return None
    return {
        "latitude": profile.latitude,
        "longitude": profile.longitude,
        "accuracy_m": profile.location_accuracy_m,
        "updated_at": profile.location_updated_at,
    }


@router.get("/review/{user_id}")
def review_detail(
    user_id: UUID,
    request: Request,
    db: Session = Depends(get_db),
    staff: User = Depends(require_roles(*REVIEW_ROLES)),
) -> dict:
    profile, user, lga_name, record = _load_for_review(db, staff, user_id)
    try:
        nin = decrypt_nin(record.nin_encrypted)
    except IdentityError as error:
        raise HTTPException(status_code=500, detail=str(error))
    # Showing a full NIN is logged, so access can be checked later.
    record_audit(db, action="identity.nin_viewed", entity_type="farmer_identity", actor_id=staff.id, entity_id=record.id, request=request)
    db.commit()
    return {
        **_staff_row(profile, user, lga_name, record),
        "nin": nin,
        "face_score": record.face_score,
        "location": _location_of(profile),
    }


@router.post("/review/{user_id}/decision")
def review_decision(
    user_id: UUID,
    payload: DecisionRequest,
    request: Request,
    db: Session = Depends(get_db),
    staff: User = Depends(require_roles(*REVIEW_ROLES)),
) -> dict:
    profile, user, lga_name, record = _load_for_review(db, staff, user_id)
    note = (payload.note or "").strip() or None
    if payload.decision == "rejected" and not note:
        raise HTTPException(status_code=422, detail="Give a short reason so the farmer knows what to fix.")
    record.status = payload.decision
    record.review_note = note
    record.reviewed_by_id = staff.id
    record.reviewed_at = utcnow()
    record.verification_method = "manual"
    db.add(Notification(
        user_id=user.id,
        title="Identity verified" if payload.decision == "verified" else "Identity check needs your attention",
        message=(
            "Your NIN and photo have been verified."
            if payload.decision == "verified"
            else f"Your NIN or photo was not accepted: {note} Open Account to send them again."
        ),
        type="identity_" + payload.decision,
        related_entity_type="farmer_identity",
        related_entity_id=record.id,
    ))
    record_audit(
        db, action=f"identity.{payload.decision}", entity_type="farmer_identity", actor_id=staff.id,
        entity_id=record.id, request=request, details={"note": note},
    )
    db.commit()
    return _staff_row(profile, user, lga_name, record)


# ------------------------------------------------------------------ ID cards (verified farmers only)

CARD_NOTE = "A J-AGRIC AI platform card. It is not a government identity document."


def _card_row(profile: FarmerProfile, user: User, lga_name: str, ward_name: str, record: FarmerIdentity) -> dict:
    return {
        "user_id": str(user.id),
        "farmer_number": profile.farmer_number,
        "full_name": user.full_name,
        "lga_name": lga_name,
        "ward_name": ward_name,
        "community": profile.community,
        "nin_masked": mask_nin(record.nin_last4),
        "verified_at": record.reviewed_at,
    }


@router.get("/cards")
def card_list(
    response: Response,
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=24, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    staff: User = Depends(require_roles(*REVIEW_ROLES)),
) -> list[dict]:
    """Farmers whose NIN and photo staff have verified. Only these can have an ID card printed."""
    scope = _review_scope(db, staff)
    conditions = [FarmerIdentity.status == "verified"]
    if scope:
        conditions.append(FarmerProfile.lga_id == scope)
    if q:
        pattern = f"%{q.strip()}%"
        conditions.append(or_(User.full_name.ilike(pattern), User.phone.ilike(pattern), FarmerProfile.farmer_number.ilike(pattern)))
    joined = (
        select(FarmerProfile, User, LocalGovernmentArea.name, Ward.name, FarmerIdentity)
        .join(User, User.id == FarmerProfile.user_id)
        .join(LocalGovernmentArea, LocalGovernmentArea.id == FarmerProfile.lga_id)
        .join(Ward, Ward.id == FarmerProfile.ward_id)
        .join(FarmerIdentity, FarmerIdentity.user_id == User.id)
        .where(*conditions)
    )
    total = db.scalar(select(func.count()).select_from(joined.order_by(None).subquery())) or 0
    response.headers["X-Total-Count"] = str(total)
    rows = db.execute(joined.order_by(User.full_name, FarmerProfile.farmer_number).limit(limit).offset(offset)).all()
    return [_card_row(profile, user, lga, ward, record) for profile, user, lga, ward, record in rows]


class CardPrintLog(BaseModel):
    user_ids: list[UUID] = Field(min_length=1, max_length=100)


@router.post("/cards/printed")
def card_printed(
    payload: CardPrintLog,
    request: Request,
    db: Session = Depends(get_db),
    staff: User = Depends(require_roles(*REVIEW_ROLES)),
) -> dict:
    """Written down each time staff print cards, so it is clear who printed whose card and when."""
    scope = _review_scope(db, staff)
    conditions = [User.id.in_(payload.user_ids), FarmerIdentity.status == "verified"]
    if scope:
        conditions.append(FarmerProfile.lga_id == scope)
    numbers = db.scalars(
        select(FarmerProfile.farmer_number)
        .join(User, User.id == FarmerProfile.user_id)
        .join(FarmerIdentity, FarmerIdentity.user_id == User.id)
        .where(*conditions)
    ).all()
    if not numbers:
        raise HTTPException(status_code=404, detail="No verified farmers found in your area for these cards.")
    record_audit(
        db, action="identity.card_printed", entity_type="farmer_identity", actor_id=staff.id, request=request,
        details={"count": len(numbers), "farmer_numbers": sorted(numbers)},
    )
    db.commit()
    return {"logged": len(numbers)}


def _short_name(full_name: str) -> str:
    parts = full_name.split()
    if len(parts) <= 1:
        return full_name.strip()
    return f"{parts[0]} {parts[-1][0].upper()}."


@router.get("/card/{farmer_number}")
def check_card(farmer_number: str, db: Session = Depends(get_db)) -> dict:
    """Public: the page the QR code on a card opens. It says only whether the card is valid, with a short name and the LGA.

    Cards that do not exist and cards whose farmer is no longer verified give the same answer.
    """
    raw = farmer_number.strip()[:30]
    numbers = {raw, raw.upper()}  # numbers are stored in capitals; a hand-typed address may not be
    row = db.execute(
        select(FarmerProfile, User, LocalGovernmentArea.name, FarmerIdentity)
        .join(User, User.id == FarmerProfile.user_id)
        .join(LocalGovernmentArea, LocalGovernmentArea.id == FarmerProfile.lga_id)
        .join(FarmerIdentity, FarmerIdentity.user_id == User.id)
        .where(FarmerProfile.farmer_number.in_(numbers), FarmerIdentity.status == "verified", User.is_active.is_(True))
    ).first()
    if row is None:
        return {"valid": False}
    profile, user, lga_name, record = row
    return {
        "valid": True,
        "farmer_number": profile.farmer_number,
        "name": _short_name(user.full_name),
        "lga_name": lga_name,
        "verified_at": record.reviewed_at,
        "note": CARD_NOTE,
    }
