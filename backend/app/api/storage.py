"""Storage monitoring: a farmer's stores, temperature/humidity readings, alerts and sensor ingest."""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.ai import AIUnavailableError, get_ai_provider, parse_json_object
from app.core.ai_quota import use_ai_tool
from app.core.audit import record_audit
from app.core.crops import CROPS, STATUS_ORDER, CropProfile, evaluate_reading, profile_dict
from app.core.database import get_db
from app.models.entities import Notification, StorageReading, StorageUnit, User

router = APIRouter(prefix="/storage", tags=["Storage monitoring"])

ALERT_REPEAT_HOURS = 12
MAX_UNITS_PER_USER = 25


class UnitCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    crop_key: str
    quantity_kg: int = Field(ge=1, le=1_000_000)
    storage_type: str | None = Field(default=None, max_length=60)
    notes: str | None = Field(default=None, max_length=1000)


class ReadingCreate(BaseModel):
    temperature_c: float | None = Field(default=None, ge=-20, le=80)
    humidity_pct: float | None = Field(default=None, ge=0, le=100)
    grain_moisture_pct: float | None = Field(default=None, ge=0, le=60)

    @model_validator(mode="after")
    def need_a_value(self):
        if self.temperature_c is None and self.humidity_pct is None and self.grain_moisture_pct is None:
            raise ValueError("Enter at least one value: temperature, humidity or crop moisture.")
        return self


class ReadingOut(BaseModel):
    id: str
    temperature_c: float | None
    humidity_pct: float | None
    grain_moisture_pct: float | None
    source: str
    status: str
    created_at: datetime


class UnitOut(BaseModel):
    id: str
    name: str
    crop_key: str
    crop_name: str
    quantity_kg: int
    storage_type: str | None
    notes: str | None
    status: str
    messages: list[str]
    last_reading: ReadingOut | None
    last_reading_at: datetime | None
    has_sensor: bool
    created_at: datetime


class UnitDetail(UnitOut):
    crop: dict
    readings: list[ReadingOut]


def _reading_out(r: StorageReading) -> ReadingOut:
    return ReadingOut(
        id=str(r.id), temperature_c=r.temperature_c, humidity_pct=r.humidity_pct,
        grain_moisture_pct=r.grain_moisture_pct, source=r.source, status=r.status, created_at=r.created_at,
    )


def _latest(db: Session, unit: StorageUnit) -> StorageReading | None:
    return db.scalars(
        select(StorageReading).where(StorageReading.unit_id == unit.id).order_by(StorageReading.created_at.desc()).limit(1)
    ).first()


def _crop(unit: StorageUnit) -> CropProfile:
    crop = CROPS.get(unit.crop_key)
    if crop is None:  # a crop removed from the list after the unit was created
        raise HTTPException(status_code=409, detail="This store uses a crop that is no longer in the list.")
    return crop


def _unit_out(db: Session, unit: StorageUnit) -> UnitOut:
    crop = _crop(unit)
    last = _latest(db, unit)
    if last is not None:
        status_value, messages = evaluate_reading(crop, last.temperature_c, last.humidity_pct, last.grain_moisture_pct)
    else:
        status_value, messages = "unknown", ["No readings yet. Add a reading or connect a sensor."]
    return UnitOut(
        id=str(unit.id), name=unit.name, crop_key=unit.crop_key, crop_name=crop.name, quantity_kg=unit.quantity_kg,
        storage_type=unit.storage_type, notes=unit.notes, status=status_value, messages=messages,
        last_reading=_reading_out(last) if last else None, last_reading_at=unit.last_reading_at,
        has_sensor=unit.device_key_hash is not None, created_at=unit.created_at,
    )


def _owned_unit(db: Session, user: User, unit_id: UUID) -> StorageUnit:
    unit = db.get(StorageUnit, unit_id)
    if unit is None or unit.user_id != user.id or not unit.is_active:
        raise HTTPException(status_code=404, detail="Storage unit not found.")
    return unit


