"""Scheduled field visits and farmer feedback on the service they received."""
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.access import (ADMIN_ROLES, STATE_LEVEL, STAFF_ROLES, active_assignment, can_manage_complaint, officer_profile,
                            require_view)
from app.api.dependencies import get_current_user, require_roles
from app.core.audit import record_audit
from app.core.database import get_db
from app.models.entities import (Complaint, ComplaintAssignment, ComplaintStatus, ExtensionOfficer, FarmerProfile, FieldVisit,
                                 LocalGovernmentArea, Notification, ServiceFeedback, User, UserRole)

router = APIRouter(tags=["Visits and feedback"])


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


class VisitCreate(BaseModel):
    complaint_id: UUID
    scheduled_for: datetime
    purpose: str = Field(min_length=3, max_length=300)


class VisitUpdate(BaseModel):
    status: Literal["completed", "cancelled"]
    outcome: str | None = Field(default=None, max_length=1500)


def _visit_rows(db: Session, visits: list[FieldVisit]) -> list[dict]:
    if not visits:
        return []
    complaints = {c.id: c for c in db.scalars(select(Complaint).where(Complaint.id.in_({v.complaint_id for v in visits})))}
    officers = {o.id: u.full_name for o, u in db.execute(
        select(ExtensionOfficer, User).join(User, User.id == ExtensionOfficer.user_id).where(ExtensionOfficer.id.in_({v.officer_id for v in visits})))}
    farmers = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_({v.farmer_user_id for v in visits})))}
    return [{
        "id": str(v.id), "complaint_id": str(v.complaint_id),
        "tracking_number": complaints[v.complaint_id].tracking_number if v.complaint_id in complaints else "",
        "complaint_title": complaints[v.complaint_id].title if v.complaint_id in complaints else "",
        "farmer_name": farmers.get(v.farmer_user_id, ""), "officer_name": officers.get(v.officer_id, ""),
        "scheduled_for": v.scheduled_for, "purpose": v.purpose, "status": v.status, "outcome": v.outcome,
    } for v in visits]


def _may_manage_visit(db: Session, user: User, visit: FieldVisit) -> bool:
    if user.role in STATE_LEVEL:
        return True
    if user.role == UserRole.LGA_ADMIN:
        return user.managed_lga_id == visit.lga_id
    if user.role == UserRole.EXTENSION_OFFICER:
        officer = officer_profile(db, user)
        return officer is not None and officer.id == visit.officer_id
    return False


@router.post("/visits", status_code=status.HTTP_201_CREATED)
def schedule_visit(payload: VisitCreate, request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles(*STAFF_ROLES))):
    complaint = db.get(Complaint, payload.complaint_id)
    if complaint is None:
        raise HTTPException(status_code=404, detail="Complaint not found.")
    if not can_manage_complaint(db, user, complaint):
        raise HTTPException(status_code=403, detail="This complaint is outside your jurisdiction or not assigned to you.")
    if complaint.status in (ComplaintStatus.RESOLVED, ComplaintStatus.REJECTED):
        raise HTTPException(status_code=409, detail="This complaint is already closed.")
    assignment = active_assignment(db, complaint.id)
    if assignment is None:
        raise HTTPException(status_code=409, detail="Assign an officer to this complaint before scheduling a visit.")
    when = _aware(payload.scheduled_for)
    if when < datetime.now(timezone.utc) - timedelta(hours=1) or when > datetime.now(timezone.utc) + timedelta(days=120):
        raise HTTPException(status_code=422, detail="Choose a visit date from now to the next four months.")
    profile = db.get(FarmerProfile, complaint.farmer_profile_id)
    visit = FieldVisit(complaint_id=complaint.id, farmer_user_id=profile.user_id, officer_id=assignment.officer_id,
                       lga_id=complaint.lga_id, scheduled_for=when, purpose=payload.purpose.strip(), status="scheduled",
                       created_by_id=user.id)
    db.add(visit)
    db.flush()
    db.add(Notification(
        user_id=profile.user_id, type="visit_scheduled", related_entity_type="complaint", related_entity_id=complaint.id,
        title="A field visit is planned",
        message=f"An extension officer plans to visit about {complaint.tracking_number} on {when.strftime('%d %B %Y, %H:%M')} UTC. Purpose: {visit.purpose}",
    ))
    officer = db.get(ExtensionOfficer, assignment.officer_id)
    if officer and officer.user_id != user.id:
        db.add(Notification(
            user_id=officer.user_id, type="visit_scheduled", related_entity_type="complaint", related_entity_id=complaint.id,
            title="A visit was scheduled for you", message=f"Visit for {complaint.tracking_number} on {when.strftime('%d %B %Y, %H:%M')} UTC.",
        ))
    record_audit(db, action="visit.scheduled", entity_type="field_visit", actor_id=user.id, entity_id=visit.id, request=request)
    db.commit()
    return _visit_rows(db, [visit])[0]


