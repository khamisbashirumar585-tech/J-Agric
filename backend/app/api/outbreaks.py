"""Outbreak early warning: when several different farmers in one LGA report the same crop problem, staff are alerted."""
import re
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.access import ADMIN_ROLES, STATE_LEVEL, STAFF_ROLES, officer_profile
from app.api.dependencies import get_current_user, require_roles
from app.core.audit import record_audit
from app.core.config import settings
from app.core.database import get_db
from app.models.entities import CropCase, FarmerProfile, LocalGovernmentArea, Notification, OutbreakAlert, User, UserRole

router = APIRouter(prefix="/outbreaks", tags=["Outbreak early warning"])

NOT_A_DIAGNOSIS = "An alert means several farmers reported the same problem. It is a reason to inspect, not a confirmed outbreak."


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def cause_key(name: str) -> str:
    """Group variants of the same name: text before any bracket, lower-case letters and digits only."""
    head = re.split(r"[(\[:\-–—]", name, maxsplit=1)[0]
    return re.sub(r"[^a-z0-9]+", " ", head.lower()).strip()[:120]


def coarse(lat: float | None, lng: float | None, places: int) -> tuple[float | None, float | None]:
    """Round a position (2 places is about 1 km) so a map shows an area, never one farm."""
    if lat is None or lng is None:
        return None, None
    return round(lat, places), round(lng, places)


def _staff_lga_scope(db: Session, user: User) -> UUID | None:
    """The single LGA this staff member covers, or None for state level (all LGAs). Raises if they have none."""
    if user.role in STATE_LEVEL:
        return None
    lga_id = user.managed_lga_id if user.role == UserRole.LGA_ADMIN else (officer_profile(db, user).lga_id if officer_profile(db, user) else None)
    if lga_id is None:
        raise HTTPException(status_code=403, detail="Your account is not linked to an LGA yet.")
    return lga_id


def farmer_lga(db: Session, user: User) -> UUID | None:
    profile = db.scalar(select(FarmerProfile).where(FarmerProfile.user_id == user.id))
    return profile.lga_id if profile else None


def _staff_to_notify(db: Session, lga_id: UUID) -> list[User]:
    return list(db.scalars(select(User).where(
        User.is_active.is_(True),
        ((User.role == UserRole.LGA_ADMIN) & (User.managed_lga_id == lga_id)) | User.role.in_(list(STATE_LEVEL)),
    )))


def record_case(db: Session, user: User, crop_text: str, cause_name: str, source: str) -> OutbreakAlert | None:
    """Store a reported problem and raise or update an alert if enough different farmers report it. Caller commits."""
    profile = db.scalar(select(FarmerProfile).where(FarmerProfile.user_id == user.id))
    lga_id = profile.lga_id if profile else None
    key = cause_key(cause_name)
    if lga_id is None or not key:
        return None
    now = datetime.now(timezone.utc)
    lat, lng = coarse(profile.latitude, profile.longitude, 2)
    # created_at is set here (not by the database) so it compares exactly with resolved_at, even on SQLite's 1-second clock
    db.add(CropCase(user_id=user.id, lga_id=lga_id, crop_text=(crop_text or "not stated")[:100], cause_key=key,
                    cause_name=cause_name.strip()[:200], source=source, created_at=now,
                    latitude=lat, longitude=lng))
    db.flush()

    since = now - timedelta(days=settings.outbreak_window_days)
    alert = db.scalar(select(OutbreakAlert).where(OutbreakAlert.lga_id == lga_id, OutbreakAlert.cause_key == key)
                      .order_by(OutbreakAlert.created_at.desc()))
    if alert is not None and alert.status == "resolved" and alert.resolved_at is not None:
        since = max(since, _aware(alert.resolved_at))  # only reports made after it was resolved can reopen it
    farmers = db.scalar(select(func.count(func.distinct(CropCase.user_id))).where(
        CropCase.lga_id == lga_id, CropCase.cause_key == key, CropCase.created_at >= since)) or 0
    if farmers < settings.outbreak_min_farmers:
        return None

    lga = db.get(LocalGovernmentArea, lga_id)
    if alert is not None and alert.status == "open":
        alert.farmers, alert.last_seen = farmers, now
        return alert
    reopened = alert is not None
    if alert is None:
        alert = OutbreakAlert(lga_id=lga_id, cause_key=key, cause_name=cause_name.strip()[:200], crop_text=crop_text[:100] or None,
                              farmers=farmers, status="open", first_seen=now, last_seen=now)
        db.add(alert)
    else:
        alert.status, alert.farmers, alert.last_seen, alert.resolved_at = "open", farmers, now, None
    db.flush()
    for staff in _staff_to_notify(db, lga_id):
        db.add(Notification(
            user_id=staff.id, type="outbreak_alert", related_entity_type="outbreak_alert", related_entity_id=alert.id,
            title="Possible crop problem spreading" if not reopened else "Crop problem reported again",
            message=f"{farmers} farmers in {lga.name if lga else 'an LGA'} reported \"{alert.cause_name}\" in the last "
                    f"{settings.outbreak_window_days} days. Please inspect. {NOT_A_DIAGNOSIS}",
        ))
    return alert