def add_reading(db: Session, unit: StorageUnit, values: ReadingCreate, source: str) -> tuple[StorageReading, str, list[str]]:
    crop = _crop(unit)
    status_value, messages = evaluate_reading(crop, values.temperature_c, values.humidity_pct, values.grain_moisture_pct)
    now = datetime.now(timezone.utc)
    reading = StorageReading(
        unit_id=unit.id, temperature_c=values.temperature_c, humidity_pct=values.humidity_pct,
        grain_moisture_pct=values.grain_moisture_pct, source=source, status=status_value, created_at=now,
    )
    db.add(reading)

    previous = unit.last_status
    unit.last_status = status_value
    unit.last_reading_at = now

    if status_value in ("warning", "danger"):
        last_alert = db.scalars(
            select(Notification)
            .where(Notification.type == "storage_alert", Notification.related_entity_id == unit.id)
            .order_by(Notification.created_at.desc())
            .limit(1)
        ).first()
        worsened = STATUS_ORDER[status_value] > STATUS_ORDER.get(previous, 0)
        alert_time = last_alert.created_at if last_alert else None
        if alert_time is not None and alert_time.tzinfo is None:  # SQLite returns naive times
            alert_time = alert_time.replace(tzinfo=timezone.utc)
        stale = alert_time is None or alert_time < now - timedelta(hours=ALERT_REPEAT_HOURS)
        if worsened or stale:
            level = "DANGER" if status_value == "danger" else "Warning"
            db.add(Notification(
                user_id=unit.user_id,
                title=f"Storage {level}: {unit.name}",
                message=" ".join(messages)[:900],
                type="storage_alert",
                related_entity_type="storage_unit",
                related_entity_id=unit.id,
            ))
    return reading, status_value, messages


@router.get("/crops")
def list_crops():
    """Public: the crops the app has storage ranges for."""
    return [profile_dict(crop) for crop in CROPS.values()]


