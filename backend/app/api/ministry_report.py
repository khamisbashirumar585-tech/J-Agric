"""Ministry report: one set of numbers for a period, by Local Government Area.

Only totals are returned: no names, phone numbers, NINs or complaint text. An LGA admin gets their own area;
state-level staff get all of Jigawa, or one LGA if they choose. The same tables feed the on-screen report,
the printout and the CSV, so the three never disagree.
"""
import csv
import io
import uuid
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.administration import authorized_lga, day_end, day_start
from app.api.dependencies import require_roles
from app.api.reports import ADMIN_ONLY, csv_safe
from app.core.audit import record_audit
from app.core.database import get_db
from app.models.entities import (
    AgriculturalProgramme,
    Complaint,
    ComplaintStatus,
    ComplaintUpdate,
    CropCase,
    ExtensionOfficer,
    FarmerIdentity,
    FarmerProfile,
    FieldVisit,
    InputRequest,
    LocalGovernmentArea,
    OutbreakAlert,
    ProgrammeApplication,
    ProgrammeStatus,
    ServiceFeedback,
    User,
)

router = APIRouter(prefix="/reports", tags=["reports"])

STALE_DAYS = 30
FEMALE = {"female", "woman", "f"}


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _pct(part: int, whole: int) -> float:
    return round(part / whole * 100, 1) if whole else 0.0


def _between(column, date_from: date | None, date_to: date | None) -> list:
    out = []
    if date_from:
        out.append(column >= day_start(date_from))
    if date_to:
        out.append(column <= day_end(date_to))
    return out


