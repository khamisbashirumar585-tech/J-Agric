"""Farm input requests (seed, fertiliser): farmers ask, LGA staff decide and mark as distributed.

The app only tracks requests. It does not define any subsidy scheme, price or entitlement."""
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import require_roles
from app.api.outbreaks import farmer_lga
from app.core.audit import record_audit
from app.core.database import get_db
from app.models.entities import FarmerProfile, InputRequest, LocalGovernmentArea, Notification, User, UserRole

router = APIRouter(prefix="/inputs", tags=["Input requests"])

ADMINS = (UserRole.LGA_ADMIN, UserRole.STATE_ADMIN, UserRole.SUPER_ADMIN)
OPEN_LIMIT = 5
TRANSITIONS = {"pending": {"approved", "rejected"}, "approved": {"distributed", "rejected"}}


class InputCreate(BaseModel):
    input_type: Literal["seed", "fertilizer", "other"]
    item: str = Field(min_length=2, max_length=120)
    quantity_kg: int = Field(ge=1, le=100_000)
    season: str = Field(min_length=3, max_length=40)
    reason: str | None = Field(default=None, max_length=800)


class Decision(BaseModel):
    status: Literal["approved", "rejected", "distributed"]
    note: str | None = Field(default=None, max_length=500)


def _out(r: InputRequest, names: dict, farmers: dict | None = None) -> dict:
    data = {
        "id": str(r.id), "input_type": r.input_type, "item": r.item, "quantity_kg": r.quantity_kg, "season": r.season,
        "reason": r.reason, "status": r.status, "decision_note": r.decision_note, "decided_at": r.decided_at,
        "lga_id": str(r.lga_id), "lga_name": names.get(r.lga_id, ""), "created_at": r.created_at,
    }
    if farmers is not None:
        data["farmer_name"], data["farmer_phone"] = farmers.get(r.user_id, ("", ""))
    return data


def _names(db: Session) -> dict:
    return {l.id: l.name for l in db.scalars(select(LocalGovernmentArea))}


@router.post("", status_code=status.HTTP_201_CREATED)
def request_input(payload: InputCreate, request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles(UserRole.FARMER))):
    lga_id = farmer_lga(db, user)
    if lga_id is None:
        raise HTTPException(status_code=422, detail="Complete your farmer profile so the request reaches your LGA office.")
    open_count = db.scalar(select(func.count(InputRequest.id)).where(InputRequest.user_id == user.id, InputRequest.status.in_(["pending", "approved"]))) or 0
    if open_count >= OPEN_LIMIT:
        raise HTTPException(status_code=429, detail=f"You already have {OPEN_LIMIT} requests waiting. Wait for a decision before sending more.")
    row = InputRequest(user_id=user.id, lga_id=lga_id, status="pending", **payload.model_dump())
    db.add(row)
    db.flush()
    for admin in db.scalars(select(User).where(User.role == UserRole.LGA_ADMIN, User.managed_lga_id == lga_id, User.is_active.is_(True))):
        db.add(Notification(user_id=admin.id, type="input_request", related_entity_type="input_request", related_entity_id=row.id,
                            title="New input request", message=f"{user.full_name} requested {row.quantity_kg} kg of {row.item} for {row.season}."))
    record_audit(db, action="input.requested", entity_type="input_request", actor_id=user.id, entity_id=row.id, request=request)
    db.commit()
    return _out(row, _names(db))


@router.get("/mine")
def my_requests(db: Session = Depends(get_db), user: User = Depends(require_roles(UserRole.FARMER))):
    rows = db.scalars(select(InputRequest).where(InputRequest.user_id == user.id).order_by(InputRequest.created_at.desc()).limit(100))
    names = _names(db)
    return [_out(r, names) for r in rows]


def _scoped(user: User):
    query = select(InputRequest)
    if user.role == UserRole.LGA_ADMIN:
        query = query.where(InputRequest.lga_id == user.managed_lga_id)
    return query


@router.get("")
def list_requests(status_filter: Literal["pending", "approved", "rejected", "distributed", "all"] = "pending",
                  db: Session = Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    query = _scoped(user).order_by(InputRequest.created_at).limit(300)
    if status_filter != "all":
        query = query.where(InputRequest.status == status_filter)
    rows = list(db.scalars(query))
    people = {u.id: (u.full_name, u.phone) for u in db.scalars(select(User).where(User.id.in_({r.user_id for r in rows})))} if rows else {}
    names = _names(db)
    return [_out(r, names, people) for r in rows]


@router.get("/summary")
def summary(db: Session = Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    base = _scoped(user).subquery()
    counts = dict(db.execute(select(base.c.status, func.count()).group_by(base.c.status)).all())
    kg = dict(db.execute(select(base.c.status, func.coalesce(func.sum(base.c.quantity_kg), 0)).group_by(base.c.status)).all())
    return {s: {"requests": counts.get(s, 0), "kg": int(kg.get(s, 0))} for s in ("pending", "approved", "rejected", "distributed")}


@router.patch("/{request_id}")
def decide(request_id: UUID, payload: Decision, request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    row = db.get(InputRequest, request_id)
    if row is None or (user.role == UserRole.LGA_ADMIN and row.lga_id != user.managed_lga_id):
        raise HTTPException(status_code=404, detail="Request not found.")
    if payload.status not in TRANSITIONS.get(row.status, set()):
        raise HTTPException(status_code=409, detail=f"A {row.status} request cannot be changed to {payload.status}.")
    if payload.status == "rejected" and not (payload.note or "").strip():
        raise HTTPException(status_code=422, detail="Give the farmer a short reason for the rejection.")
    row.status, row.decision_note = payload.status, (payload.note or "").strip() or row.decision_note
    row.decided_by_id, row.decided_at = user.id, datetime.now(timezone.utc)
    messages = {
        "approved": "Your request was approved. The office will tell you when and where to collect.",
        "rejected": "Your request was not approved.",
        "distributed": "Your request is marked as distributed. Tell the office if you did not receive it.",
    }
    db.add(Notification(user_id=row.user_id, type="input_update", related_entity_type="input_request", related_entity_id=row.id,
                        title=f"Input request {payload.status}", message=f"{messages[payload.status]} {row.decision_note or ''}".strip()))
    record_audit(db, action=f"input.{payload.status}", entity_type="input_request", actor_id=user.id, entity_id=row.id, request=request)
    db.commit()
    return _out(row, _names(db))
