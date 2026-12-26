"""Market prices reported by farmers and staff. These are reports, not official prices."""
from datetime import date, timedelta
from statistics import median
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.crops import CROPS
from app.core.database import get_db
from app.models.entities import FarmerProfile, LocalGovernmentArea, MarketPrice, User

router = APIRouter(prefix="/markets", tags=["Market prices"])

MIN_PRICE, MAX_PRICE = 5.0, 100_000.0  # naira per kg; outside this a report is almost certainly a typing slip
NOTE = "Prices are reported by farmers and officers in the area. They are not official and can be out of date."


class PriceReport(BaseModel):
    lga_id: UUID | None = None
    market_name: str = Field(min_length=2, max_length=100)
    crop_key: str
    price: float = Field(gt=0)
    unit: Literal["kg", "bag_100kg"] = "kg"
    reported_on: date | None = None


def _user_lga(db: Session, user: User) -> UUID | None:
    if user.managed_lga_id:
        return user.managed_lga_id
    profile = db.scalar(select(FarmerProfile).where(FarmerProfile.user_id == user.id))
    return profile.lga_id if profile else None


@router.post("/prices", status_code=status.HTTP_201_CREATED)
def report_price(payload: PriceReport, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if payload.crop_key not in CROPS:
        raise HTTPException(status_code=422, detail="Choose a crop from the list.")
    per_kg = payload.price / 100 if payload.unit == "bag_100kg" else payload.price
    if not MIN_PRICE <= per_kg <= MAX_PRICE:
        raise HTTPException(status_code=422, detail="That price does not look right. Check the amount and the unit (per kg or per 100 kg bag).")
    day = payload.reported_on or date.today()
    if day > date.today() or day < date.today() - timedelta(days=7):
        raise HTTPException(status_code=422, detail="Report prices you saw in the last 7 days.")
    lga_id = payload.lga_id or _user_lga(db, user)
    if lga_id is None or db.get(LocalGovernmentArea, lga_id) is None:
        raise HTTPException(status_code=422, detail="Choose the LGA of the market.")
    recent = db.scalar(select(MarketPrice.id).where(
        MarketPrice.user_id == user.id, MarketPrice.market_name == payload.market_name,
        MarketPrice.crop_key == payload.crop_key, MarketPrice.reported_on == day))
    if recent is not None:
        raise HTTPException(status_code=409, detail="You already reported this crop at this market for that day.")
    row = MarketPrice(user_id=user.id, lga_id=lga_id, market_name=payload.market_name.strip(), crop_key=payload.crop_key,
                      price_per_kg=round(per_kg, 2), reported_on=day)
    db.add(row)
    db.commit()
    return {"detail": "Thank you. Your price report was saved.", "price_per_kg": row.price_per_kg}


@router.get("/prices")
def prices(
    crop_key: str | None = None,
    lga_id: UUID | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    today = date.today()
    start = today - timedelta(days=59)
    query = select(MarketPrice).where(MarketPrice.reported_on >= start)
    if crop_key:
        query = query.where(MarketPrice.crop_key == crop_key)
    if lga_id:
        query = query.where(MarketPrice.lga_id == lga_id)
    rows = list(db.scalars(query))
    lga_names = {l.id: l.name for l in db.scalars(select(LocalGovernmentArea))}
    cut = today - timedelta(days=29)
    groups: dict[tuple, list[MarketPrice]] = {}
    for r in rows:
        groups.setdefault((r.crop_key, r.lga_id, r.market_name.lower()), []).append(r)
    out = []
    for (crop, lga, _), items in groups.items():
        now = [r for r in items if r.reported_on >= cut]
        if not now:
            continue
        before = [r.price_per_kg for r in items if r.reported_on < cut]
        current = median(r.price_per_kg for r in now)
        change = round((current - median(before)) / median(before) * 100, 1) if before else None
        latest = max(now, key=lambda r: r.reported_on)
        out.append({
            "crop_key": crop, "crop_name": CROPS[crop].name if crop in CROPS else crop,
            "lga_id": str(lga), "lga_name": lga_names.get(lga, ""),
            "market_name": latest.market_name, "median_price_per_kg": round(current, 1),
            "low": round(min(r.price_per_kg for r in now), 1), "high": round(max(r.price_per_kg for r in now), 1),
            "reports": len(now), "latest_report": latest.reported_on, "change_pct_vs_previous_30_days": change,
        })
    out.sort(key=lambda r: (r["crop_name"], r["lga_name"], r["market_name"]))
    return {"prices": out, "note": NOTE}