def build_report(db: Session, user: User, date_from: date | None, date_to: date | None, lga_id) -> dict:
    scope = authorized_lga(db, user)
    if scope:
        lga_id = scope
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail="The start date is after the end date.")

    lgas = db.execute(
        select(LocalGovernmentArea.id, LocalGovernmentArea.name).where(LocalGovernmentArea.is_active.is_(True)).order_by(LocalGovernmentArea.name)
    ).all()
    if lga_id and lga_id not in {row.id for row in lgas}:
        raise HTTPException(status_code=404, detail="That local government area was not found.")
    shown = [row for row in lgas if not lga_id or row.id == lga_id]
    names = {row.id: row.name for row in shown}
    now = datetime.now(timezone.utc)

    # Farmers and staff
    farmers = db.execute(
        select(FarmerProfile.id, FarmerProfile.user_id, FarmerProfile.lga_id, FarmerProfile.gender, FarmerProfile.farming_type,
               FarmerProfile.primary_crops, FarmerProfile.created_at)
        .where(*([FarmerProfile.lga_id == lga_id] if lga_id else []))
    ).all()
    verified_users = set(db.scalars(select(FarmerIdentity.user_id).where(FarmerIdentity.status == "verified")).all())
    officers = Counter(db.scalars(select(ExtensionOfficer.lga_id).where(*([ExtensionOfficer.lga_id == lga_id] if lga_id else []))).all())

    def in_period(moment: datetime) -> bool:
        moment = _aware(moment)
        return (not date_from or moment >= day_start(date_from)) and (not date_to or moment <= day_end(date_to))

    per_lga = defaultdict(lambda: {"farmers": 0, "new": 0, "verified": 0, "women": 0})
    crops: Counter = Counter()
    farming: Counter = Counter()
    for f in farmers:
        row = per_lga[f.lga_id]
        row["farmers"] += 1
        row["new"] += in_period(f.created_at)
        row["verified"] += f.user_id in verified_users
        row["women"] += (f.gender or "").strip().lower() in FEMALE
        farming[(f.farming_type or "Not stated").strip().title()] += 1
        for crop in (f.primary_crops or "").replace(";", ",").split(","):
            if crop.strip():
                crops[crop.strip().lower().title()] += 1

    # Complaints
    complaints = db.execute(
        select(Complaint.id, Complaint.status, Complaint.category, Complaint.lga_id, Complaint.created_at)
        .where(*([Complaint.lga_id == lga_id] if lga_id else []), *_between(Complaint.created_at, date_from, date_to))
    ).all()
    resolved_rows = [c for c in complaints if c.status == ComplaintStatus.RESOLVED]
    resolved_at = {}
    if resolved_rows:
        resolved_at = dict(db.execute(
            select(ComplaintUpdate.complaint_id, func.min(ComplaintUpdate.created_at))
            .where(ComplaintUpdate.status == ComplaintStatus.RESOLVED, ComplaintUpdate.complaint_id.in_([c.id for c in resolved_rows]))
            .group_by(ComplaintUpdate.complaint_id)
        ).all())
    days = [max(0.0, (_aware(resolved_at[c.id]) - _aware(c.created_at)).total_seconds() / 86400) for c in resolved_rows if c.id in resolved_at]
    closed = {ComplaintStatus.RESOLVED, ComplaintStatus.REJECTED}
    stale_cut = now - timedelta(days=STALE_DAYS)
    c_lga = defaultdict(lambda: {"submitted": 0, "resolved": 0, "open": 0, "stale": 0})
    c_cat = defaultdict(lambda: {"submitted": 0, "resolved": 0})
    c_status: Counter = Counter()
    for c in complaints:
        cell = c_lga[c.lga_id]
        cell["submitted"] += 1
        cell["resolved"] += c.status == ComplaintStatus.RESOLVED
        if c.status not in closed:
            cell["open"] += 1
            cell["stale"] += _aware(c.created_at) < stale_cut
        c_cat[c.category]["submitted"] += 1
        c_cat[c.category]["resolved"] += c.status == ComplaintStatus.RESOLVED
        c_status[c.status.value] += 1

    # Programmes (set by the state; applications are counted by the farmer's own LGA)
    apps = Counter(db.scalars(
        select(ProgrammeApplication.programme_id)
        .join(FarmerProfile, FarmerProfile.id == ProgrammeApplication.farmer_profile_id)
        .where(*([FarmerProfile.lga_id == lga_id] if lga_id else []), *_between(ProgrammeApplication.created_at, date_from, date_to))
    ).all())
    programmes = db.execute(
        select(AgriculturalProgramme.id, AgriculturalProgramme.title, AgriculturalProgramme.status, AgriculturalProgramme.closing_date)
        .where(AgriculturalProgramme.status != ProgrammeStatus.DRAFT).order_by(AgriculturalProgramme.title)
    ).all()

    # Inputs
    inputs = db.execute(
        select(InputRequest.item, InputRequest.status, InputRequest.quantity_kg)
        .where(*([InputRequest.lga_id == lga_id] if lga_id else []), *_between(InputRequest.created_at, date_from, date_to))
    ).all()
    by_item = defaultdict(lambda: {"requests": 0, "pending": 0, "approved": 0, "distributed": 0, "kg": 0})
    for item, status, kg in inputs:
        cell = by_item[item.strip().title()]
        cell["requests"] += 1
        if status in cell:
            cell[status] += 1
        if status in ("approved", "distributed"):
            cell["kg"] += int(kg or 0)

    # Visits and feedback
    visits = Counter(db.scalars(
        select(FieldVisit.status).where(*([FieldVisit.lga_id == lga_id] if lga_id else []), *_between(FieldVisit.scheduled_for, date_from, date_to))
    ).all())
    ratings = db.execute(
        select(func.count(ServiceFeedback.id), func.avg(ServiceFeedback.rating))
        .join(Complaint, Complaint.id == ServiceFeedback.complaint_id)
        .where(*([Complaint.lga_id == lga_id] if lga_id else []), *_between(ServiceFeedback.created_at, date_from, date_to))
    ).one()

    # Crop problems
    cases = db.execute(
        select(CropCase.cause_name, CropCase.lga_id)
        .where(*([CropCase.lga_id == lga_id] if lga_id else []), *_between(CropCase.created_at, date_from, date_to))
    ).all()
    cause_reports: Counter = Counter(name for name, _ in cases)
    cause_lgas = defaultdict(set)
    for name, lid in cases:
        cause_lgas[name].add(lid)
    alerts = db.scalar(select(func.count(OutbreakAlert.id)).where(
        *([OutbreakAlert.lga_id == lga_id] if lga_id else []), *_between(OutbreakAlert.first_seen, date_from, date_to))) or 0

    total_farmers = len(farmers)
    verified = sum(1 for f in farmers if f.user_id in verified_users)
    published = sum(1 for p in programmes if p.status == ProgrammeStatus.PUBLISHED)
    rating_n, rating_avg = ratings[0] or 0, ratings[1]

    def lga_rows(fn):
        return [[row.name, *fn(row.id)] for row in shown]

    sections = [
        {"key": "farmers", "title": "Farmers by local government area",
         "columns": ["LGA", "Registered farmers", "New in this period", "ID verified", "Women", "Extension officers", "Farmers per officer"],
         "rows": lga_rows(lambda i: [per_lga[i]["farmers"], per_lga[i]["new"], per_lga[i]["verified"], per_lga[i]["women"], officers.get(i, 0),
                                    round(per_lga[i]["farmers"] / officers[i], 1) if officers.get(i) else "No officer"])},
        {"key": "complaints_lga", "title": "Complaints by local government area",
         "columns": ["LGA", "Submitted", "Resolved", "Resolution rate %", "Still open", f"Open over {STALE_DAYS} days"],
         "rows": lga_rows(lambda i: [c_lga[i]["submitted"], c_lga[i]["resolved"], _pct(c_lga[i]["resolved"], c_lga[i]["submitted"]), c_lga[i]["open"], c_lga[i]["stale"]])},
        {"key": "complaints_category", "title": "Complaints by category", "columns": ["Category", "Submitted", "Resolved"],
         "rows": [[k, v["submitted"], v["resolved"]] for k, v in sorted(c_cat.items(), key=lambda kv: -kv[1]["submitted"])]},
        {"key": "complaints_status", "title": "Complaints by status", "columns": ["Status", "Complaints"],
         "rows": [[k.replace("_", " ").capitalize(), v] for k, v in sorted(c_status.items(), key=lambda kv: -kv[1])]},
        {"key": "programmes", "title": "Programmes", "note": "Applications are counted in the chosen area and period.",
         "columns": ["Programme", "Status", "Closing date", "Applications"],
         "rows": [[p.title, p.status.value.capitalize(), p.closing_date.isoformat() if p.closing_date else "", apps.get(p.id, 0)] for p in programmes]},
        {"key": "inputs", "title": "Seed and fertiliser requests", "columns": ["Item", "Requests", "Waiting", "Approved", "Handed out", "Kg approved or handed out"],
         "rows": [[k, v["requests"], v["pending"], v["approved"], v["distributed"], v["kg"]] for k, v in sorted(by_item.items(), key=lambda kv: -kv[1]["requests"])]},
        {"key": "visits", "title": "Field visits", "columns": ["Status", "Visits"],
         "rows": [[k.capitalize(), v] for k, v in sorted(visits.items(), key=lambda kv: -kv[1])]},
        {"key": "crop_problems", "title": "Crop problems reported", "note": f"{alerts} early-warning alert(s) opened in this period.",
         "columns": ["Problem", "Reports", "Areas affected"],
         "rows": [[k, v, len(cause_lgas[k])] for k, v in cause_reports.most_common(15)]},
        {"key": "crops", "title": "Main crops grown by registered farmers", "columns": ["Crop", "Farmers"],
         "rows": [[k, v] for k, v in crops.most_common(12)]},
        {"key": "farming_type", "title": "Type of farming", "columns": ["Type", "Farmers"],
         "rows": [[k, v] for k, v in farming.most_common()]},
    ]
    headline = [
        {"label": "Registered farmers", "value": total_farmers},
        {"label": "New farmers in this period", "value": sum(v["new"] for v in per_lga.values())},
        {"label": "Farmers with a verified ID", "value": f"{_pct(verified, total_farmers)}%"},
        {"label": "Complaints submitted", "value": len(complaints)},
        {"label": "Complaints resolved", "value": f"{_pct(len(resolved_rows), len(complaints))}%"},
        {"label": "Average days to resolve", "value": round(sum(days) / len(days), 1) if days else 0},
        {"label": "Open programmes", "value": published},
        {"label": "Extension officers", "value": sum(officers.values())},
        {"label": "Farmer rating of service (out of 5)", "value": round(float(rating_avg), 1) if rating_n else "No ratings yet"},
    ]
    return {
        "title": "Agriculture service report",
        "area": names[lga_id] if lga_id else "All of Jigawa State",
        "period": {"from": date_from.isoformat() if date_from else None, "to": date_to.isoformat() if date_to else None},
        "generated_at": now.isoformat(),
        "headline": headline,
        "sections": sections,
        "notes": [
            "Totals only. No names, phone numbers, NINs or complaint text are included.",
            "Verified ID means staff or a verification service checked the farmer's NIN and photo.",
            "Figures come from farmers and staff using the J-AGRIC AI platform. They are not a census of all farmers in the State.",
        ],
    }


