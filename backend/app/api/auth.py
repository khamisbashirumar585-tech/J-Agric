from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.audit import record_audit
from app.core.database import get_db
from app.api.identity import submit_identity, validated_nin, validated_photo
from app.core.config import settings
from app.core.email import email_enabled, queue_verification
from app.core.phone import normalize_phone
from app.core.security import create_access_token, hash_password, verify_password
from app.models.entities import User, UserRole


router = APIRouter(prefix="/auth", tags=["authentication"])

# Verifying against this when the phone number is unknown keeps response time similar,
# so attackers cannot tell registered numbers from unregistered ones by timing.
_DUMMY_HASH = hash_password("not-a-real-password")


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    phone: str = Field(min_length=7, max_length=20)
    password: str = Field(min_length=8, max_length=128)
    # Required for new farmers (REQUIRE_FARMER_IDENTITY): the NIN, consent, and a clear photo of the face.
    nin: str | None = Field(default=None, max_length=40)
    nin_consent: bool = False
    photo: str | None = Field(default=None, max_length=6_000_000)
    # Required for new farmers (REQUIRE_FARMER_LOCATION). The farm details, with the location, are saved right after.
    latitude: float | None = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    longitude: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)
    privacy_accepted: bool = False  # the person ticked "I have read the privacy notice"
    # Where notices are sent. Required only when REQUIRE_FARMER_EMAIL is on; the address is confirmed by a link we send.
    email: EmailStr | None = None

    @field_validator("phone")
    @classmethod
    def _phone(cls, value: str) -> str:
        return normalize_phone(value)


class LoginRequest(BaseModel):
    phone: str = Field(min_length=7, max_length=20)
    password: str = Field(max_length=128)

    @field_validator("phone")
    @classmethod
    def _phone(cls, value: str) -> str:
        try:
            return normalize_phone(value)
        except ValueError:
            # Report bad credentials rather than a format hint.
            return "invalid"


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: UserRole


class CurrentUserResponse(BaseModel):
    id: str
    full_name: str
    phone: str
    email: str | None
    role: UserRole
    is_active: bool
    managed_lga_id: str | None = None
    privacy_accepted_at: datetime | None = None
    privacy_current: bool = True  # false when they have not agreed to the current privacy notice
    email_verified: bool = False
    email_notices: bool = True  # false after they chose to stop emails
    email_ready: bool = False  # the site can send email at all


def serialize_user(user: User) -> CurrentUserResponse:
    return CurrentUserResponse(
        id=str(user.id),
        full_name=user.full_name,
        phone=user.phone,
        email=user.email,
        role=user.role,
        is_active=user.is_active,
        managed_lga_id=str(user.managed_lga_id) if user.managed_lga_id else None,
        privacy_accepted_at=user.privacy_accepted_at,
        # Only farmers are asked to agree; staff accounts are made by administrators.
        privacy_current=user.role != UserRole.FARMER or user.privacy_version == settings.privacy_version,
        email_verified=user.email_verified_at is not None,
        email_notices=not user.email_opt_out,
        email_ready=email_enabled(),
    )


@router.post("/register", response_model=CurrentUserResponse, status_code=status.HTTP_201_CREATED)
def register(request: RegisterRequest, http_request: Request, db: Session = Depends(get_db)) -> CurrentUserResponse:
    existing = db.scalar(select(User).where(User.phone == request.phone))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this phone number already exists.",
        )

    email = str(request.email).strip().lower() if request.email else None
    if settings.require_farmer_email and not email:
        raise HTTPException(status_code=422, detail="Your email address is required to register.")
    if email and db.scalar(select(User.id).where(func.lower(User.email) == email)) is not None:
        raise HTTPException(status_code=409, detail="This email address is already used by another account.")
    if settings.require_privacy_consent and not request.privacy_accepted:
        raise HTTPException(status_code=422, detail="Please read the privacy notice and tick the box to agree before you register.")
    if settings.require_farmer_location and (request.latitude is None or request.longitude is None):
        raise HTTPException(
            status_code=422,
            detail="Location is required. Allow location for this website in your phone or browser settings, then try again.",
        )
    wants_identity = bool(request.nin or request.photo)
    if settings.require_farmer_identity and not (request.nin and request.photo):
        raise HTTPException(status_code=422, detail="Your NIN and a photo of your face are required to register.")
    if wants_identity:
        # Check everything before the account exists, so a bad photo never leaves a half-made account.
        if not request.nin or not request.photo:
            raise HTTPException(status_code=422, detail="Give both your NIN and your photo, or leave both out.")
        if not request.nin_consent:
            raise HTTPException(status_code=422, detail="Please tick the box to agree that we may keep your NIN and photo to check your identity.")
        validated_nin(db, request.nin)
        validated_photo(request.photo)

    user = User(
        full_name=request.full_name.strip(),
        phone=request.phone,
        password_hash=hash_password(request.password),
        role=UserRole.FARMER,
        is_active=True,
        email=email,
    )
    if request.privacy_accepted:
        user.privacy_accepted_at, user.privacy_version = datetime.now(timezone.utc), settings.privacy_version
    db.add(user)
    db.flush()
    if wants_identity:
        submit_identity(db, user, nin_raw=request.nin, consent=request.nin_consent, photo_value=request.photo, request=http_request)
    record_audit(db, action="user.register", entity_type="user", actor_id=user.id, entity_id=user.id, request=http_request)
    queue_verification(db, user)  # asks them to confirm the address; does nothing when there is none or email is off
    db.commit()
    db.refresh(user)
    return serialize_user(user)


@router.post("/login", response_model=TokenResponse)
def login(request: LoginRequest, http_request: Request, db: Session = Depends(get_db)) -> TokenResponse:
    user = db.scalar(select(User).where(User.phone == request.phone))
    password_ok = verify_password(request.password, user.password_hash if user else _DUMMY_HASH)
    if user is None or not password_ok:
        record_audit(db, action="auth.login_failed", entity_type="user", request=http_request, details={"phone": request.phone})
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid phone number or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been disabled.",
        )

    record_audit(db, action="auth.login", entity_type="user", actor_id=user.id, entity_id=user.id, request=http_request)
    db.commit()
    return TokenResponse(
        access_token=create_access_token(user.id, user.role.value),
        role=user.role,
    )


@router.post("/privacy/accept", response_model=CurrentUserResponse)
def accept_privacy(http_request: Request, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> CurrentUserResponse:
    """For farmers who signed up before the notice existed, or when the notice changes."""
    current_user.privacy_accepted_at, current_user.privacy_version = datetime.now(timezone.utc), settings.privacy_version
    record_audit(db, action="user.privacy_accepted", entity_type="user", actor_id=current_user.id, entity_id=current_user.id,
                 request=http_request, details={"version": settings.privacy_version})
    db.commit()
    db.refresh(current_user)
    return serialize_user(current_user)


@router.get("/me", response_model=CurrentUserResponse)
def me(current_user: User = Depends(get_current_user)) -> CurrentUserResponse:
    return serialize_user(current_user)


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    request: ChangePasswordRequest,
    http_request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    if not verify_password(request.current_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="The current password is incorrect.")
    if request.current_password == request.new_password:
        raise HTTPException(status_code=400, detail="Choose a new password that differs from the current one.")
    current_user.password_hash = hash_password(request.new_password)
    record_audit(db, action="auth.password_changed", entity_type="user", actor_id=current_user.id, entity_id=current_user.id, request=http_request)
    db.commit()