class ReportIn(BaseModel):
    crop_text: str = Field(default="", max_length=100)
    cause_name: str = Field(min_length=3, max_length=200)


@router.post("/report")
def report_problem(payload: ReportIn, request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles(UserRole.FARMER))):
    if farmer_lga(db, user) is None:
        raise HTTPException(status_code=422, detail="Complete your farmer profile so we know your LGA.")
    key = cause_key(payload.cause_name)
    if not key:
        raise HTTPException(status_code=422, detail="Please describe the problem in words.")
    duplicate = db.scalar(select(CropCase.id).where(
        CropCase.user_id == user.id, CropCase.cause_key == key,
        CropCase.created_at >= datetime.now(timezone.utc) - timedelta(hours=24)))
    if duplicate is not None:
        raise HTTPException(status_code=409, detail="You already shared this problem today. Thank you.")
    alert = record_case(db, user, payload.crop_text, payload.cause_name, "farmer_report")
    record_audit(db, action="outbreak.report", entity_type="crop_case", actor_id=user.id, request=request,
                 details={"cause": key})
    db.commit()
    return {"detail": "Thank you. Your report was shared with the agricultural office in your LGA.", "alert_raised": alert is not None}


def _alert_out(a: OutbreakAlert, lga_names: dict) -> dict:
    return {
        "id": str(a.id), "lga_id": str(a.lga_id), "lga_name": lga_names.get(a.lga_id, ""), "cause_name": a.cause_name,
        "crop_text": a.crop_text, "farmers": a.farmers, "status": a.status, "first_seen": a.first_seen,
        "last_seen": a.last_seen, "resolved_at": a.resolved_at, "note": a.note,
    }


@router.get("")
def list_alerts(status_filter: Literal["open", "resolved", "all"] = "open", db: Session = Depends(get_db),
                user: User = Depends(require_roles(*STAFF_ROLES))):
    query = select(OutbreakAlert).order_by(OutbreakAlert.last_seen.desc())
    if user.role not in STATE_LEVEL:
        lga_id = user.managed_lga_id if user.role == UserRole.LGA_ADMIN else (officer_profile(db, user).lga_id if officer_profile(db, user) else None)
        if lga_id is None:
            return {"alerts": [], "note": NOT_A_DIAGNOSIS}
        query = query.where(OutbreakAlert.lga_id == lga_id)
    if status_filter != "all":
        query = query.where(OutbreakAlert.status == status_filter)
    names = {l.id: l.name for l in db.scalars(select(LocalGovernmentArea))}
    return {"alerts": [_alert_out(a, names) for a in db.scalars(query.limit(200))], "note": NOT_A_DIAGNOSIS,
            "threshold": settings.outbreak_min_farmers, "window_days": settings.outbreak_window_days}