@router.patch("/visits/{visit_id}")
def update_visit(visit_id: UUID, payload: VisitUpdate, request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles(*STAFF_ROLES))):
    visit = db.get(FieldVisit, visit_id)
    if visit is None or not _may_manage_visit(db, user, visit):
        raise HTTPException(status_code=404, detail="Visit not found.")
    if visit.status != "scheduled":
        raise HTTPException(status_code=409, detail="This visit is already closed.")
    if payload.status == "completed" and not (payload.outcome or "").strip():
        raise HTTPException(status_code=422, detail="Write a short note on what was found or done.")
    visit.status, visit.outcome = payload.status, (payload.outcome or "").strip() or None
    complaint = db.get(Complaint, visit.complaint_id)
    done = payload.status == "completed"
    db.add(Notification(
        user_id=visit.farmer_user_id, type="visit_update", related_entity_type="complaint", related_entity_id=visit.complaint_id,
        title="Field visit completed" if done else "Field visit cancelled",
        message=(f"The visit about {complaint.tracking_number} was completed. " + (visit.outcome or "")) if done else
                f"The planned visit about {complaint.tracking_number} was cancelled. The office will contact you to set a new date.",
    ))
    record_audit(db, action=f"visit.{payload.status}", entity_type="field_visit", actor_id=user.id, entity_id=visit.id, request=request)
    db.commit()
    return _visit_rows(db, [visit])[0]


@router.get("/visits/mine")
def my_visits(db: Session = Depends(get_db), user: User = Depends(require_roles(UserRole.FARMER))):
    visits = list(db.scalars(select(FieldVisit).where(FieldVisit.farmer_user_id == user.id).order_by(FieldVisit.scheduled_for.desc()).limit(100)))
    return _visit_rows(db, visits)


@router.get("/visits/assigned")
def assigned_visits(db: Session = Depends(get_db), user: User = Depends(require_roles(UserRole.EXTENSION_OFFICER))):
    officer = officer_profile(db, user)
    if officer is None:
        raise HTTPException(status_code=403, detail="An extension officer profile is required.")
    visits = list(db.scalars(select(FieldVisit).where(FieldVisit.officer_id == officer.id).order_by(FieldVisit.scheduled_for).limit(200)))
    return _visit_rows(db, visits)


@router.get("/visits/complaint/{complaint_id}")
def complaint_visits(complaint_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    complaint = db.get(Complaint, complaint_id)
    if complaint is None:
        raise HTTPException(status_code=404, detail="Complaint not found.")
    require_view(db, user, complaint)
    visits = list(db.scalars(select(FieldVisit).where(FieldVisit.complaint_id == complaint_id).order_by(FieldVisit.scheduled_for.desc())))
    return _visit_rows(db, visits)


@router.get("/visits")
def list_visits(status_filter: Literal["scheduled", "completed", "cancelled", "all"] = "scheduled", db: Session = Depends(get_db),
                user: User = Depends(require_roles(*ADMIN_ROLES))):
    query = select(FieldVisit).order_by(FieldVisit.scheduled_for).limit(300)
    if user.role == UserRole.LGA_ADMIN:
        query = query.where(FieldVisit.lga_id == user.managed_lga_id)
    if status_filter != "all":
        query = query.where(FieldVisit.status == status_filter)
    return _visit_rows(db, list(db.scalars(query)))


# --------------------------------------------------------------------------- feedback

class FeedbackIn(BaseModel):
    complaint_id: UUID
    rating: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=1000)


