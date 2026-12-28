import secrets
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, require_roles
from app.core.config import settings
from app.core.database import get_db
from app.models.entities import (
    FarmerProfile,
    LocalGovernmentArea,
    User,
    UserRole,
    Ward,
)


router = APIRouter(prefix="/farmers", tags=["farmer profiles"])


class FarmerProfileRequest(BaseModel):
    gender: str | None = Field(default=None, max_length=20)
    lga_id: UUID
    ward_id: UUID
    community: str = Field(min_length=2, max_length=150)
    farm_location: str | None = Field(default=None, max_length=255)
    farming_type: str = Field(min_length=2, max_length=100)
    farm_size: str | None = Field(default=None, max_length=50)
    primary_crops: str | None = Field(default=None, max_length=255)
    profile_photo_url: str | None = Field(default=None, max_length=500)
    # Shared from the phone's location setting. Required for new profiles (REQUIRE_FARMER_LOCATION).
    latitude: float | None = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    longitude: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)
    accuracy_m: float | None = Field(default=None, ge=0, le=1_000_000, allow_inf_nan=False)


class LocationRequest(BaseModel):
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    accuracy_m: float | None = Field(default=None, ge=0, le=1_000_000, allow_inf_nan=False)


NEEDS_LOCATION = "Location is required. Allow location for this website in your phone or browser settings, then try again."


class FarmerProfileResponse(BaseModel):
    id: str
    user_id: str
    farmer_number: str
    full_name: str
    phone: str
    gender: str | None
    lga_id: str
    ward_id: str
    lga_name: str
    ward_name: str
    community: str
    farm_location: str | None
    farming_type: str
    farm_size: str | None
    primary_crops: str | None
    profile_photo_url: str | None
    latitude: float | None = None
    longitude: float | None = None
    location_accuracy_m: float | None = None
    location_updated_at: datetime | None = None


def generate_farmer_number(db: Session) -> str:
    year = datetime.now().year
    while True:
        candidate = f"JIG-{year}-{secrets.token_hex(3).upper()}"
        if db.scalar(select(FarmerProfile.id).where(FarmerProfile.farmer_number == candidate)) is None:
            return candidate


def serialize_profile(profile: FarmerProfile, db: Session) -> FarmerProfileResponse:
    lga = db.get(LocalGovernmentArea, profile.lga_id)
    ward = db.get(Ward, profile.ward_id)
    if lga is None or ward is None:
        raise HTTPException(status_code=404, detail="The profile location could not be found.")
    return FarmerProfileResponse(
        id=str(profile.id),
        user_id=str(profile.user_id),
        farmer_number=profile.farmer_number,
        full_name=profile.user.full_name,
        phone=profile.user.phone,
        gender=profile.gender,
        lga_id=str(profile.lga_id),
        ward_id=str(profile.ward_id),
        lga_name=lga.name,
        ward_name=ward.name,
        community=profile.community,
        farm_location=profile.farm_location,
        farming_type=profile.farming_type,
        farm_size=profile.farm_size,
        primary_crops=profile.primary_crops,
        profile_photo_url=profile.profile_photo_url,
        latitude=profile.latitude,
        longitude=profile.longitude,
        location_accuracy_m=profile.location_accuracy_m,
        location_updated_at=profile.location_updated_at,
    )


def store_location(profile: FarmerProfile, latitude: float, longitude: float, accuracy_m: float | None) -> None:
    profile.latitude = round(latitude, 6)
    profile.longitude = round(longitude, 6)
    profile.location_accuracy_m = round(accuracy_m, 1) if accuracy_m is not None else None
    profile.location_updated_at = datetime.now(timezone.utc)


@router.post("/me", response_model=FarmerProfileResponse, status_code=status.HTTP_201_CREATED)
def create_profile(
    request: FarmerProfileRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.FARMER)),
) -> FarmerProfileResponse:
    existing = db.scalar(select(FarmerProfile).where(FarmerProfile.user_id == current_user.id))
    if existing is not None:
        raise HTTPException(status_code=409, detail="This account already has a farmer profile.")
    if settings.require_farmer_location and (request.latitude is None or request.longitude is None):
        raise HTTPException(status_code=422, detail=NEEDS_LOCATION)

    lga = db.get(LocalGovernmentArea, request.lga_id)
    ward = db.get(Ward, request.ward_id)
    if lga is None or not lga.is_active:
        raise HTTPException(status_code=400, detail="The selected Local Government Area is unavailable.")
    if ward is None or ward.lga_id != lga.id:
        raise HTTPException(status_code=400, detail="The selected ward does not belong to the chosen LGA.")

    profile = FarmerProfile(
        user_id=current_user.id,
        farmer_number=generate_farmer_number(db),
        lga_id=lga.id,
        ward_id=ward.id,
        community=request.community.strip(),
        gender=request.gender,
        farm_location=request.farm_location,
        farming_type=request.farming_type.strip(),
        farm_size=request.farm_size,
        primary_crops=request.primary_crops,
        profile_photo_url=request.profile_photo_url,
    )
    if request.latitude is not None and request.longitude is not None:
        store_location(profile, request.latitude, request.longitude, request.accuracy_m)
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return serialize_profile(profile, db)


@router.get("/me", response_model=FarmerProfileResponse)
def get_profile(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.FARMER)),
) -> FarmerProfileResponse:
    profile = db.scalar(select(FarmerProfile).where(FarmerProfile.user_id == current_user.id))
    if profile is None:
        raise HTTPException(status_code=404, detail="Farmer profile not found.")
    return serialize_profile(profile, db)


@router.put("/me", response_model=FarmerProfileResponse)
def update_profile(
    request: FarmerProfileRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.FARMER)),
) -> FarmerProfileResponse:
    profile = db.scalar(select(FarmerProfile).where(FarmerProfile.user_id == current_user.id))
    if profile is None:
        raise HTTPException(status_code=404, detail="Farmer profile not found.")

    lga = db.get(LocalGovernmentArea, request.lga_id)
    ward = db.get(Ward, request.ward_id)
    if lga is None or not lga.is_active:
        raise HTTPException(status_code=400, detail="The selected Local Government Area is unavailable.")
    if ward is None or ward.lga_id != lga.id:
        raise HTTPException(status_code=400, detail="The selected ward does not belong to the chosen LGA.")

    profile.lga_id = lga.id
    profile.ward_id = ward.id
    profile.community = request.community.strip()
    profile.gender = request.gender
    profile.farm_location = request.farm_location
    profile.farming_type = request.farming_type.strip()
    profile.farm_size = request.farm_size
    profile.primary_crops = request.primary_crops
    profile.profile_photo_url = request.profile_photo_url
    if request.latitude is not None and request.longitude is not None:
        store_location(profile, request.latitude, request.longitude, request.accuracy_m)
    db.commit()
    db.refresh(profile)
    return serialize_profile(profile, db)


@router.put("/me/location", response_model=FarmerProfileResponse)
def update_location(
    request: LocationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.FARMER)),
) -> FarmerProfileResponse:
    """The app sends the phone's current location while a farmer is using it. Only the latest one is kept."""
    profile = db.scalar(select(FarmerProfile).where(FarmerProfile.user_id == current_user.id))
    if profile is None:
        raise HTTPException(status_code=404, detail="Farmer profile not found.")
    store_location(profile, request.latitude, request.longitude, request.accuracy_m)
    db.commit()
    db.refresh(profile)
    return serialize_profile(profile, db)
