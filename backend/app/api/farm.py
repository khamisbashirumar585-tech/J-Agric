"""Farm records: a farmer's fields, costs, harvests and sales, with simple profit figures."""
from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.ai import AGRICULTURAL_SYSTEM_PROMPT, AIUnavailableError, get_ai_provider, parse_json_object
from app.core.ai_quota import use_ai_tool
from app.core.audit import record_audit
from app.core.crops import CROPS
from app.core.database import get_db
from app.models.entities import FarmEntry, FarmField, User

router = APIRouter(prefix="/farm", tags=["Farm records"])

MAX_FIELDS = 30
EXPENSE_CATEGORIES = ["seed", "fertilizer", "chemicals", "labour", "land_preparation", "irrigation", "transport", "storage", "other"]
DISCLAIMER = "General guidance only. Confirm with an agricultural extension officer before changing how you farm."


class FieldCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    crop_key: str
    area_ha: float = Field(gt=0, le=10000)
    season: str = Field(min_length=3, max_length=40)
    planted_on: date | None = None


class EntryCreate(BaseModel):
    kind: Literal["expense", "harvest", "sale"]
    category: str | None = Field(default=None, max_length=40)
    amount_naira: int | None = Field(default=None, ge=0, le=1_000_000_000)
    quantity_kg: int | None = Field(default=None, ge=0, le=10_000_000)
    entry_date: date | None = None
    note: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def check(self):
        if self.kind == "expense" and not self.amount_naira:
            raise ValueError("Enter how much you spent (in naira).")
        if self.kind == "harvest" and not self.quantity_kg:
            raise ValueError("Enter how many kilograms you harvested.")
        if self.kind == "sale" and (not self.amount_naira or not self.quantity_kg):
            raise ValueError("Enter both the kilograms sold and the money received.")
        if self.kind == "expense" and self.category and self.category not in EXPENSE_CATEGORIES:
            raise ValueError("Pick one of the listed expense types.")
        return self


class EntryOut(BaseModel):
    id: str
    kind: str
    category: str | None
    amount_naira: int | None
    quantity_kg: int | None
    entry_date: date
    note: str | None


def _entry_out(e: FarmEntry) -> EntryOut:
    return EntryOut(id=str(e.id), kind=e.kind, category=e.category, amount_naira=e.amount_naira,
                    quantity_kg=e.quantity_kg, entry_date=e.entry_date, note=e.note)


def _owned_field(db: Session, user: User, field_id: UUID) -> FarmField:
    field = db.get(FarmField, field_id)
    if field is None or field.user_id != user.id or not field.is_active:
        raise HTTPException(status_code=404, detail="Field not found.")
    return field


def _figures(field: FarmField, entries: list[FarmEntry]) -> dict:
    spent = sum(e.amount_naira or 0 for e in entries if e.kind == "expense")
    harvested = sum(e.quantity_kg or 0 for e in entries if e.kind == "harvest")
    sold_kg = sum(e.quantity_kg or 0 for e in entries if e.kind == "sale")
    income = sum(e.amount_naira or 0 for e in entries if e.kind == "sale")
    by_category: dict[str, int] = {}
    for e in entries:
        if e.kind == "expense":
            key = e.category or "other"
            by_category[key] = by_category.get(key, 0) + (e.amount_naira or 0)
    crop = CROPS.get(field.crop_key)
    return {
        "id": str(field.id), "name": field.name, "crop_key": field.crop_key,
        "crop_name": crop.name if crop else field.crop_key,
        "area_ha": field.area_ha, "season": field.season, "planted_on": field.planted_on,
        "spent_naira": spent, "income_naira": income, "profit_naira": income - spent,
        "harvest_kg": harvested, "sold_kg": sold_kg, "unsold_kg": max(harvested - sold_kg, 0),
        "yield_kg_per_ha": round(harvested / field.area_ha) if harvested else None,
        "cost_per_kg": round(spent / harvested, 1) if harvested and spent else None,
        "average_price_per_kg": round(income / sold_kg, 1) if sold_kg and income else None,
        "expenses_by_category": by_category,
    }


def _entries_for(db: Session, field_ids: list) -> dict:
    grouped: dict = {fid: [] for fid in field_ids}
    if field_ids:
        for e in db.scalars(select(FarmEntry).where(FarmEntry.field_id.in_(field_ids)).order_by(FarmEntry.entry_date.desc(), FarmEntry.created_at.desc())):
            grouped[e.field_id].append(e)
    return grouped


@router.get("/options")
def options():
    return {
        "crops": [{"key": k, "name": c.name} for k, c in CROPS.items()],
        "expense_categories": EXPENSE_CATEGORIES,
    }