def _lga_param(lga_id: str | None):
    if not lga_id:
        return None
    try:
        return uuid.UUID(lga_id)
    except ValueError as error:
        raise HTTPException(status_code=422, detail="That local government area is not valid.") from error


@router.get("/ministry")
def ministry_report(
    http_request: Request,
    date_from: date | None = None,
    date_to: date | None = None,
    lga_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*ADMIN_ONLY)),
):
    report = build_report(db, current_user, date_from, date_to, _lga_param(lga_id))
    record_audit(db, action="report.ministry_view", entity_type="report", actor_id=current_user.id, request=http_request, details={"area": report["area"]})
    db.commit()
    return report


@router.get("/ministry.csv")
def ministry_csv(
    http_request: Request,
    date_from: date | None = None,
    date_to: date | None = None,
    lga_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(*ADMIN_ONLY)),
):
    report = build_report(db, current_user, date_from, date_to, _lga_param(lga_id))
    out = io.StringIO()
    writer = csv.writer(out)
    period = f"{report['period']['from'] or 'start'} to {report['period']['to'] or 'today'}"
    writer.writerow([csv_safe(report["title"]), csv_safe(report["area"]), period, "Generated " + report["generated_at"]])
    writer.writerow([])
    writer.writerow(["Headline figures"])
    for item in report["headline"]:
        writer.writerow([csv_safe(item["label"]), csv_safe(item["value"])])
    for section in report["sections"]:
        writer.writerow([])
        writer.writerow([csv_safe(section["title"])])
        writer.writerow([csv_safe(c) for c in section["columns"]])
        for row in section["rows"]:
            writer.writerow([csv_safe(cell) for cell in row])
    record_audit(db, action="report.ministry_csv", entity_type="report", actor_id=current_user.id, request=http_request, details={"area": report["area"]})
    db.commit()
    return StreamingResponse(
        iter(["\ufeff" + out.getvalue()]), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="jagric-ministry-report.csv"'},
    )