@router.get("/units", response_model=list[UnitOut])
def list_units(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    units = db.scalars(
        select(StorageUnit).where(StorageUnit.user_id == user.id, StorageUnit.is_active.is_(True)).order_by(StorageUnit.created_at.desc())
    ).all()
    return [_unit_out(db, unit) for unit in units]


@router.post("/units", response_model=UnitOut, status_code=status.HTTP_201_CREATED)
def create_unit(
    payload: UnitCreate, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    if payload.crop_key not in CROPS:
        raise HTTPException(status_code=422, detail="Please choose a crop from the list.")
    count = len(db.scalars(select(StorageUnit.id).where(StorageUnit.user_id == user.id, StorageUnit.is_active.is_(True))).all())
    if count >= MAX_UNITS_PER_USER:
        raise HTTPException(status_code=409, detail="You have reached the limit of storage units.")
    unit = StorageUnit(
        user_id=user.id, name=payload.name.strip(), crop_key=payload.crop_key, quantity_kg=payload.quantity_kg,
        storage_type=(payload.storage_type or None), notes=(payload.notes or None), last_status="unknown",
    )
    db.add(unit)
    db.flush()
    record_audit(db, action="storage.unit_created", entity_type="storage_unit", actor_id=user.id, entity_id=unit.id, request=request)
    db.commit()
    db.refresh(unit)
    return _unit_out(db, unit)


@router.get("/units/{unit_id}", response_model=UnitDetail)
def get_unit(
    unit_id: UUID, limit: int = Query(default=60, ge=1, le=500),
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    unit = _owned_unit(db, user, unit_id)
    readings = db.scalars(
        select(StorageReading).where(StorageReading.unit_id == unit.id).order_by(StorageReading.created_at.desc()).limit(limit)
    ).all()
    base = _unit_out(db, unit)
    return UnitDetail(**base.model_dump(), crop=profile_dict(_crop(unit)), readings=[_reading_out(r) for r in readings])


@router.delete("/units/{unit_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_unit(unit_id: UUID, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    unit = _owned_unit(db, user, unit_id)
    unit.is_active = False
    unit.device_key_hash = None  # a removed store's sensor key stops working
    record_audit(db, action="storage.unit_removed", entity_type="storage_unit", actor_id=user.id, entity_id=unit.id, request=request)
    db.commit()


@router.post("/units/{unit_id}/readings", response_model=UnitOut, status_code=status.HTTP_201_CREATED)
def add_manual_reading(
    unit_id: UUID, payload: ReadingCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    unit = _owned_unit(db, user, unit_id)
    add_reading(db, unit, payload, "manual")
    db.commit()
    db.refresh(unit)
    return _unit_out(db, unit)


class DeviceKeyOut(BaseModel):
    device_key: str
    ingest_path: str = "/storage/ingest"
    header: str = "X-Device-Key"
    note: str = "Copy this key now. It is shown only once. Creating a new key stops the old one working."


@router.post("/units/{unit_id}/device-key", response_model=DeviceKeyOut)
def create_device_key(unit_id: UUID, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    unit = _owned_unit(db, user, unit_id)
    key = "jsk_" + secrets.token_urlsafe(24)
    unit.device_key_hash = hashlib.sha256(key.encode()).hexdigest()
    record_audit(db, action="storage.device_key_created", entity_type="storage_unit", actor_id=user.id, entity_id=unit.id, request=request)
    db.commit()
    return DeviceKeyOut(device_key=key)


@router.post("/ingest", status_code=status.HTTP_201_CREATED)
def ingest(payload: ReadingCreate, x_device_key: str | None = Header(default=None), db: Session = Depends(get_db)):
    """Used by a temperature/humidity sensor (ESP32, Raspberry Pi, GSM logger...). No user sign-in: the key identifies the store."""
    if not x_device_key:
        raise HTTPException(status_code=401, detail="Missing device key.")
    digest = hashlib.sha256(x_device_key.encode()).hexdigest()
    unit = db.scalars(select(StorageUnit).where(StorageUnit.device_key_hash == digest, StorageUnit.is_active.is_(True))).first()
    if unit is None:
        raise HTTPException(status_code=401, detail="Invalid device key.")
    _, status_value, messages = add_reading(db, unit, payload, "sensor")
    db.commit()
    return {"status": status_value, "messages": messages}


class AdviceOut(BaseModel):
    assessment: str
    actions: list[str]
    demo_mode: bool
    provider: str
    disclaimer: str = "General guidance from an AI tool. Confirm with an agricultural extension officer."


@router.post("/units/{unit_id}/advice", response_model=AdviceOut)
def advice(
    unit_id: UUID, request: Request, language: Literal["en", "ha"] = "en",
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    unit = _owned_unit(db, user, unit_id)
    crop = _crop(unit)
    last = _latest(db, unit)
    if last is None:
        raise HTTPException(status_code=409, detail="Add at least one reading first so the advice can use real conditions.")
    status_value, messages = evaluate_reading(crop, last.temperature_c, last.humidity_pct, last.grain_moisture_pct)
    use_ai_tool(db, user, "ai.storage_advice", request, {"unit": str(unit.id)})
    provider = get_ai_provider()

    from app.core.ai import AGRICULTURAL_SYSTEM_PROMPT  # local import keeps the module header short

    system = (
        f"{AGRICULTURAL_SYSTEM_PROMPT}\n\nYou are a storage adviser. Return ONLY a JSON object: "
        '{"assessment": "2-3 plain sentences on the store\'s condition", "actions": ["up to 6 short, practical steps, most urgent first"]}. '
        "Never give chemical doses; fumigation or pesticides only by trained, licensed operators. "
        f"Write in {'Hausa' if language == 'ha' else 'English'}."
    )
    prompt = (
        f"Crop: {crop.name}; quantity {unit.quantity_kg} kg; store type: {unit.storage_type or 'not stated'}.\n"
        f"Safe range: temperature {crop.temp_min if crop.temp_min is not None else 'any low'}–{crop.temp_max} °C, "
        f"humidity {crop.rh_min if crop.rh_min is not None else 'any low'}–{crop.rh_max}%, "
        f"crop moisture max {crop.max_moisture if crop.max_moisture is not None else 'n/a'}%.\n"
        f"Latest reading: temperature {last.temperature_c}, humidity {last.humidity_pct}, crop moisture {last.grain_moisture_pct}. "
        f"App status: {status_value}. Known risks: {'; '.join(crop.risks)}."
    )
    try:
        raw = provider.generate(system, prompt, None, max_tokens=900)
    except AIUnavailableError as error:
        db.rollback()
        raise HTTPException(status_code=503, detail=str(error))
    if raw is None:
        db.commit()
        return AdviceOut(
            assessment=("Built-in demo assessment: " + " ".join(messages)),
            actions=list(crop.tips)[:4],
            demo_mode=True,
            provider="stub",
        )
    try:
        data = parse_json_object(raw)
    except AIUnavailableError as error:
        db.commit()
        raise HTTPException(status_code=503, detail=str(error))
    db.commit()
    actions = [str(a).strip()[:300] for a in (data.get("actions") or []) if str(a).strip()][:6]
    return AdviceOut(
        assessment=str(data.get("assessment", "")).strip()[:900] or " ".join(messages),
        actions=actions, demo_mode=False, provider=provider.name,
    )