@router.post("/feedback", status_code=status.HTTP_201_CREATED)
def give_feedback(payload: FeedbackIn, request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles(UserRole.FARMER))):
    complaint = db.get(Complaint, payload.complaint_id)
    profile = db.scalar(select(FarmerProfile).where(FarmerProfile.user_id == user.id))
    if complaint is None or profile is None or complaint.farmer_profile_id != profile.id:
        raise HTTPException(status_code=404, detail="Complaint not found.")
    if complaint.status != ComplaintStatus.RESOLVED:
        raise HTTPException(status_code=409, detail="You can rate the service after the complaint is resolved.")
    if db.scalar(select(ServiceFeedback.id).where(ServiceFeedback.complaint_id == complaint.id)) is not None:
        raise HTTPException(status_code=409, detail="You already rated this complaint. Thank you.")
    last = db.scalar(select(ComplaintAssignment).where(ComplaintAssignment.complaint_id == complaint.id).order_by(ComplaintAssignment.created_at.desc()))
    row = ServiceFeedback(complaint_id=complaint.id, user_id=user.id, officer_id=last.officer_id if last else None,
                          rating=payload.rating, comment=(payload.comment or "").strip() or None)
    db.add(row)
    record_audit(db, action="feedback.given", entity_type="service_feedback", actor_id=user.id, request=request)
    db.commit()
    return {"detail": "Thank you for your feedback.", "rating": row.rating}


@router.get("/feedback/complaint/{complaint_id}")
def feedback_for(complaint_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    complaint = db.get(Complaint, complaint_id)
    if complaint is None:
        raise HTTPException(status_code=404, detail="Complaint not found.")
    require_view(db, user, complaint)
    row = db.scalar(select(ServiceFeedback).where(ServiceFeedback.complaint_id == complaint_id))
    if row is None:
        return {"given": False}
    return {"given": True, "rating": row.rating, "comment": row.comment if user.role != UserRole.EXTENSION_OFFICER else None}


@router.get("/feedback/officers")
def officer_performance(db: Session = Depends(get_db), user: User = Depends(require_roles(*ADMIN_ROLES))):
    """Workload and average rating for each officer in the admin's area."""
    query = select(ExtensionOfficer, User).join(User, User.id == ExtensionOfficer.user_id).where(User.is_active.is_(True))
    if user.role == UserRole.LGA_ADMIN:
        query = query.where(ExtensionOfficer.lga_id == user.managed_lga_id)
    lga_names = {l.id: l.name for l in db.scalars(select(LocalGovernmentArea))}
    rows = []
    for officer, person in db.execute(query.order_by(User.full_name)).all():
        open_count = db.scalar(select(func.count(ComplaintAssignment.id)).join(Complaint, Complaint.id == ComplaintAssignment.complaint_id).where(
            ComplaintAssignment.officer_id == officer.id, ComplaintAssignment.status == "active",
            Complaint.status.notin_([ComplaintStatus.RESOLVED, ComplaintStatus.REJECTED]))) or 0
        scheduled = db.scalar(select(func.count(FieldVisit.id)).where(FieldVisit.officer_id == officer.id, FieldVisit.status == "scheduled")) or 0
        completed = db.scalar(select(func.count(FieldVisit.id)).where(FieldVisit.officer_id == officer.id, FieldVisit.status == "completed")) or 0
        avg, rated = db.execute(select(func.avg(ServiceFeedback.rating), func.count(ServiceFeedback.id)).where(ServiceFeedback.officer_id == officer.id)).one()
        rows.append({
            "officer_id": str(officer.id), "full_name": person.full_name, "lga_name": lga_names.get(officer.lga_id, ""),
            "open_cases": open_count, "visits_scheduled": scheduled, "visits_completed": completed,
            "average_rating": round(float(avg), 2) if avg is not None else None, "ratings": rated,
        })
    return {"officers": rows, "note": "Ratings come from farmers after a complaint is resolved. Few ratings mean the average is not reliable."}