@router.get("/fields")
def list_fields(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    fields = list(db.scalars(select(FarmField).where(FarmField.user_id == user.id, FarmField.is_active.is_(True)).order_by(FarmField.created_at.desc())))
    grouped = _entries_for(db, [f.id for f in fields])
    return [_figures(f, grouped[f.id]) for f in fields]


@router.post("/fields", status_code=status.HTTP_201_CREATED)
def create_field(payload: FieldCreate, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if payload.crop_key not in CROPS:
        raise HTTPException(status_code=422, detail="Choose a crop from the list.")
    count = len(list(db.scalars(select(FarmField.id).where(FarmField.user_id == user.id, FarmField.is_active.is_(True)))))
    if count >= MAX_FIELDS:
        raise HTTPException(status_code=422, detail=f"You can keep up to {MAX_FIELDS} fields.")
    field = FarmField(user_id=user.id, **payload.model_dump())
    db.add(field)
    db.flush()
    record_audit(db, action="farm.field_created", entity_type="farm_field", actor_id=user.id, entity_id=field.id, request=request)
    db.commit()
    return _figures(field, [])


@router.delete("/fields/{field_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_field(field_id: UUID, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    field = _owned_field(db, user, field_id)
    field.is_active = False  # kept in the database so records are never silently lost
    record_audit(db, action="farm.field_removed", entity_type="farm_field", actor_id=user.id, entity_id=field.id, request=request)
    db.commit()


@router.get("/fields/{field_id}")
def get_field(field_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    field = _owned_field(db, user, field_id)
    entries = _entries_for(db, [field.id])[field.id]
    return {**_figures(field, entries), "entries": [_entry_out(e) for e in entries[:200]]}


@router.post("/fields/{field_id}/entries", status_code=status.HTTP_201_CREATED)
def add_entry(field_id: UUID, payload: EntryCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    field = _owned_field(db, user, field_id)
    entry = FarmEntry(
        field_id=field.id, user_id=user.id, kind=payload.kind,
        category=payload.category if payload.kind == "expense" else None,
        amount_naira=payload.amount_naira if payload.kind != "harvest" else None,
        quantity_kg=payload.quantity_kg if payload.kind != "expense" else None,
        entry_date=payload.entry_date or date.today(), note=payload.note,
    )
    db.add(entry)
    db.commit()
    return _entry_out(entry)


@router.delete("/entries/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_entry(entry_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    entry = db.get(FarmEntry, entry_id)
    if entry is None or entry.user_id != user.id:
        raise HTTPException(status_code=404, detail="Record not found.")
    db.delete(entry)
    db.commit()


@router.get("/summary")
def summary(season: str | None = Query(default=None, max_length=40), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    query = select(FarmField).where(FarmField.user_id == user.id, FarmField.is_active.is_(True))
    if season:
        query = query.where(FarmField.season == season)
    fields = list(db.scalars(query))
    grouped = _entries_for(db, [f.id for f in fields])
    rows = [_figures(f, grouped[f.id]) for f in fields]
    spent = sum(r["spent_naira"] for r in rows)
    income = sum(r["income_naira"] for r in rows)
    return {
        "fields": len(rows),
        "area_ha": round(sum(r["area_ha"] for r in rows), 2),
        "spent_naira": spent, "income_naira": income, "profit_naira": income - spent,
        "harvest_kg": sum(r["harvest_kg"] for r in rows),
        "unsold_kg": sum(r["unsold_kg"] for r in rows),
        "best_field": max(rows, key=lambda r: r["profit_naira"])["name"] if rows and any(r["income_naira"] or r["spent_naira"] for r in rows) else None,
    }


class AdviceResponse(BaseModel):
    summary: str
    tips: list[str]
    demo_mode: bool
    provider: str
    disclaimer: str = DISCLAIMER


def _demo_advice(figures: dict) -> AdviceResponse:
    tips: list[str] = []
    if figures["harvest_kg"] == 0:
        tips.append("Record your harvest in kilograms so the app can work out your yield per hectare.")
    if figures["unsold_kg"] > 0:
        tips.append("You still hold unsold grain. Check the Market prices page and your storage before deciding when to sell.")
    top = max(figures["expenses_by_category"].items(), key=lambda kv: kv[1], default=None)
    if top and figures["spent_naira"] and top[1] / figures["spent_naira"] >= 0.4:
        tips.append(f"Most of your spending went on {top[0].replace('_', ' ')}. Ask an extension officer if there is a cheaper way to do this job.")
    if figures["profit_naira"] < 0 and figures["income_naira"]:
        tips.append("Costs are higher than sales so far. Record all sales before drawing a conclusion.")
    if not tips:
        tips.append("Keep recording every cost, harvest and sale. After one full season you can compare fields and crops.")
    return AdviceResponse(
        summary="This is a built-in demo summary of your records, not AI advice. Connect the AI service for tailored tips.",
        tips=tips, demo_mode=True, provider="stub",
    )


@router.post("/fields/{field_id}/advice", response_model=AdviceResponse)
def field_advice(field_id: UUID, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    field = _owned_field(db, user, field_id)
    figures = _figures(field, _entries_for(db, [field.id])[field.id])
    use_ai_tool(db, user, "ai.farm_advice", request, {"field": str(field.id)})
    provider = get_ai_provider()
    system = (
        f"{AGRICULTURAL_SYSTEM_PROMPT}\n\nYou review a smallholder farmer's own field records. Return ONLY one JSON object "
        "with keys summary (1-3 plain sentences) and tips (up to 5 short practical tips). Use only the figures given; "
        "do not invent prices or subsidies. Never give chemical doses."
    )
    prompt = (
        f"Crop: {figures['crop_name']}; area {figures['area_ha']} ha; season {figures['season']}.\n"
        f"Spent: N{figures['spent_naira']}; income: N{figures['income_naira']}; harvest {figures['harvest_kg']} kg; "
        f"sold {figures['sold_kg']} kg; yield per ha: {figures['yield_kg_per_ha']}; cost per kg: {figures['cost_per_kg']}.\n"
        f"Spending by type: {figures['expenses_by_category']}.\nLocation: Jigawa State, Nigeria."
    )
    try:
        raw = provider.generate(system, prompt, None, max_tokens=800)
    except AIUnavailableError as error:
        db.rollback()
        raise HTTPException(status_code=503, detail=str(error))
    if raw is None:
        db.commit()
        return _demo_advice(figures)
    try:
        data = parse_json_object(raw)
    except AIUnavailableError as error:
        db.commit()
        raise HTTPException(status_code=503, detail=str(error))
    db.commit()
    tips = [str(t).strip()[:300] for t in (data.get("tips") or []) if str(t).strip()][:5]
    return AdviceResponse(summary=str(data.get("summary", "")).strip()[:800] or "No summary was returned.", tips=tips, demo_mode=False, provider=provider.name)