@router.get("/map")
def field_map(lga_id: UUID | None = None, db: Session = Depends(get_db), user: User = Depends(require_roles(*STAFF_ROLES))):
    """Points for the staff field map. Nothing here names a farmer: reports sit at about 1 km, and farmers are only
    counted in 5 km squares."""
    own = _staff_lga_scope(db, user)
    scope = own or lga_id  # state level may narrow to one LGA; everyone else is fixed to their own
    since = datetime.now(timezone.utc) - timedelta(days=settings.outbreak_window_days)
    names = {l.id: l.name for l in db.scalars(select(LocalGovernmentArea))}

    cases = select(CropCase).where(CropCase.created_at >= since, CropCase.latitude.is_not(None)).order_by(CropCase.created_at.desc()).limit(500)
    alerts = select(OutbreakAlert).where(OutbreakAlert.status == "open")
    farmers = select(FarmerProfile.latitude, FarmerProfile.longitude).where(FarmerProfile.latitude.is_not(None), FarmerProfile.longitude.is_not(None))
    if scope is not None:
        cases, alerts, farmers = (q.where(c == scope) for q, c in ((cases, CropCase.lga_id), (alerts, OutbreakAlert.lga_id), (farmers, FarmerProfile.lga_id)))

    open_keys = {(a.lga_id, a.cause_key): a for a in db.scalars(alerts)}
    reports = [{
        "lat": c.latitude, "lng": c.longitude, "cause_name": c.cause_name, "crop_text": c.crop_text, "lga_name": names.get(c.lga_id, ""),
        "reported_at": c.created_at, "in_open_alert": (c.lga_id, c.cause_key) in open_keys,
    } for c in db.scalars(cases)]

    squares: dict[tuple[float, float], int] = {}
    for lat, lng in db.execute(farmers.limit(20000)):
        cell = (round(round(lat / 0.05) * 0.05, 2), round(round(lng / 0.05) * 0.05, 2))
        squares[cell] = squares.get(cell, 0) + 1
    return {
        "reports": reports,
        "farmer_squares": [{"lat": k[0], "lng": k[1], "farmers": v} for k, v in squares.items()],
        "open_alerts": [{"lga_name": names.get(a.lga_id, ""), "cause_name": a.cause_name, "farmers": a.farmers} for a in open_keys.values()],
        "window_days": settings.outbreak_window_days,
        "note": "Report points are rounded to about 1 km and farmer squares are about 5 km wide. No names or phone numbers are shown here. " + NOT_A_DIAGNOSIS,
    }


@router.get("/nearby")
def nearby(db: Session = Depends(get_db), user: User = Depends(require_roles(UserRole.FARMER))):
    """Open alerts in the farmer's own LGA, without counts or any farmer's identity."""
    lga_id = farmer_lga(db, user)
    if lga_id is None:
        return {"alerts": []}
    alerts = db.scalars(select(OutbreakAlert).where(OutbreakAlert.lga_id == lga_id, OutbreakAlert.status == "open")
                        .order_by(OutbreakAlert.last_seen.desc()).limit(10))
    return {"alerts": [{"id": str(a.id), "cause_name": a.cause_name, "crop_text": a.crop_text, "last_seen": a.last_seen} for a in alerts],
            "advice": "Check your own fields and show a suspected problem to an extension officer early."}


class StatusIn(BaseModel):
    status: Literal["open", "resolved"]
    note: str | None = Field(default=None, max_length=500)


@router.post("/{alert_id}/status")
def set_status(alert_id: UUID, payload: StatusIn, request: Request, db: Session = Depends(get_db),
               user: User = Depends(require_roles(*ADMIN_ROLES))):
    alert = db.get(OutbreakAlert, alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="Alert not found.")
    if user.role == UserRole.LGA_ADMIN and user.managed_lga_id != alert.lga_id:
        raise HTTPException(status_code=403, detail="This alert is outside your LGA.")
    alert.status = payload.status
    alert.resolved_at = datetime.now(timezone.utc) if payload.status == "resolved" else None
    if payload.note:
        alert.note = payload.note
    record_audit(db, action=f"outbreak.{payload.status}", entity_type="outbreak_alert", actor_id=user.id, entity_id=alert.id, request=request)
    db.commit()
    names = {l.id: l.name for l in db.scalars(select(LocalGovernmentArea))}
    return _alert_out(alert, names)
